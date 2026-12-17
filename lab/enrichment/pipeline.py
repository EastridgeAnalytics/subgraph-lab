"""End-to-end General Enrichment pipeline: pull into Relate -> enrich with GDS -> stage -> dry-run review -> human push."""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from typing import Any

import polars as pl

from lab.api.errors import ApiError, NotFound
from lab.api.ops import check_run_id, require_fresh_review
from lab.common.log import get_logger
from lab.common.store import rows as store_rows
from lab.contracts.api import GraphEdge, GraphNode, PushResult
from lab.contracts.manifest import StepStatus
from lab.enrichment.algorithms import AlgoOutcome, NodeEnrichment, run_algorithms
from lab.enrichment.contracts import (
    EnrichCheckQuery,
    EnrichCommunitySummary,
    EnrichManifest,
    EnrichNodeRow,
    EnrichResults,
    EnrichReview,
    EnrichRunRequest,
    EnrichRunsList,
    EnrichRunStarted,
    EnrichRunSummary,
)
from lab.enrichment.run import EnrichmentRun, list_enrichment_runs
from lab.enrichment.slice import ExtractedNode, ExtractedRel, fetch_subgraph
from lab.roundtrip.loader import load_rows
from lab.roundtrip.queries import ident
from lab.settings import get_settings
from lab.writeback import push as wb_push
from lab.writeback import review as wb_review
from lab.writeback import stage as wb_stage

log = get_logger("enrichment.pipeline")

RESULTS_FILE = "results.json"
GRAPH_PREVIEW_CAP = 180
TABLE_ROW_CAP = 500
_OWN_MARKERS = frozenset({"LabRun", "NextActionRun", "NextActionSeed", "EnrichmentRun", "Alert", "RiskCommunity", "MapCluster", "ReplayStep"})
_LOCK = threading.Lock()
_HELD: set[str] = set()


def _claim(run_id: str):
    class _Guard:
        def __enter__(self):
            with _LOCK:
                if run_id in _HELD:
                    raise ApiError(409, f"enrichment run {run_id} is busy; wait for it to finish")
                _HELD.add(run_id)

        def __exit__(self, *_):
            with _LOCK:
                _HELD.discard(run_id)

    return _Guard()


def load_run(run_id: str) -> EnrichmentRun:
    check_run_id(run_id)
    try:
        return EnrichmentRun(run_id)
    except FileNotFoundError as e:
        raise NotFound(f"no enrichment run {run_id}") from e


def list_runs() -> EnrichRunsList:
    summaries: list[EnrichRunSummary] = []
    for rid in list_enrichment_runs():
        try:
            r = EnrichmentRun(rid)
            m = r.manifest
            pull_counts = m.step("pull").counts
            pushed = m.step("push").status is StepStatus.DONE
            summaries.append(
                EnrichRunSummary(
                    run_id=rid,
                    status=m.status,
                    created_at=m.created_at,
                    finished_at=m.finished_at,
                    mode=m.mode,
                    algorithms=list(m.algorithms),
                    prefix=m.prefix,
                    weight_property=m.weight_property,
                    nodes=int(pull_counts.get("nodes", 0)),
                    relationships=int(pull_counts.get("relationships", 0)),
                    pushed=pushed,
                )
            )
        except Exception:  # noqa: BLE001
            continue
    return EnrichRunsList(runs=summaries)


