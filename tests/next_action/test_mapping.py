"""The conversation map (page 09, "The map"): vectors never see an outcome, the map is deterministic for its seed, the
two map tables carry the frozen columns and a summary for every tree node, what the map stages through the write-back
engine is those tables, and `map_out` answers from the tree."""
from __future__ import annotations

import ast
from pathlib import Path

import polars as pl
import pytest

np = pytest.importorskip("numpy")

from lab.common.store import open_store  # noqa: E402
from lab.packs.next_action.contracts.graph import CONVERSATION  # noqa: E402
from lab.packs.next_action.contracts.manifest import NextActionRunSpec  # noqa: E402
from lab.packs.next_action.graphdata.frames import GraphFrames, read_graph  # noqa: E402
from lab.packs.next_action.graphdata.hetero import to_hetero  # noqa: E402
from lab.packs.next_action.graphdata.store import build_store  # noqa: E402
from lab.packs.next_action.mapping import pipeline  # noqa: E402
from lab.packs.next_action.mapping.pool import (  # noqa: E402
    BLOCKS,
    DEFAULT_RECIPE,
    PoolRecipe,
    block_widths,
    conversation_vectors,
    without_closing_turns,
)
from lab.packs.next_action.run import NextActionRun  # noqa: E402
from lab.packs.next_action.sim.writer import generate  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
MAPPING = REPO / "lab" / "packs" / "next_action" / "mapping"
CORE_MAPPING = REPO / "lab" / "mapping"
BANNED = ("outcome", "defeat", "quality", "csat", "split", "answer_key", "handoff_required", "repeat_contact")
VECTOR_CODE = [MAPPING / "pool.py", MAPPING / "pipeline.py",
               *(CORE_MAPPING / n for n in ("embed.py", "reduce.py", "cluster.py", "tree.py", "layout.py", "pipeline.py"))]


