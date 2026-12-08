"""The core's tests run on the fraud example's fixture graph where they need a graph, the one graph the lab ships for
its tests: the fixtures they use, from `tests/fraud/conftest.py`.

Fixtures for the write-back engine's tests (`lab/writeback`). Every fixture's name starts with `wb_`, so none can meet
another folder's.

- `wb_run`: the least a run needs to be for the engine (`lab.writeback.common.WritebackRun`), in a temporary folder.
- `wb_spec`, `wb_item_spec`: two specs. The first has every shape the next-best-action example writes (`map_*` and
  `next_action_*` on `Conversation`, a `MapCluster` tree with `SPLITS_INTO` and `HAS_MEMBER`, a `ReplayStep` chain with
  `HAS_REPLAY_STEP`, `REPLAY_NEXT` and `REPLAY_CHOSE` to an `Action`, a keyed `RECOMMENDED` from `Turn` to `Action`, the
  `NextActionRun` marker); the second maps another label (`Item`) with its own marker, to show the engine is generic.
- `wb_frames`, `wb_item_frames`: hand-made tables of each kind, as functions of the run id.
- `wb_fakes`: stand-ins for `relate push` and for the master graph's Bolt session, and a helper that patches them in.
- `wb_neo4j`: settings pointed at the write-back suite's own throwaway Neo4j, for the live tests.
"""
from __future__ import annotations

import json
import math
import os
import re
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import polars as pl
import pytest

from lab.common.ids import sha1_hex
from lab.common.relate_cli import CliResult
from lab.common.store import RunPaths, open_store, rows
from lab.contracts.manifest import RunManifest
from lab.settings import reload_settings
from lab.writeback import End, OwnNode, PropertyTarget, Relationship, RunMarker, WritebackSpec
from tests.fraud.conftest import fixture_run, fixture_store_path, live_neo4j, truth  # noqa: F401

WB_RUN_ID = "run-20261206T120000Z-wb0001"
REFUSED = "HTTP request to http://localhost:1/db/neo4j/query/v2 failed: io: connection refused (os error 10061)"
HTTP_400 = '{"errors":[{"code":"Neo.ClientError.Request.Invalid","message":"Bad Request"}]}'


# ---- a run -----------------------------------------------------------------------------------------------------------
class WbRun:
    """A run with only what `WritebackRun` asks for: an id, a folder, a manifest, the push store, close, save."""

    def __init__(self, root: Path, run_id: str = WB_RUN_ID):
        self.id = run_id
        self.paths = RunPaths(run_id=run_id, root=root)
        root.mkdir(parents=True, exist_ok=True)
        self.manifest = RunManifest(run_id=run_id, recipe_hash="writeback-test")
        self._conn = None
        self.save()

    def push_store(self):
        if self._conn is None:
            self._conn = open_store(self.paths.push_store)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def save(self) -> None:
        self.manifest.save(self.paths.manifest)

    def reload(self) -> None:
        self.manifest = RunManifest.load(self.paths.manifest)


@pytest.fixture
def wb_settings(tmp_path, monkeypatch):
    """Settings with person-confirms at its default, a small push batch, and nothing pointing at a real Neo4j."""
    monkeypatch.delenv("LAB_PERSON_CONFIRMS", raising=False)
    monkeypatch.setenv("LAB_DATA_DIR", str(tmp_path / "data"))
    s = reload_settings()
    yield s
    reload_settings()


@pytest.fixture
def wb_run(tmp_path, wb_settings):
    run = WbRun(tmp_path / "run")
    yield run
    run.close()


@pytest.fixture
def wb_make_run(tmp_path, wb_settings):
    """`make(run_id)`: another run in its own folder."""
    made = []

    def make(run_id: str) -> WbRun:
        run = WbRun(tmp_path / run_id, run_id)
        made.append(run)
        return run

    yield make
    for run in made:
        run.close()


# ---- the specs -------------------------------------------------------------------------------------------------------
CLUSTER_PROPS = ("member_label", "level", "headline", "label", "size", "map_x", "map_y", "defeat_rate", "mean_quality",
                 "top_issue", "top_detected", "summary")