def _pull_into_relate(run: EnrichmentRun, nodes: list[ExtractedNode], rels: list[ExtractedRel]) -> dict[str, str]:
    """Load the extracted subgraph cleanly into `run.store()` (a portable Relate file)."""
    req = run.request
    allowed_targets = set(req.target_labels) if req.target_labels else None

    # Discover which labels have valid keys (for write-back)
    label_keys: dict[str, str] = {}
    for n in nodes:
        if n.primary_label in _OWN_MARKERS:
            continue
        if allowed_targets and n.primary_label not in allowed_targets:
            continue
        if n.key_prop and n.key_value is not None:
            label_keys.setdefault(n.primary_label, n.key_prop)

    if not label_keys:
        raise ApiError(
            400,
            "none of the nodes returned by this slice have a unique key property to merge back onto Neo4j. "
            "Include at least one keyed label (such as Account, Conversation, Customer, Device, or Asset).",
        )

    conn = run.store()
    label_of_eid: dict[str, str] = {}
    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for n in nodes:
        label_of_eid[n.element_id] = n.primary_label
        props: dict[str, Any] = {
            "_eid": n.element_id,
            "_key_prop": n.key_prop or "",
            "_key_value": str(n.key_value) if n.key_value is not None else "",
            "_key_is_int": isinstance(n.key_value, int) and not isinstance(n.key_value, bool),
        }
        # Carry scalar and float-list properties cleanly into the local Relate store
        for k, v in n.props.items():
            if not k.startswith("_") and (
                isinstance(v, str | int | float | bool)
                or (isinstance(v, list) and all(isinstance(x, int | float) and not isinstance(x, bool) for x in v))
            ):
                props[k] = v
        by_label[n.primary_label].append({"eid": n.element_id, "props": props})

    for lbl, batch_rows in by_label.items():
        conn.execute(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{ident(lbl)}) REQUIRE n._eid IS UNIQUE")
        stmt = (
            f"UNWIND $rows AS r "
            f"MERGE (n:{ident(lbl)} {{_eid: r.eid}}) "
            f"SET n += r.props"
        )
        load_rows(conn, stmt, batch_rows)

    by_rel: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    seen_rtypes: set[str] = set()
    for r in rels:
        s_lbl = label_of_eid.get(r.start_id)
        e_lbl = label_of_eid.get(r.end_id)
        if not s_lbl or not e_lbl:
            continue
        seen_rtypes.add(r.type)
        rprops = {
            k: v for k, v in r.props.items()
            if not k.startswith("_") and isinstance(v, str | int | float | bool)
        }
        by_rel[(s_lbl, r.type, e_lbl)].append({"rid": r.element_id, "s": r.start_id, "e": r.end_id, "props": rprops})

    for rtype in sorted(seen_rtypes):
        conn.execute(f"CREATE CONSTRAINT IF NOT EXISTS FOR ()-[r:{ident(rtype)}]-() REQUIRE r._rid IS UNIQUE")

    for (s_lbl, rtype, e_lbl), rel_rows in by_rel.items():
        stmt = (
            f"UNWIND $rows AS r "
            f"MATCH (a:{ident(s_lbl)} {{_eid: r.s}}), (b:{ident(e_lbl)} {{_eid: r.e}}) "
            f"MERGE (a)-[rel:{ident(rtype)} {{_rid: r.rid}}]->(b) "
            f"SET rel += r.props"
        )
        load_rows(conn, stmt, rel_rows)

    return label_keys


def _props_preview(props: dict[str, Any], key_prop: str | None) -> str:
    bits: list[str] = []
    # Highlight ring / name / risk_score / country / status / amount first when present
    priority = ("ring", "name", "title", "family", "model_code", "outcome", "risk_score", "country", "status")
    ordered = sorted(
        props.keys(),
        key=lambda k: (priority.index(k) if k in priority else len(priority), k),
    )
    for k in ordered:
        if k.startswith("_") or k == key_prop:
            continue
        v = props[k]
        if v is None or isinstance(v, list | dict):
            continue
        s = f"{v:.3f}" if isinstance(v, float) else str(v).strip()
        if not s:
            continue
        bits.append(f"{k}: {s[:36]}")
        if len(bits) >= 3:
            break
    return " · ".join(bits)