@pytest.fixture(scope="module")
def frames(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("next-action-map")
    generate(root / "frames", "small")
    return root / "frames"


@pytest.fixture(scope="module")
def graph(frames, tmp_path_factory) -> GraphFrames:
    store = tmp_path_factory.mktemp("next-action-map-store") / "store"
    build_store(frames, store)
    conn = open_store(store, read_only=True)
    try:
        return read_graph(conn)
    finally:
        conn.close()


def node_vectors(hetero, dim: int = 8) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(3)
    return {label: rng.normal(size=(len(keys), dim)) for label, keys in hetero.keys.items()}


def _code_strings(path: Path) -> list[str]:
    """Identifiers, attribute names and string literals of a module, docstrings left out."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.FunctionDef | ast.ClassDef) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            out.append(n.value)
        elif isinstance(n, ast.Name):
            out.append(n.id)
        elif isinstance(n, ast.Attribute):
            out.append(n.attr)
        elif isinstance(n, ast.arg):
            out.append(n.arg)
    return out


@pytest.mark.parametrize("path", VECTOR_CODE, ids=lambda p: p.relative_to(REPO).as_posix())
def test_the_vector_code_never_names_an_outcome_or_the_answer_key(path):
    found = [s for s in _code_strings(path) if any(b in s.lower() for b in BANNED)]
    assert not found, f"{path.name} names {found}"


def test_conversations_that_differ_only_in_outcome_get_the_same_vector(graph):
    hetero = to_hetero(graph)
    vecs = node_vectors(hetero)
    _, before = conversation_vectors(graph, hetero, vecs, DEFAULT_RECIPE)
    conv = graph.nodes[CONVERSATION]
    flipped = conv.with_columns(
        pl.when(pl.col("outcome") == "resolved").then(pl.lit("abandoned")).otherwise(pl.lit("resolved")).alias("outcome"),
        (~pl.col("defeat")).alias("defeat"), (100.0 - pl.col("quality")).alias("quality"),
        pl.col("csat").reverse().alias("csat"), pl.col("split").reverse().alias("split"),
        (~pl.col("handoff_required")).alias("handoff_required"), pl.col("turns").reverse().alias("turns"),
        pl.col("clarifying_questions").reverse().alias("clarifying_questions"),
        pl.col("repeated_actions").reverse().alias("repeated_actions"))
    assert flipped["outcome"].to_list() != conv["outcome"].to_list()
    twin = GraphFrames(nodes={**graph.nodes, CONVERSATION: flipped}, rels=graph.rels)
    ids, after = conversation_vectors(twin, to_hetero(twin), vecs, DEFAULT_RECIPE)
    assert ids == sorted(conv["conversation_id"].to_list())
    assert np.array_equal(before, after)


def test_the_closing_turn_is_left_out_and_the_conversations_stay(graph):
    closing = set(graph.nodes["Action"].filter(pl.col("ends_conversation"))["action_id"])
    cut = without_closing_turns(graph)
    assert cut.nodes[CONVERSATION].height == graph.nodes[CONVERSATION].height
    assert cut.nodes["Turn"].height < graph.nodes["Turn"].height
    assert not closing & set(cut.rels["TOOK"]["end"])
    assert set(cut.rels["HAS_TURN"]["end"]) == set(cut.nodes["Turn"]["turn_id"])


def test_the_width_is_what_the_blocks_say(graph):
    hetero = to_hetero(graph)
    for recipe in (DEFAULT_RECIPE, PoolRecipe(weights={b: 1.0 for b in BLOCKS}, device_gate=True),
                   PoolRecipe(weights={"s_order": 1.0}, drop_closing=False)):
        _, v = conversation_vectors(graph, hetero, node_vectors(hetero), recipe)
        widths = block_widths(recipe, 8, graph.nodes["Firmware"].height)
        assert v.shape[1] == sum(widths.values()) and np.isfinite(v).all()


# The cluster sizes for the 120 conversations of `small`. The defaults (30 and 10, decision 71) were chosen on the default
# 700. At 120 a headline cluster of 30 is a quarter of the rows, and the map can find none: it found one or more on
# Windows and none on Linux, where the same seed gives slightly different vectors (page 98).
SMALL_MAP = {"LAB_NEXT_ACTION_HDBSCAN_MIN_CLUSTER": "10", "LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER": "5"}


@pytest.fixture(scope="module")
def mapped(frames, tmp_path_factory):
    """Two runs of the map on the same frames, each with its own run store, with cluster sizes that suit 120 rows."""
    from lab.settings import reload_settings

    runs = []
    with pytest.MonkeyPatch.context() as mp:
        for name, value in SMALL_MAP.items():
            mp.setenv(name, value)
        reload_settings()
        for i in range(2):
            data = tmp_path_factory.mktemp(f"next-action-run-{i}")
            run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames), vectors=True),
                                       data_dir=data)
            build_store(frames, run.paths.store)
            counts = pipeline.map_run(run)
            run.reload()
            runs.append((run, counts))
        yield runs
        for run, _ in runs:
            run.close()
    reload_settings()


def staged(run, kind: str) -> pl.DataFrame:
    return pl.read_parquet(sorted(run.paths.staged.glob(f"{kind}-*.parquet"))[-1])


def test_the_map_is_deterministic_for_its_seed(mapped):
    from lab.mapping.pipeline import TREE_FILE

    (a, _), (b, _) = mapped
    ta, tb = (pl.read_parquet(r.paths.artifacts / TREE_FILE) for r in (a, b))
    keys = ("cluster_key", "parent_key")  # these name the run, not the map
    assert ta.drop(*keys).equals(tb.drop(*keys))
    from lab.common.store import rows

    q = ("MATCH (c:Conversation) RETURN c.conversation_id AS id, c.map_x AS x, c.map_y AS y, c.map_cluster AS k "
         "ORDER BY id")
    assert rows(a.push_store(), q) == rows(b.push_store(), q)
    a.close()
    b.close()


def test_map_run_records_its_steps_and_stages_every_conversation(mapped):
    run, counts = mapped[0]
    assert counts["conversations"] == 120 and counts["clusters"] >= 1
    assert counts["noise"] <= counts["conversations"]
    m = run.manifest
    assert m.step("embed").status.value == "done" and m.step("map").status.value == "done"
    assert m.step("map").counts["conversations"] == 120
    assert "frames" in m.relate["map"] and "not pulled" in m.relate["map"]
    assert m.params["map_span"] == pipeline.MAP_SPAN and m.params["vector_dim"] > 0
    assert m.step("stage").counts["conversation_map"] == 120 and m.step("stage").counts["cluster_member"] == 120
    assert m.step("stage").counts["cluster"] == counts["tree_nodes"]
    assert m.step("stage").counts["conversation_next_action"] == 120


def test_the_staged_map_is_plain_floats_and_each_conversation_has_one_member_link(mapped):
    run, _ = mapped[0]
    conv = staged(run, "conversation_map")
    assert conv["map_x"].dtype == pl.Float64 and conv["map_y"].dtype == pl.Float64
    assert set(conv["map_run_id"]) == {run.id}
    span = max(conv["map_x"].max() - conv["map_x"].min(), conv["map_y"].max() - conv["map_y"].min())
    assert span == pytest.approx(pipeline.MAP_SPAN, abs=0.01)
    assert abs(conv["map_x"].mean()) < pipeline.MAP_SPAN / 2
    assert staged(run, "conversation_next_action")["next_action_embedding"].dtype == pl.List(pl.Float64)  # vectors=True
    noise = conv.filter(pl.col("map_cluster") < 0)
    assert noise["map_cluster_key"].null_count() == noise.height and (noise["map_cluster_prob"] == 0).all()
    members = staged(run, "cluster_member")["conversation_id"]
    assert members.n_unique() == members.len() == conv.height == 120


def test_cluster_summaries_are_template_sentences_from_counts(mapped):
    run, _ = mapped[0]
    clusters = staged(run, "cluster").filter(pl.col("headline"))
    assert clusters.height >= 1
    for row in clusters.to_dicts():
        assert row["summary"].startswith(f"A cluster of {row['size']} conversations about ")
        assert "ended in defeat" in row["summary"] and "mean quality" in row["summary"] and "Most common path" in row["summary"]


def test_map_out_answers_from_what_was_staged(mapped):
    run, counts = mapped[0]
    out = pipeline.map_out(run)
    assert out.run_id == run.id and out.conversations == 120 and out.noise == counts["noise"]
    assert out.clustered == 120 - out.noise and len(out.clusters) == counts["clusters"]
    assert [c.label for c in out.clusters] == sorted(c.label for c in out.clusters)
    assert out.params["map_span"] == pipeline.MAP_SPAN
    assert sum(c.size for c in out.clusters) == out.clustered


def test_map_out_before_a_map_is_an_error(data_dir, tmp_path):
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(tmp_path)), data_dir=data_dir)
    with pytest.raises(pipeline.NothingMapped, match="no map yet"):
        pipeline.map_out(run)


# ---- the two map tables -----------------------------------------------------------------------------------------------
def test_the_map_writes_the_two_tables_with_the_frozen_columns(mapped):
    from lab.mapping.pipeline import POINTS_FILE, POINTS_SCHEMA, TREE_FILE, TREE_SCHEMA
    from lab.packs.next_action.mapping.summarize import SUMMARY_SCHEMA

    run, counts = mapped[0]
    points = pl.read_parquet(run.paths.artifacts / POINTS_FILE)
    tree = pl.read_parquet(run.paths.artifacts / TREE_FILE)
    assert points.schema == pl.Schema(POINTS_SCHEMA) and points.height == 120
    assert tree.schema == pl.Schema({**TREE_SCHEMA, **SUMMARY_SCHEMA}) and tree.height == counts["tree_nodes"]
    assert run.manifest.params["map_tree"] in ("condensed tree", "two fits", "root only")
    assert sorted(tree["member_keys"].explode().drop_nulls()) == sorted(points["member_key"]), "one HAS_MEMBER each"
    assert set(points["leaf_key"]) <= set(tree["cluster_key"])
    heads = tree.filter(pl.col("headline"))
    assert heads.height == counts["clusters"] and set(tree["level"]) <= {0, 1, 2}
    assert set(points["cluster_key"].drop_nulls()) == set(heads["cluster_key"])


def test_the_tables_are_what_was_staged(mapped):
    from lab.mapping.pipeline import POINTS_FILE, TREE_FILE

    run, _ = mapped[0]
    points = pl.read_parquet(run.paths.artifacts / POINTS_FILE).sort("member_key")
    conv = staged(run, "conversation_map").sort("conversation_id")
    assert points["member_key"].to_list() == conv["conversation_id"].to_list()
    assert points["x"].to_list() == conv["map_x"].to_list() and points["y"].to_list() == conv["map_y"].to_list()
    assert points["cluster"].to_list() == conv["map_cluster"].to_list()
    assert points["leaf_key"].to_list() == conv["map_leaf_key"].to_list()
    assert points["prob"].to_list() == conv["map_cluster_prob"].to_list()
    tree = pl.read_parquet(run.paths.artifacts / TREE_FILE)
    nodes = staged(run, "cluster")
    assert sorted(nodes["cluster_key"]) == sorted(tree["cluster_key"]) and set(nodes["member_label"]) == {"Conversation"}
    splits = staged(run, "cluster_split")
    assert sorted(splits.rows()) == sorted(tree.filter(pl.col("parent_key").is_not_null())
                                           .select("parent_key", "cluster_key").rows())


def test_every_tree_node_has_a_summary_and_the_root_speaks_for_all(mapped):
    from lab.mapping.pipeline import TREE_FILE

    run, _ = mapped[0]
    tree = pl.read_parquet(run.paths.artifacts / TREE_FILE)
    root = tree.filter(pl.col("level") == 0).row(0, named=True)
    assert root["summary"].startswith("All 120 conversations, most often about ") and root["size"] == 120
    for row in tree.filter(pl.col("level") > 0).to_dicts():
        assert row["summary"].startswith(f"A cluster of {row['size']} conversations about ")
        assert "ended in defeat" in row["summary"] and 0 <= row["defeat_rate"] <= 1 and row["top_issue"]


def test_no_two_conversations_share_a_spot(mapped):
    from scipy.spatial.distance import pdist

    from lab.settings import get_settings

    run, _ = mapped[0]
    conv = staged(run, "conversation_map")
    radius = get_settings().next_action_map_spread_radius
    closest = float(pdist(conv.select("map_x", "map_y").to_numpy()).min())
    assert closest > 0 and (radius == 0 or closest >= radius * 0.98)