def next_action_spec(marker_props: dict | None = None) -> WritebackSpec:
    conversation = End("Conversation", "conversation_id")
    return WritebackSpec(
        name="next action",
        marker=RunMarker("NextActionRun", "run_id",
                         marker_props if marker_props is not None else {"model_hash": "m-1", "params": {"seed": 7}}),
        targets=(
            PropertyTarget("conversation_map", "Conversation", "conversation_id", "map_"),
            PropertyTarget("conversation_next_action", "Conversation", "conversation_id", "next_action_"),
        ),
        nodes=(
            OwnNode("cluster", "MapCluster", "cluster_key", allowed=CLUSTER_PROPS,
                    required=("member_label", "level", "headline", "size")),
            OwnNode("replay_step", "ReplayStep", "step_key", allowed=("index", "reaction"), required=("index",)),
        ),
        relationships=(
            Relationship("cluster_split", "SPLITS_INTO", End("MapCluster", "cluster_key", "parent_key"),
                         End("MapCluster", "cluster_key")),
            Relationship("cluster_member", "HAS_MEMBER", End("MapCluster", "cluster_key"), conversation),
            Relationship("replay_start", "HAS_REPLAY_STEP", conversation, End("ReplayStep", "step_key")),
            Relationship("replay_next", "REPLAY_NEXT", End("ReplayStep", "step_key", "from_step"),
                         End("ReplayStep", "step_key", "to_step")),
            Relationship("replay_chose", "REPLAY_CHOSE", End("ReplayStep", "step_key"), End("Action", "action_id")),
            Relationship("recommendation", "RECOMMENDED", End("Turn", "turn_id"), End("Action", "action_id"),
                         key="next_action_rec_key", prefix="next_action_"),
        ),
        confirm_hint="python -m lab.packs.next_action push {run_id} --confirm",
    )


def item_spec() -> WritebackSpec:
    return WritebackSpec(
        name="item map",
        marker=RunMarker("ItemMapRun", "run_id", {"member_label": "Item"}),
        targets=(PropertyTarget("item_map", "Item", "item_id", "map_"),),
        nodes=(OwnNode("cluster", "MapCluster", "cluster_key", allowed=CLUSTER_PROPS,
                       required=("member_label", "level", "headline", "size")),),
        relationships=(
            Relationship("cluster_split", "SPLITS_INTO", End("MapCluster", "cluster_key", "parent_key"),
                         End("MapCluster", "cluster_key")),
            Relationship("cluster_member", "HAS_MEMBER", End("MapCluster", "cluster_key"), End("Item", "item_id")),
        ),
    )


@pytest.fixture
def wb_spec() -> WritebackSpec:
    return next_action_spec()


@pytest.fixture
def wb_item_spec() -> WritebackSpec:
    return item_spec()


# ---- the tables ------------------------------------------------------------------------------------------------------
CONVERSATIONS = [f"CV-{i}" for i in range(1, 7)]
TURNS = ["T-1", "T-2", "T-3"]
ACTIONS = ["look_up_device", "firmware_update", "confirm_resolved"]
ITEMS = [f"IT-{i}" for i in range(1, 6)]


def cluster_key(run_id: str, members: list[str], size: int) -> str:
    """The frozen formula: sha1(run_id | lowest member key of the full membership | size)."""
    return sha1_hex(f"{run_id}|{min(members)}|{size}")


def step_key(run_id: str, conversation: str, index: int) -> str:
    return sha1_hex(f"{run_id}|{conversation}|{index}")