def _read_from_relate(run: EnrichmentRun) -> tuple[list[dict[str, Any]], list[tuple[str, str, str, float | None]]]:
    conn = run.store()
    weight_prop = run.request.weight_property
    raw_nodes = store_rows(
        conn,
        "MATCH (n) WHERE n._eid IS NOT NULL "
        "RETURN n._eid AS node_id, labels(n)[0] AS label, n._key_prop AS key_prop, "
        "n._key_value AS key_value, coalesce(n._key_is_int, false) AS key_is_int, properties(n) AS props",
    )
    nodes: list[dict[str, Any]] = []
    for r in raw_nodes:
        kp = r["key_prop"] or None
        kv_raw = r["key_value"]
        if not kp or kv_raw == "":
            kv: str | int | None = None
        elif r["key_is_int"]:
            try:
                kv = int(kv_raw)
            except ValueError:
                kv = str(kv_raw)
        else:
            kv = str(kv_raw)
        pdict = dict(r.get("props") or {})
        nodes.append({
            "node_id": str(r["node_id"]),
            "label": str(r["label"]),
            "key_prop": kp,
            "key_value": kv,
            "props_preview": _props_preview(pdict, kp),
        })

    raw_edges = store_rows(
        conn,
        "MATCH (a)-[r]->(b) WHERE a._eid IS NOT NULL AND b._eid IS NOT NULL "
        "RETURN a._eid AS s, b._eid AS e, type(r) AS t, properties(r) AS props",
    )
    edges: list[tuple[str, str, str, float | None]] = []
    for r in raw_edges:
        w: float | None = None
        if weight_prop:
            p = dict(r.get("props") or {})
            raw_w = p.get(weight_prop)
            if isinstance(raw_w, int | float) and not isinstance(raw_w, bool):
                w = float(raw_w)
        edges.append((str(r["s"]), str(r["e"]), str(r["t"]), w))
    return nodes, edges


def _write_enrichment_to_run_store(run: EnrichmentRun, outcome: AlgoOutcome) -> None:
    """Write computed <prefix>* properties back onto the local Relate run store too, so `relate serve` on
    ports 7474 / 7687 / 7475 immediately exposes the enriched subgraph for inspection."""
    prefix = run.manifest.prefix
    algos = set(run.manifest.algorithms)
    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in outcome.nodes.values():
        p: dict[str, Any] = {}
        if "pagerank" in algos and e.pagerank is not None:
            p[f"{prefix}pagerank"] = float(e.pagerank)
        if "louvain" in algos and e.community is not None:
            p[f"{prefix}community"] = int(e.community)
        if "betweenness" in algos and e.betweenness is not None:
            p[f"{prefix}betweenness"] = float(e.betweenness)
        if "wcc" in algos and e.component is not None:
            p[f"{prefix}component"] = int(e.component)
        if "degree" in algos and e.degree is not None:
            p[f"{prefix}degree"] = int(e.degree)
            p[f"{prefix}degree_centrality"] = float(e.degree_centrality or 0.0)
        if "triangles" in algos and e.triangles is not None:
            p[f"{prefix}triangles"] = int(e.triangles)
            p[f"{prefix}clustering"] = float(e.clustering or 0.0)
        if "node2vec" in algos and e.embedding is not None:
            p[f"{prefix}embedding"] = [float(x) for x in e.embedding]
        if p:
            by_label[e.label].append({"eid": e.node_id, "props": p})

    conn = run.store()
    for lbl, batch_rows in by_label.items():
        stmt = f"UNWIND $rows AS r MATCH (n:{ident(lbl)} {{_eid: r.eid}}) SET n += r.props"
        load_rows(conn, stmt, batch_rows)


