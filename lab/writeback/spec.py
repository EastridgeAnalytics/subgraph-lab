"""The spec an example hands the write-back engine: what it writes on the master graph, said once, as plain values.

Three primitives and a marker. Everything the engine does (the push store's constraints, the `--labels` it gives
relate, the master graph's constraints, the keys it checks, the plan it counts, the retract, the Bolt fallback) is
derived from them, so an example never writes Cypher for its write-back.

| Primitive | On the master graph | Stamps the engine fills | Retract |
|---|---|---|---|
| `PropertyTarget(kind, label, key, prefix)` | `<prefix>*` properties on existing customer nodes | `<prefix>run_id`, `<prefix>at` | removes every `<prefix>*` property from the nodes whose `<prefix>run_id` is the run |
| `OwnNode(kind, label, key, allowed)` | nodes of a label the example owns | `run_id`, `created_at` | `DETACH DELETE` by `run_id`, with every relationship on them |
| `Relationship(kind, type, start, end, key, prefix)` | a relationship between two keyed nodes | `<prefix>run_id`, `<prefix>at` when it has a prefix | one touching an own node goes with it; one between two customer nodes is deleted by `<prefix>run_id` |
| `RunMarker(label, key, properties)` | one node per run, pushed last on its own | `<key>` (the run id), `finished_at`, `route_push`, `counts` | deleted first |

A spec is built by the example, never read from settings. It is checked when it is made: a spec that could write a
customer's node as the example's own, leave a relationship retract cannot find, or give one label two keys raises
`SpecError` naming every problem.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from lab.roundtrip.indexes import unique_constraint
from lab.roundtrip.queries import ident
from lab.roundtrip.stage import NodeShape, RelShape

RUN_ID, CREATED_AT = "run_id", "created_at"  # the stamps on an own node
MARKER_STAMPS = ("finished_at", "route_push", "counts")  # what the engine writes on the run marker itself


class SpecError(ValueError):
    """A write-back spec that cannot be used as given. The message names every problem."""


@dataclass(frozen=True)
class PropertyTarget:
    """`<prefix>*` properties on an existing customer node of `label`, found by `key`.

    The staged table is the key column and `<prefix>*` columns; any other column is refused. `allowed`, when given,
    narrows the prefixed columns to those names. One label may carry several targets with prefixes that do not
    overlap (`map_` and `next_action_` on `Conversation`)."""

    kind: str
    label: str
    key: str
    prefix: str
    allowed: tuple[str, ...] | None = None

    @property
    def run_property(self) -> str:
        return f"{self.prefix}run_id"

    @property
    def at_property(self) -> str:
        return f"{self.prefix}at"


@dataclass(frozen=True)
class OwnNode:
    """A node of a label the example owns (`MapCluster`, `ReplayStep`): created by a push, deleted by a retract.

    The staged table is the key column and `allowed` (and `required`) columns; `run_id` and `created_at` are filled.
    Staging the kind again replaces the run's nodes of this label in the push store."""

    kind: str
    label: str
    key: str
    allowed: tuple[str, ...] = ()
    required: tuple[str, ...] = ()


@dataclass(frozen=True)
class End:
    """One end of a relationship: the node's label and key property, and the staged table's column that holds the key
    (the key's own name unless given, which two ends of one label need: `parent_key` and `cluster_key`)."""

    label: str
    key: str
    column: str | None = None

    @property
    def col(self) -> str:
        return self.column or self.key


@dataclass(frozen=True)
class Relationship:
    """`(start)-[:type]->(end)`, the start and end found by their keys.

    `key` names a relationship key property: the push store gets a relationship uniqueness constraint on it, from which
    `relate push` takes the merge key, so two runs' relationships between the same pair sit side by side (decision 61).
    Its value is `relationship_key(run_id, start, end)`, filled when the table has no such column. Without a key, relate
    keeps one relationship of the type per pair. `prefix`, when given, stamps `<prefix>run_id` and `<prefix>at` and
    narrows the property columns to `<prefix>*`. `allowed`, when given, names the property columns exactly; unset, a
    prefixed relationship takes any `<prefix>*` column and one without a prefix takes none. A relationship between two customer labels needs both: retract finds
    it by `<prefix>run_id`, and without a key a later run would merge onto it. One touching an own node needs neither:
    it goes with the node."""

    kind: str
    type: str
    start: End
    end: End
    key: str | None = None
    prefix: str | None = None
    allowed: tuple[str, ...] | None = None

    @property
    def entity(self) -> str:
        """relate's name for it in a report: `(Turn)-[:RECOMMENDED]->(Action)`."""
        return f"({self.start.label})-[:{self.type}]->({self.end.label})"

    @property
    def run_property(self) -> str | None:
        return f"{self.prefix}run_id" if self.prefix else None

    @property
    def at_property(self) -> str | None:
        return f"{self.prefix}at" if self.prefix else None