def next_action_frames(run_id: str) -> dict[str, pl.DataFrame]:
    """One table per kind of `next_action_spec`: a three-tier tree over six conversations (root; two headline clusters;
    one finer cluster under the first), a three-step replay of CV-1, and three recommendations."""
    full = {"root": CONVERSATIONS, "h1": CONVERSATIONS[:4], "h2": CONVERSATIONS[4:], "f1": CONVERSATIONS[:3]}
    key = {name: cluster_key(run_id, m, len(m)) for name, m in full.items()}
    direct = {"root": [], "h1": ["CV-4"], "h2": ["CV-5", "CV-6"], "f1": ["CV-1", "CV-2", "CV-3"]}
    leaf = {c: key[name] for name, members in direct.items() for c in members}
    headline = {c: ("h1" if c in full["h1"] else "h2") for c in CONVERSATIONS}
    steps = [step_key(run_id, "CV-1", i) for i in (1, 2, 3)]
    return {
        "conversation_map": pl.DataFrame({
            "conversation_id": CONVERSATIONS,
            "map_x": [float(i) * 100 for i in range(6)], "map_y": [-float(i) * 50 for i in range(6)],
            "map_cluster": [0 if headline[c] == "h1" else 1 for c in CONVERSATIONS],
            "map_cluster_key": [key[headline[c]] for c in CONVERSATIONS],
            "map_leaf_key": [leaf[c] for c in CONVERSATIONS],
            "map_cluster_prob": [0.9, 0.8, 0.7, 0.95, 1.0, 0.6],
        }),
        "conversation_next_action": pl.DataFrame({
            "conversation_id": ["CV-1", "CV-2"],
            "next_action_logged_path": [["look_up_device", "confirm_resolved"], ["firmware_update"]],
            "next_action_replay_path": [["look_up_device", "firmware_update", "confirm_resolved"], ["firmware_update"]],
            "next_action_replay_outcome": ["resolved", "handoff"],
        }),
        "cluster": pl.DataFrame({
            "cluster_key": [key[n] for n in ("root", "h1", "h2", "f1")],
            "member_label": ["Conversation"] * 4, "level": [0, 1, 1, 2], "headline": [False, True, True, False],
            "label": [None, 0, 1, None], "size": [6, 4, 2, 3],
            "map_x": [250.0, 150.0, 450.0, 100.0], "map_y": [-125.0, -75.0, -225.0, -50.0],
            "defeat_rate": [0.5, 0.25, 1.0, 0.33], "summary": ["all", "power", "firmware", "power, router"],
        }),
        "cluster_split": pl.DataFrame({"parent_key": [key["root"], key["root"], key["h1"]],
                                       "cluster_key": [key["h1"], key["h2"], key["f1"]]}),
        "cluster_member": pl.DataFrame({"cluster_key": [leaf[c] for c in CONVERSATIONS], "conversation_id": CONVERSATIONS}),
        "replay_step": pl.DataFrame({"step_key": steps, "index": [1, 2, 3],
                                     "reaction": ["describes", "tries_fix", "confirms"]}),
        "replay_start": pl.DataFrame({"conversation_id": ["CV-1"] * 3, "step_key": steps}),
        "replay_next": pl.DataFrame({"from_step": steps[:2], "to_step": steps[1:]}),
        "replay_chose": pl.DataFrame({"step_key": steps, "action_id": ACTIONS}),
        "recommendation": pl.DataFrame({
            "turn_id": ["T-1", "T-1", "T-2"], "action_id": ["firmware_update", "confirm_resolved", "look_up_device"],
            "next_action_rank": [1, 2, 1], "next_action_score": [0.9, 0.4, 0.7],
            "next_action_model_hash": ["m-1"] * 3,
        }),
    }


def item_frames(run_id: str) -> dict[str, pl.DataFrame]:
    """A two-tier map of five items: a root and two headline clusters, one item in noise under the root."""
    full = {"root": ITEMS, "a": ITEMS[:2], "b": ITEMS[2:4]}
    key = {name: cluster_key(run_id, m, len(m)) for name, m in full.items()}
    leaf = {"IT-1": key["a"], "IT-2": key["a"], "IT-3": key["b"], "IT-4": key["b"], "IT-5": key["root"]}
    return {
        "item_map": pl.DataFrame({"item_id": ITEMS, "map_x": [1.0, 2.0, 3.0, 4.0, 5.0], "map_y": [0.0] * 5,
                                  "map_cluster": [0, 0, 1, 1, -1], "map_leaf_key": [leaf[i] for i in ITEMS]}),
        "cluster": pl.DataFrame({"cluster_key": [key[n] for n in ("root", "a", "b")], "member_label": ["Item"] * 3,
                                 "level": [0, 1, 1], "headline": [False, True, True], "label": [None, 0, 1],
                                 "size": [5, 2, 2]}),
        "cluster_split": pl.DataFrame({"parent_key": [key["root"]] * 2, "cluster_key": [key["a"], key["b"]]}),
        "cluster_member": pl.DataFrame({"cluster_key": [leaf[i] for i in ITEMS], "item_id": ITEMS}),
    }