def _build_results(
    run: EnrichmentRun,
    outcome: AlgoOutcome,
    typed_edges: list[tuple[str, str, str]],
    previews: dict[str, str] | None = None,
) -> EnrichResults:
    prev_map = previews or {}
    keyed = run.manifest.label_keys
    writable_rows: list[NodeEnrichment] = [
        e for e in outcome.nodes.values() if e.label in keyed and e.key_prop == keyed[e.label] and e.key_value is not None
    ]

    # Sort highest PageRank / degree / betweenness first
    def rank_key(e: NodeEnrichment):
        return (
            -(e.pagerank if e.pagerank is not None else -1.0),
            -(e.degree if e.degree is not None else -1),
            -(e.betweenness if e.betweenness is not None else -1.0),
            e.label,
            str(e.key_value or e.node_id),
        )

    writable_rows.sort(key=rank_key)

    node_rows: list[EnrichNodeRow] = []
    for e in writable_rows[:TABLE_ROW_CAP]:
        emb_prev = None
        if e.embedding:
            emb_prev = "[" + ", ".join(f"{x:.3f}" for x in e.embedding[:4]) + ", ...]"
        node_rows.append(
            EnrichNodeRow(
                node_id=e.node_id,
                label=e.label,
                key_prop=e.key_prop or "",
                key_value=e.key_value if e.key_value is not None else e.node_id,
                props_preview=prev_map.get(e.node_id, ""),
                pagerank=e.pagerank,
                community=e.community,
                betweenness=e.betweenness,
                component=e.component,
                degree=e.degree,
                degree_centrality=e.degree_centrality,
                triangles=e.triangles,
                clustering=e.clustering,
                embedding_dim=len(e.embedding) if e.embedding else None,
                embedding_preview=emb_prev,
            )
        )

    # Community breakdown (when Louvain ran)
    comm_groups: dict[int, list[NodeEnrichment]] = defaultdict(list)
    for e in outcome.nodes.values():
        if e.community is not None:
            comm_groups[e.community].append(e)
    communities: list[EnrichCommunitySummary] = []
    for cid, members in sorted(comm_groups.items(), key=lambda x: (-len(x[1]), x[0]))[:12]:
        members.sort(key=rank_key)
        lbl_counts: dict[str, int] = defaultdict(int)
        for m in members:
            lbl_counts[m.label] += 1
        top_label = max(lbl_counts.items(), key=lambda x: x[1])[0]
        prs = [m.pagerank for m in members if m.pagerank is not None]
        mean_pr = round(sum(prs) / len(prs), 5) if prs else None
        top_m = members[0]
        top_node = str(top_m.key_value) if top_m.key_value is not None else top_m.node_id
        communities.append(
            EnrichCommunitySummary(
                community=cid,
                size=len(members),
                top_label=top_label,
                mean_pagerank=mean_pr,
                top_node=top_node,
            )
        )

    # Basic visual subgraph preview: seed with top-ranked nodes and pull in direct neighbors up to GRAPH_PREVIEW_CAP
    # so bridging nodes (such as Person between Account and Device) stay connected instead of leaving isolated perimeter dots.
    all_ranked = sorted(outcome.nodes.values(), key=rank_key)
    if len(all_ranked) <= GRAPH_PREVIEW_CAP:
        shown_list = all_ranked
    else:
        adj_map: dict[str, list[str]] = defaultdict(list)
        for s, t, _ in typed_edges:
            adj_map[s].append(t)
            adj_map[t].append(s)
        picked_ids: list[str] = []
        picked_set: set[str] = set()
        for seed_node in all_ranked:
            if len(picked_ids) >= GRAPH_PREVIEW_CAP:
                break
            if seed_node.node_id not in picked_set:
                picked_set.add(seed_node.node_id)
                picked_ids.append(seed_node.node_id)
            for nb in adj_map.get(seed_node.node_id, ())[:4]:
                if len(picked_ids) >= GRAPH_PREVIEW_CAP:
                    break
                if nb not in picked_set and nb in outcome.nodes:
                    picked_set.add(nb)
                    picked_ids.append(nb)
        shown_list = [outcome.nodes[nid] for nid in picked_ids]
    shown_ids = {e.node_id for e in shown_list}
    graph_nodes = [
        GraphNode(
            id=e.node_id,
            label=e.label,
            props={
                "display_key": str(e.key_value) if e.key_value is not None else e.node_id[-8:],
                "props_preview": prev_map.get(e.node_id, ""),
                "pagerank": e.pagerank,
                "community": e.community,
                "betweenness": e.betweenness,
                "component": e.component,
                "degree": e.degree,
                "triangles": e.triangles,
            },
        )
        for e in shown_list
    ]
    graph_edges: list[GraphEdge] = []
    seen_e: set[tuple[str, str, str]] = set()
    for s, t, rtype in typed_edges:
        if s in shown_ids and t in shown_ids and (s, t, rtype) not in seen_e:
            seen_e.add((s, t, rtype))
            graph_edges.append(GraphEdge(source=s, target=t, type=rtype, props={}))

    return EnrichResults(
        run_id=run.id,
        prefix=run.manifest.prefix,
        algorithms=list(run.manifest.algorithms),
        weight_property=run.manifest.weight_property,
        total_nodes=len(outcome.nodes),
        total_relationships=len(typed_edges),
        enriched_nodes=len(writable_rows),
        communities_count=outcome.communities_count,
        components_count=outcome.components_count,
        max_pagerank=outcome.max_pagerank,
        embedding_dim=outcome.embedding_dim,
        label_keys=dict(keyed),
        communities=communities,
        nodes=node_rows,
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
    )