@dataclass(frozen=True)
class RunMarker:
    """One node per run, written last by its own `relate push`: if it is on the master graph, the run landed whole.
    `properties` are the example's (a map or a list that is not all floats is written as JSON); the engine adds the run
    id under `key`, `finished_at`, `route_push` and `counts` (the staged rows per kind, as JSON)."""

    label: str
    key: str = "run_id"
    properties: Mapping[str, Any] = field(default_factory=dict)


Primitive = PropertyTarget | OwnNode | Relationship


@dataclass(frozen=True)
class WritebackSpec:
    """Everything one example writes back. `name` is used in messages; `confirm_hint` tells a person how to confirm a
    push an agent asked for (`{run_id}` is filled in), for example `python -m lab.packs.x push {run_id} --confirm`."""

    name: str
    marker: RunMarker
    targets: tuple[PropertyTarget, ...] = ()
    nodes: tuple[OwnNode, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    confirm_hint: str = ""

    def __post_init__(self) -> None:
        for name in ("targets", "nodes", "relationships"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        errors = spec_errors(self)
        if errors:
            raise SpecError(f"write-back spec {self.name!r} rejected: " + "; ".join(errors))

    # ---- what the engine derives --------------------------------------------------------------------------------
    @property
    def kinds(self) -> dict[str, Primitive]:
        """Every staged kind, by name, in the order the spec gives them."""
        return {p.kind: p for p in (*self.targets, *self.nodes, *self.relationships)}

    @property
    def own_keys(self) -> dict[str, str]:
        """label -> key for the example's own node labels."""
        return {n.label: n.key for n in self.nodes}

    @property
    def node_keys(self) -> dict[str, str]:
        """label -> key for every label the push store can hold but the marker, in a fixed order: the property
        targets' labels, the own labels, then the relationships' ends."""
        out: dict[str, str] = {}
        for t in self.targets:
            out.setdefault(t.label, t.key)
        for n in self.nodes:
            out.setdefault(n.label, n.key)
        for r in self.relationships:
            out.setdefault(r.start.label, r.start.key)
            out.setdefault(r.end.label, r.end.key)
        return out

    @property
    def customer_keys(self) -> dict[str, str]:
        """label -> key for the customer's labels: every key of these must be on the master graph before a push."""
        own = self.own_keys
        return {label: key for label, key in self.node_keys.items() if label not in own}

    @property
    def push_labels(self) -> tuple[str, ...]:
        """The labels a full push names, before the ones the push store lacks are dropped. Never the marker."""
        return tuple(self.node_keys)

    @property
    def master_constraints(self) -> tuple[tuple[str, str], ...]:
        """The `(label, key)` uniqueness constraints the engine may make on the master graph: the own labels and the
        marker, nothing else (decision 32)."""
        return (*((n.label, n.key) for n in self.nodes), (self.marker.label, self.marker.key))

    def push_store_constraints(self) -> list[str]:
        """The push store's constraints, IF NOT EXISTS: one per label (relate takes a node's merge key from it) and one
        per keyed relationship type (its merge key, decision 61)."""
        statements = [unique_constraint(label, key) for label, key in self.node_keys.items()]
        statements.append(unique_constraint(self.marker.label, self.marker.key))
        seen: set[str] = set()
        for r in self.relationships:
            if r.key and r.type not in seen:
                seen.add(r.type)
                statements.append(f"CREATE CONSTRAINT IF NOT EXISTS FOR ()-[r:{ident(r.type)}]-() "
                                  f"REQUIRE r.{ident(r.key)} IS UNIQUE")
        return statements

    def node_shape(self, label: str) -> NodeShape:
        return NodeShape(label, self.node_keys[label])

    def rel_shape(self, rel: Relationship) -> RelShape:
        return RelShape(rel.type, NodeShape(rel.start.label, rel.start.key), NodeShape(rel.end.label, rel.end.key))


# ---- the checks on a spec ------------------------------------------------------------------------------------------
def _names(*names: str | None) -> list[str]:
    return [n for n in names if n]


def spec_errors(spec: WritebackSpec) -> list[str]:
    """Every way a spec cannot be used. Empty means it can."""
    errors: list[str] = []
    if not spec.name:
        errors.append("a spec needs a name")
    m = spec.marker
    if not m.label or not m.key:
        errors.append("the run marker needs a label and a key")

    kinds = [p.kind for p in (*spec.targets, *spec.nodes, *spec.relationships)]
    if any(not k for k in kinds):
        errors.append("every primitive needs a kind")
    dupes = sorted({k for k in kinds if kinds.count(k) > 1})
    if dupes:
        errors.append(f"kinds must be unique; repeated: {dupes}")

    # one key per label, across every place a label appears
    keys: dict[str, set[str]] = {}
    places = ([(t.label, t.key) for t in spec.targets] + [(n.label, n.key) for n in spec.nodes]
              + [(e.label, e.key) for r in spec.relationships for e in (r.start, r.end)] + [(m.label, m.key)])
    for label, key in places:
        if not label or not key:
            errors.append(f"every label needs a key; got label {label!r} with key {key!r}")
            continue
        keys.setdefault(label, set()).add(key)
    for label, found in keys.items():
        if len(found) > 1:
            errors.append(f"label {label!r} has more than one key: {sorted(found)}")

    own = [n.label for n in spec.nodes]
    if len(set(own)) != len(own):
        errors.append(f"one own-node kind per label; repeated: {sorted({x for x in own if own.count(x) > 1})}")
    target_labels = {t.label for t in spec.targets}
    for label in sorted(set(own) & target_labels):
        errors.append(f"label {label!r} cannot be both the example's own and a customer label with properties set on it")
    rel_labels = {e.label for r in spec.relationships for e in (r.start, r.end)}
    if m.label in {*own, *target_labels, *rel_labels}:
        errors.append(f"the run marker's label {m.label!r} is used elsewhere in the spec")

    for t in spec.targets:
        errors += _target_errors(t)
    by_label: dict[str, list[str]] = {}
    for t in spec.targets:
        by_label.setdefault(t.label, []).append(t.prefix)
    for label, prefixes in by_label.items():
        for i, a in enumerate(prefixes):
            for b in prefixes[i + 1:]:
                if a and b and (a.startswith(b) or b.startswith(a)):
                    errors.append(f"the prefixes {a!r} and {b!r} on {label!r} overlap: retract removes every property "
                                  "with a target's prefix, so one would remove the other's")

    for n in spec.nodes:
        for name in (*n.allowed, *n.required):
            if name in (n.key, RUN_ID, CREATED_AT):
                errors.append(f"own node {n.kind!r}: {name!r} is the key or a stamp the engine fills; leave it out of "
                              "allowed and required")

    shapes: list[tuple[str, str, str]] = []
    rel_keys: dict[str, set[str | None]] = {}
    for r in spec.relationships:
        errors += _relationship_errors(r, set(own))
        shapes.append((r.type, r.start.label, r.end.label))
        rel_keys.setdefault(r.type, set()).add(r.key)
    for shape in sorted({s for s in shapes if shapes.count(s) > 1}):
        errors.append(f"relationship {shape[0]!r} from {shape[1]!r} to {shape[2]!r} is given twice")
    for rtype, found in rel_keys.items():
        if len(found) > 1:
            errors.append(f"relationship type {rtype!r} has different keys in different kinds: "
                          f"{sorted(str(k) for k in found)}")

    for name, value in m.properties.items():
        if name in (m.key, *MARKER_STAMPS):
            errors.append(f"the run marker's property {name!r} is written by the engine")
        elif value is not None and not isinstance(value, str | int | float | bool | dict | list | tuple):
            errors.append(f"the run marker's property {name!r} is a {type(value).__name__}; use a string, a number, a "
                          "boolean, a map or a list")
    return errors


def _target_errors(t: PropertyTarget) -> list[str]:
    errors = []
    if not t.prefix:
        errors.append(f"property target {t.kind!r} needs a prefix")
        return errors
    if t.key.startswith(t.prefix):
        errors.append(f"property target {t.kind!r}: the key {t.key!r} starts with the prefix {t.prefix!r}, so retract "
                      "would remove it")
    for name in t.allowed or ():
        if not name.startswith(t.prefix):
            errors.append(f"property target {t.kind!r}: allowed column {name!r} does not start with {t.prefix!r}")
    return errors


def _relationship_errors(r: Relationship, own: set[str]) -> list[str]:
    errors = []
    what = f"relationship {r.kind!r}"
    if not r.type:
        errors.append(f"{what} needs a type")
    if r.start.col == r.end.col:
        errors.append(f"{what}: the start and end columns are both {r.start.col!r}; give one end its own column")
    taken = {r.start.col, r.end.col}
    for name in _names(r.key, r.run_property, r.at_property, *(r.allowed or ())):
        if name in taken:
            errors.append(f"{what}: {name!r} is also an end's key column")
    if r.prefix:
        for name in r.allowed or ():
            if not name.startswith(r.prefix):
                errors.append(f"{what}: allowed property {name!r} does not start with {r.prefix!r}")
    if r.start.label not in own and r.end.label not in own:
        if not r.prefix:
            errors.append(f"{what} joins two customer labels ({r.start.label}, {r.end.label}), so it needs a prefix: "
                          "retract finds it by <prefix>run_id")
        if not r.key:
            errors.append(f"{what} joins two customer labels ({r.start.label}, {r.end.label}), so it needs a key: "
                          "without one a later run would merge onto this run's relationship (decision 61)")
    return errors


__all__ = ["CREATED_AT", "MARKER_STAMPS", "RUN_ID", "End", "OwnNode", "Primitive", "PropertyTarget", "Relationship",
           "RunMarker", "SpecError", "WritebackSpec", "spec_errors"]