ORDER = ("conversation_map", "conversation_next_action", "cluster", "cluster_split", "cluster_member", "replay_step",
         "replay_start", "replay_next", "replay_chose", "recommendation")
ITEM_ORDER = ("item_map", "cluster", "cluster_split", "cluster_member")


@pytest.fixture
def wb_frames():
    return next_action_frames


@pytest.fixture
def wb_item_frames():
    return item_frames


@pytest.fixture
def wb_stage_all():
    """`stage_all(run, spec, frames)`: every table, own nodes before the links that need them."""
    from lab.writeback import stage

    def stage_all(run, spec, frames: dict[str, pl.DataFrame]) -> dict[str, int]:
        order = ORDER if "conversation_map" in frames else ITEM_ORDER
        return {kind: stage.stage(run, spec, kind, frames[kind]) for kind in order if kind in frames}

    return stage_all


# ---- stand-ins for relate push and the master graph's Bolt session ---------------------------------------------------
class FakeRelate:
    """`relate push` as the engine sees it: arguments in, a `CliResult` out, in the shape the ledger reads.

    It reads the real push store (the engine has closed its writer by then, as it must for the real binary) and reports
    one entity per node label and per (start label, type, end label), `batches` as the planned count, and a
    `(dangling)` entity for relationships a `--labels` push leaves out. `fail_at` names the entity whose first batch
    fails with HTTP 400: the entities before it land, it and the rest do not. `unreachable` makes every real push fail
    before it sends anything, as a refused connection does."""

    def __init__(self, fail_at: str | None = None, unreachable: bool = False):
        self.fail_at, self.unreachable = fail_at, unreachable
        self.calls: list[list[str]] = []

    @property
    def real_pushes(self) -> list[list[str]]:
        return [c for c in self.calls if "--dry-run" not in c]

    @property
    def dry_runs(self) -> list[list[str]]:
        return [c for c in self.calls if "--dry-run" in c]

    @staticmethod
    def selector(call: list[str]) -> tuple[str, list[str]]:
        flag = "--labels" if "--labels" in call else "--types"
        return flag, call[call.index(flag) + 1].split(",")

    def __call__(self, args, *, check=True, timeout=None, settings=None) -> CliResult:
        self.calls.append(list(args))
        dry, as_json = "--dry-run" in args, "--json" in args
        batch = int(args[args.index("--batch-size") + 1])
        entities = self._entities(args)
        err = ""
        failing = None if dry else self.fail_at
        landed = not dry and not self.unreachable
        for e in entities:
            if e["entity"] == "(dangling)":
                continue
            if self.unreachable and not dry:
                err = err or f"Error: push failed: pre-read of {e['entity']} failed: {REFUSED}"
                e["batches"] = 0
            elif failing and e["entity"] == failing:
                e["batches"], landed = 0, False
                err = f"Error: push failed: batch 1 of {e['entity']} (rows 0..{e['total']}) failed: HTTP 400: {HTTP_400}"
            elif landed or dry:
                e["batches"] = math.ceil(e["total"] / batch) if e["total"] else 0
            else:
                e["batches"] = 0
            e["created"] = e["total"] if (landed or dry) else 0
        report = {"bytesSent": 0, "dryRun": dry, "elapsedMs": 1, "entities": entities,
                  "rowsSent": 0 if dry else sum(e["total"] for e in entities if e["batches"]), "statementsSent": 0}
        rc = 1 if err else 0
        if dry and not as_json:
            text = "\n".join(f"{e['entity']:60}{e['total']:>6}" for e in entities) + "\ndry run: nothing was sent\n"
            return CliResult(rc, text, "")
        return CliResult(rc, json.dumps(report), err + ("\n" if err else ""), report)

    def _entities(self, args: list[str]) -> list[dict]:
        conn = open_store(args[args.index("--database") + 1], read_only=True)
        try:
            counts = {r["l"]: r["n"] for r in rows(conn, "MATCH (n) UNWIND labels(n) AS l RETURN l, count(n) AS n")}
            rels = sorted(rows(conn, "MATCH (a)-[r]->(b) RETURN labels(a)[0] AS a, type(r) AS t, labels(b)[0] AS b, "
                                     "count(r) AS n"), key=lambda r: (r["t"], r["a"], r["b"]))
            ends = {}
            for r in rels:
                for side in ("a", "b"):
                    q = f"MATCH (a:{r['a']})-[:{r['t']}]->(b:{r['b']}) RETURN count(DISTINCT {side}) AS n"
                    ends[(r["t"], r["a"], r["b"], side)] = rows(conn, q)[0]["n"]
        finally:
            conn.close()

        def node(label: str, n: int) -> dict:
            return {"entity": label, "kind": "node", "total": n, "created": 0, "updated": 0, "batches": 0,
                    "skipped": dict.fromkeys(("dangling", "policy", "remoteNewer", "unkeyed"), 0)}

        def rel(r: dict) -> dict:
            return {**node(f"({r['a']})-[:{r['t']}]->({r['b']})", r["n"]), "kind": "relationship"}

        flag, names = self.selector(args)
        if flag == "--labels":
            out = [node(label, counts[label]) for label in names if counts.get(label)]
            out += [rel(r) for r in rels if r["a"] in names and r["b"] in names]
            left_out = sum(r["n"] for r in rels if r["a"] not in names or r["b"] not in names)
            if left_out:
                out.append({**node("(dangling)", left_out), "kind": "relationship",
                            "skipped": {"dangling": left_out, "policy": 0, "remoteNewer": 0, "unkeyed": 0}})
            return out
        picked = [r for r in rels if r["t"] in names]
        nodes: dict[str, int] = {}
        for r in picked:
            for side, label in (("a", r["a"]), ("b", r["b"])):
                nodes[label] = max(nodes.get(label, 0), ends[(r["t"], r["a"], r["b"], side)])
        return [*(node(label, n) for label, n in nodes.items()), *(rel(r) for r in picked)]