def _stage_into_push_store(run: EnrichmentRun, outcome: AlgoOutcome) -> dict[str, int]:
    spec = run.spec()
    prefix = run.manifest.prefix
    algos = set(run.manifest.algorithms)
    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for e in outcome.nodes.values():
        key_prop = run.manifest.label_keys.get(e.label)
        if not key_prop or e.key_prop != key_prop or e.key_value is None:
            continue
        row: dict[str, Any] = {key_prop: e.key_value}
        if "pagerank" in algos and e.pagerank is not None:
            row[f"{prefix}pagerank"] = float(e.pagerank)
        if "louvain" in algos and e.community is not None:
            row[f"{prefix}community"] = int(e.community)
        if "betweenness" in algos and e.betweenness is not None:
            row[f"{prefix}betweenness"] = float(e.betweenness)
        if "wcc" in algos and e.component is not None:
            row[f"{prefix}component"] = int(e.component)
        if "degree" in algos and e.degree is not None:
            row[f"{prefix}degree"] = int(e.degree)
            row[f"{prefix}degree_centrality"] = float(e.degree_centrality or 0.0)
        if "triangles" in algos and e.triangles is not None:
            row[f"{prefix}triangles"] = int(e.triangles)
            row[f"{prefix}clustering"] = float(e.clustering or 0.0)
        if "node2vec" in algos and e.embedding is not None:
            row[f"{prefix}embedding"] = [float(x) for x in e.embedding]
        by_label[e.label].append(row)

    staged_counts: dict[str, int] = {}
    for target in spec.targets:
        rows_for_lbl = by_label.get(target.label, [])
        if not rows_for_lbl:
            continue
        # Deduplicate by key_prop cleanly just in case
        dedup: dict[Any, dict[str, Any]] = {}
        for r in rows_for_lbl:
            dedup[r[target.key]] = r
        df = pl.DataFrame(list(dedup.values()))
        res = wb_stage.stage(run, spec, target.kind, df)
        staged_counts[target.label] = int(res)
    return staged_counts


