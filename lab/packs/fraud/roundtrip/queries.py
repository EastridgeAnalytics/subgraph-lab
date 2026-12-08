"""The fraud example's pull statements, built from the recipe's `PullSpec` and the graph mapping.

Schema mode builds two: the payments between accounts, then the identifier links of the accounts that have a payment
in the window. Names of labels, relationship types and properties come from the mapping, never from this file. The
generic parts (`ident`, `PullStatements`, `--param` binding, the cypher mode) are in `lab.roundtrip.queries`.

The same statements run over Bolt in the fallback. There they also take a key range on the account key, so
parallel readers read disjoint slices (`key_range=True`).
"""
from __future__ import annotations

from lab.packs.fraud.contracts.graph import GraphMapping, IdentifierLink
from lab.packs.fraud.contracts.recipe import PullSpec
from lab.roundtrip.queries import (
    KEY_HI,
    KEY_LO,
    SINCE,
    UNTIL,
    PullStatements,
    Scalar,
    check_iso,
    cypher_statements,
    ident,
    literal,
)


def selected_links(mapping: GraphMapping, spec: PullSpec) -> list[IdentifierLink]:
    """The identifier links a schema pull takes: those whose label and relationship type pass the filters.

    `labels` and `types` narrow the mapping; empty means everything in it. A name the mapping does not know is an
    error, and so is a filter that drops the account label or the payment type, since those are what the pull is.
    """
    known_labels = {mapping.account_label, *(link.label for link in mapping.identifiers)}
    known_types = {mapping.payment_type, *(link.rel_type for link in mapping.identifiers)}
    for what, given, known in (("labels", spec.labels, known_labels), ("types", spec.types, known_types)):
        unknown = [g for g in given if g not in known]
        if unknown:
            raise ValueError(
                f"pull.{what} names {unknown}, which the graph mapping does not know ({sorted(known)}); "
                "use a cypher pull for other shapes"
            )
    if spec.labels and mapping.account_label not in spec.labels:
        raise ValueError(f"pull.labels must include the account label {mapping.account_label!r}")
    if spec.types and mapping.payment_type not in spec.types:
        raise ValueError(f"pull.types must include the payment type {mapping.payment_type!r}")
    return [
        link
        for link in mapping.identifiers
        if (not spec.labels or link.label in spec.labels) and (not spec.types or link.rel_type in spec.types)
    ]


def account_keys_statement(mapping: GraphMapping) -> str:
    """The key list the Bolt fallback takes first and splits into ranges."""
    key = ident(mapping.account_key)
    return f"MATCH (a:{ident(mapping.account_label)}) WHERE a.{key} IS NOT NULL RETURN a.{key} AS k ORDER BY k"


def schema_statements(mapping: GraphMapping, spec: PullSpec, *, key_range: bool = False) -> PullStatements:
    """Schema mode: payments between accounts in the window, then the identifier links of those accounts.

    `since` is inclusive and `until` exclusive, both on the payment time property. An identifier link points from
    the account to the identifier. With `key_range`, both statements also take `$key_lo` and `$key_hi` on the
    account key (the source account for payments).
    """
    links = selected_links(mapping, spec)
    account, pay = ident(mapping.account_label), ident(mapping.payment_type)
    key, ts = ident(mapping.account_key), ident(mapping.payment_time)

    params: dict[str, Scalar] = {}
    window: list[str] = []
    if spec.since:
        params[SINCE] = check_iso("since", spec.since)
        window.append(f"t.{ts} >= datetime(${SINCE})")
    if spec.until:
        params[UNTIL] = check_iso("until", spec.until)
        window.append(f"t.{ts} < datetime(${UNTIL})")
    in_range = [f"a.{key} >= ${KEY_LO}", f"a.{key} <= ${KEY_HI}"] if key_range else []

    def where(*conditions: str) -> str:
        use = [c for c in conditions if c]
        return "WHERE " + " AND ".join(use) + "\n" if use else ""

    payments = (
        f"MATCH (a:{account})-[t:{pay}]->(b:{account})\n"
        + where(*in_range, *window)
        + "RETURN a, t, b"
    )
    statements = [payments]

    if links:
        inner = "MATCH (a)-[t:" + pay + "]-(:" + account + ")"
        if window:
            inner += " WHERE " + " AND ".join(window)
        has_payment = "EXISTS { " + inner + " }"
        if len(links) == 1:
            pattern = f"MATCH (a:{account})-[r:{ident(links[0].rel_type)}]->(x:{ident(links[0].label)})\n"
            pairing = ""
        else:
            types = "|".join(ident(link.rel_type) for link in links)
            pattern = f"MATCH (a:{account})-[r:{types}]->(x)\n"
            pairs = " OR ".join(
                f"(type(r) = {literal(link.rel_type)} AND x:{ident(link.label)})" for link in links
            )
            pairing = f"({pairs})"
        statements.append(pattern + where(*in_range, pairing, has_payment) + "RETURN a, r, x")
    return PullStatements(tuple(statements), params)


def pull_statements(mapping: GraphMapping, spec: PullSpec) -> PullStatements:
    """What `relate pull` runs for this recipe."""
    return cypher_statements(spec) if spec.mode == "cypher" else schema_statements(mapping, spec)