class _Record(dict):
    def data(self) -> dict:
        return dict(self)


class _Result(list):
    def __init__(self, data, summary):
        super().__init__(_Record(r) for r in data)
        self._summary = summary

    def consume(self):
        return self._summary

    def single(self):
        return self[0] if self else None

    def data(self):
        return [dict(r) for r in self]


class FakeSession:
    """The master graph's Bolt session: records every statement, answers reads from what it is told.

    `missing`: label -> keys the master graph lacks (every other customer key is there). `taken`: label or relationship
    type -> {key: run id} already on the master graph. `constraints`: `(label, key)` uniqueness constraints it has.
    `marked`: label -> [(key, properties)], the nodes the retract's property reads find. It is its own transaction."""

    def __init__(self, missing=None, taken=None, constraints=(), marked=None):
        self.missing = {k: set(v) for k, v in (missing or {}).items()}
        self.taken = taken or {}
        self.constraints = list(constraints)
        self.marked = marked or {}
        self.statements: list[tuple[str, dict]] = []
        self.modes: list[str] = []
        self._mode = "auto"

    def answer(self, query: str, params: dict) -> list[dict]:
        if query.startswith("SHOW CONSTRAINTS"):
            return [{"labelsOrTypes": [label], "properties": [key]} for label, key in self.constraints]
        label = query.split(":", 1)[1].split(")", 1)[0].split(" ", 1)[0].strip("`") if ":" in query else ""
        if "IN $keys" in query and " AS r" in query:  # own nodes or keyed relationships already there
            rtype = query.split("[x:", 1)[1].split("]", 1)[0].strip("`") if "[x:" in query else label
            held = self.taken.get(rtype, {})
            return [{"k": k, "r": held[k]} for k in params.get("keys", []) if k in held]
        if "IN $keys" in query and " AS k" in query:  # customer keys on the master graph
            return [{"k": k} for k in params.get("keys", []) if k not in self.missing.get(label, set())]
        if "UNWIND $rows" in query and "count(*) AS n" in query:
            return [{"n": 0}]
        if "RETURN count(*) AS c" in query:
            return [{"c": 0}]
        scope = re.search(r"WHERE n\.`?(\w+)`? = \$run", query)
        if scope and label in self.marked:  # the retract's reads of a property target's nodes
            nodes = [(k, p) for k, p in self.marked[label] if scope.group(1) in p]
            if "UNWIND keys(n)" in query:
                return [{"n": name} for name in sorted({x for _, p in nodes for x in p if x.startswith(params["prefix"])})]
            return [{"k": k} for k, _ in nodes]
        return []

    def run(self, query, parameters=None, **params):
        params = {**(parameters or {}), **params}
        self.statements.append((query, params))
        self.modes.append(self._mode)
        made = len(params.get("rows", []))
        summary = SimpleNamespace(counters=SimpleNamespace(nodes_created=made, relationships_created=made))
        return _Result(self.answer(query, params), summary)

    def execute_read(self, fn, *args):
        self._mode = "read"
        try:
            return fn(self, *args)
        finally:
            self._mode = "auto"

    def execute_write(self, fn, *args):
        self._mode = "write"
        try:
            return fn(self, *args)
        finally:
            self._mode = "auto"

    def writes(self) -> list[tuple[str, dict]]:
        words = ("MERGE", "CREATE", "DELETE", "REMOVE", " SET ")
        return [(q, p) for q, p in self.statements if any(w in q.upper() for w in words)]