def execute_run(run: EnrichmentRun) -> None:
    """Execute pull -> enrich -> stage -> review for one enrichment run (push waits for human confirm)."""
    settings = get_settings()
    m = run.manifest
    with _claim(run.id):
        try:
            # 1. PULL
            m.status = StepStatus.RUNNING
            m.start("pull")
            run.save()
            t0 = time.monotonic()
            nodes, rels, _schema, note = fetch_subgraph(run.request.slice, settings)
            if len(nodes) == 0:
                raise ApiError(400, "the slice returned 0 nodes; adjust the Cypher or search query and try again")
            if len(nodes) > settings.slice_cap:
                raise ApiError(400, f"slice has {len(nodes):,} nodes, over the cap of {settings.slice_cap:,}")
            label_keys = _pull_into_relate(run, nodes, rels)
            m.label_keys = label_keys
            m.finish("pull", {"nodes": len(nodes), "relationships": len(rels), "labels": len(label_keys)},
                     note=f"{note} ({time.monotonic() - t0:.1f}s)")
            run.save()

            # 2. ENRICH
            m.start("enrich")
            run.save()
            t1 = time.monotonic()
            rel_nodes, raw_rel_edges = _read_from_relate(run)
            previews = {str(r["node_id"]): str(r.get("props_preview") or "") for r in rel_nodes}
            typed_edges = [(s, t, rtype) for s, t, rtype, _ in raw_rel_edges]
            weight_prop = run.request.weight_property
            algo_edges: list[tuple[str, str]] | list[tuple[str, str, float | None]] = (
                [(s, t, w) for s, t, _, w in raw_rel_edges]
                if weight_prop
                else [(s, t) for s, t, _, _ in raw_rel_edges]
            )
            outcome = run_algorithms(
                rel_nodes,
                algo_edges,
                run.request.algorithms,
                weight_property=weight_prop,
                embedding_dim=run.request.embedding_dim,
                seed=settings.seed,
            )
            _write_enrichment_to_run_store(run, outcome)
            results = _build_results(run, outcome, typed_edges, previews=previews)
            (run.paths.artifacts / RESULTS_FILE).write_text(results.model_dump_json(indent=2), encoding="utf-8")
            enrich_counts: dict[str, int] = {
                "nodes": results.enriched_nodes,
                "algorithms": len(run.request.algorithms),
            }
            if outcome.communities_count is not None:
                enrich_counts["communities"] = outcome.communities_count
            if outcome.components_count is not None:
                enrich_counts["components"] = outcome.components_count
            if outcome.embedding_dim is not None:
                enrich_counts["embedding_dim"] = outcome.embedding_dim
            weight_note = f", weighted by {weight_prop}" if weight_prop else ""
            backend_note = f", embeddings via {outcome.embedding_backend}" if outcome.embedding_backend else ""
            m.finish(
                "enrich",
                enrich_counts,
                note=f"{len(run.request.algorithms)} algorithms in {time.monotonic() - t1:.1f}s{weight_note}{backend_note}",
            )
            run.save()

            # 3. STAGE
            m.start("stage")
            run.save()
            staged = _stage_into_push_store(run, outcome)
            run.close()
            m.finish("stage", {"labels": len(staged), "rows": sum(staged.values())})
            run.save()

            # 4. REVIEW (dry run via Relate + read-only master key check)
            wb_review.preview(run, run.spec())
            run.reload()
            m = run.manifest
            m.status = StepStatus.DONE
            run.save()
        except Exception as e:  # noqa: BLE001
            log.exception("enrichment run %s failed", run.id)
            run.close()
            # Mark whichever step was running as failed
            for s in m.steps:
                if s.status is StepStatus.RUNNING:
                    m.fail(s.name, f"{type(e).__name__}: {e}"[:500])
                    break
            else:
                m.status = StepStatus.FAILED
            run.save()
        finally:
            run.close()


def start_run(request: EnrichRunRequest) -> EnrichRunStarted:
    run = EnrichmentRun.create(request)
    thread = threading.Thread(target=execute_run, args=(run,), name=f"enrich-{run.id}", daemon=True)
    thread.start()
    return EnrichRunStarted(run_id=run.id, status=StepStatus.RUNNING)


def status(run_id: str) -> EnrichManifest:
    return load_run(run_id).manifest


def results(run_id: str) -> EnrichResults:
    run = load_run(run_id)
    path = run.paths.artifacts / RESULTS_FILE
    if not path.exists():
        raise ApiError(409, f"enrichment run {run_id} has not finished computing results yet")
    return EnrichResults.model_validate_json(path.read_text(encoding="utf-8"))


def _check_queries(run: EnrichmentRun) -> list[EnrichCheckQuery]:
    prefix = run.manifest.prefix
    labels = sorted(run.manifest.label_keys.keys())
    first_label = labels[0] if labels else "Node"
    first_key = run.manifest.label_keys.get(first_label, "id")
    run_prop = f"{prefix}run_id"
    pr_prop = f"{prefix}pagerank"
    comm_prop = f"{prefix}community"
    has_pr = "pagerank" in run.manifest.algorithms
    has_comm = "louvain" in run.manifest.algorithms

    queries: list[EnrichCheckQuery] = [
        EnrichCheckQuery(
            name="Top enriched nodes",
            description=f"Inspect the enriched {first_label} nodes stamped by run {run.id}.",
            cypher=(
                f"MATCH (n:{ident(first_label)} {{{run_prop}: '{run.id}'}})\n"
                f"RETURN n.{ident(first_key)} AS key, "
                + (f"n.{pr_prop} AS pagerank, " if has_pr else "")
                + (f"n.{comm_prop} AS community, " if has_comm else "")
                + f"n.{prefix}at AS enriched_at\n"
                + (f"ORDER BY n.{pr_prop} DESC " if has_pr else "")
                + "LIMIT 25"
            ),
        ),
        EnrichCheckQuery(
            name="Run audit & counts",
            description="Verify the EnrichmentRun marker and total enriched nodes across labels.",
            cypher=(
                f"MATCH (r:EnrichmentRun {{run_id: '{run.id}'}})\n"
                f"OPTIONAL MATCH (n) WHERE n.{run_prop} = r.run_id\n"
                "RETURN r.run_id AS run_id, r.prefix AS prefix, r.algorithms AS algorithms, count(n) AS enriched_nodes"
            ),
        ),
    ]
    if has_comm:
        queries.append(
            EnrichCheckQuery(
                name="Community subgraph in Bloom / Browser",
                description="Explore the largest Louvain community written back by this run.",
                cypher=(
                    f"MATCH (n) WHERE n.{run_prop} = '{run.id}' AND n.{comm_prop} = 0\n"
                    f"OPTIONAL MATCH (n)-[rel]-(m) WHERE m.{run_prop} = '{run.id}'\n"
                    "RETURN n, rel, m LIMIT 120"
                ),
            )
        )
    return queries


def review(run_id: str) -> EnrichReview:
    run = load_run(run_id)
    with _claim(run_id):
        try:
            rev = wb_review.preview(run, run.spec())
        finally:
            run.close()
    return EnrichReview(
        run_id=rev.run_id,
        prefix=run.manifest.prefix,
        algorithms=list(run.manifest.algorithms),
        weight_property=run.manifest.weight_property,
        label_keys=dict(run.manifest.label_keys),
        plan=rev.plan,
        plan_text=rev.plan_text,
        staged=rev.staged,
        missing_on_master=rev.missing_on_master,
        conflicts=rev.conflicts,
        constraints_to_create=rev.constraints_to_create,
        push_requested_at=rev.push_requested_at,
        check_queries=_check_queries(run),
    )


def push(run_id: str, confirm: bool) -> PushResult:
    if confirm is not True:
        raise ApiError(
            400,
            f"push of {run_id} not confirmed: the push needs confirm=true after a person has seen the review. Nothing was sent.",
        )
    run = load_run(run_id)
    with _claim(run_id):
        try:
            require_fresh_review(run)
            return wb_push.apply(run, run.spec(), True)
        finally:
            run.close()