MODULES_WITH_BOLT = ("lab.writeback.review", "lab.writeback.push", "lab.writeback.retract")


def patch(monkeypatch, relate: FakeRelate | None = None, session: FakeSession | None = None):
    """Every `relate` call the engine makes goes to `relate`; every Bolt session it opens is `session`."""
    if relate is not None:
        monkeypatch.setattr("lab.roundtrip.push.relate_cli", relate)

    @contextmanager
    def fake(settings=None):
        yield session

    if session is not None:
        for module in MODULES_WITH_BOLT:
            monkeypatch.setattr(f"{module}.neo4j_session", fake)
    return relate, session


@pytest.fixture
def wb_fakes():
    return SimpleNamespace(Relate=FakeRelate, Session=FakeSession, patch=patch)


# ---- live --------------------------------------------------------------------------------------------------------------
@pytest.fixture
def wb_neo4j(monkeypatch):
    """Settings pointed at the write-back suite's own throwaway Neo4j: `LAB_TEST_WRITEBACK_NEO4J_BOLT_PORT` (default
    31697) and `LAB_TEST_WRITEBACK_NEO4J_HTTP_PORT` (default 31484), the password in `NEO4J_PASSWORD`. No other suite's
    ports are read. The tests wipe what they are pointed at, so a host that is not local is refused."""
    bolt = os.environ.get("LAB_TEST_WRITEBACK_NEO4J_BOLT_PORT", "31697")
    http = os.environ.get("LAB_TEST_WRITEBACK_NEO4J_HTTP_PORT", "31484")
    monkeypatch.setenv("NEO4J_URI", f"bolt://localhost:{bolt}")
    monkeypatch.setenv("NEO4J_QUERY_URI", f"http://localhost:{http}")
    monkeypatch.delenv("LAB_PERSON_CONFIRMS", raising=False)
    s = reload_settings()
    for uri in (s.neo4j_uri, s.query_uri):
        if urlparse(uri).hostname not in ("localhost", "127.0.0.1"):
            pytest.fail(f"the write-back live tests wipe the database; refusing {uri}")
    yield s
    reload_settings()
