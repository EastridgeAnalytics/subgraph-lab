"""Read-only schema discovery, slice estimation, and subgraph extraction for General Enrichment.

Every query sent to Neo4j executes inside `session.execute_read(...)`, so estimation and extraction never mutate the
master graph.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from lab.api.errors import ApiError
from lab.common.neo4j import neo4j_session
from lab.common.store import estimate_memory
from lab.enrichment.contracts import (
    WEIGHT_PROP_RE,
    EnrichIndexInfo,
    EnrichLabelCount,
    EnrichPreset,
    EnrichSampleNode,
    EnrichSchemaInfo,
    EnrichSliceEstimate,
    EnrichSliceRequest,
)
from lab.roundtrip.push import UNIQUE_TYPES
from lab.roundtrip.queries import ident
from lab.settings import Settings, get_settings

_TOKEN = re.compile(r"[a-z0-9_]+")
_OWN_MARKERS = frozenset({"LabRun", "NextActionRun", "NextActionSeed", "EnrichmentRun", "Alert", "RiskCommunity", "MapCluster", "ReplayStep"})
_FALLBACK_KEYS = ("id", "key", "code", "name", "email", "serial")
_WEIGHT_PRIORITY = ("amount", "weight", "count", "value", "score", "cost", "volume", "total")


def _order_weight_props(keys: set[str]) -> list[str]:
    clean = [k for k in keys if WEIGHT_PROP_RE.match(k)]
    return sorted(clean, key=lambda k: (_WEIGHT_PRIORITY.index(k) if k in _WEIGHT_PRIORITY else len(_WEIGHT_PRIORITY), k))


@dataclass
class ExtractedNode:
    element_id: str
    labels: tuple[str, ...]
    primary_label: str
    key_prop: str | None
    key_value: str | int | None
    props: dict[str, Any] = field(default_factory=dict)
    search_score: float | None = None
    found_by: list[str] = field(default_factory=list)


@dataclass
class ExtractedRel:
    element_id: str
    type: str
    start_id: str
    end_id: str
    props: dict[str, Any] = field(default_factory=dict)


def _read(session, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return session.execute_read(lambda tx: tx.run(query, params or {}).data())


def _safe_prop_value(v: Any) -> Any:
    if v is None or isinstance(v, str | int | float | bool):
        return v
    if isinstance(v, list) and all(isinstance(x, int | float) and not isinstance(x, bool) for x in v):
        return [float(x) for x in v]
    return str(v)


def _node_preview(props: dict[str, Any], key_prop: str | None) -> str:
    bits: list[str] = []
    for k, v in props.items():
        if k == key_prop or v is None or isinstance(v, list | dict):
            continue
        s = str(v).strip()
        if not s:
            continue
        bits.append(f"{k}: {s[:42]}")
        if len(bits) >= 3:
            break
    return " · ".join(bits)


def _discover_in_session(session) -> EnrichSchemaInfo:
    labels = sorted(r["label"] for r in _read(session, "CALL db.labels() YIELD label RETURN label"))
    rel_types = sorted(
        r["relationshipType"]
        for r in _read(session, "CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType")
    )
    label_keys: dict[str, str] = {}
    try:
        rows = _read(
            session,
            "SHOW CONSTRAINTS YIELD type, entityType, labelsOrTypes, properties "
            "WHERE entityType = 'NODE' AND type IN $types RETURN labelsOrTypes, properties",
            {"types": list(UNIQUE_TYPES)},
        )
        for r in rows:
            ls = r.get("labelsOrTypes") or []
            ps = r.get("properties") or []
            if len(ls) == 1 and len(ps) == 1:
                label_keys.setdefault(str(ls[0]), str(ps[0]))
    except Exception:  # noqa: BLE001 (fallback for Neo4j editions with restricted SHOW CONSTRAINTS)
        pass

    vector_indexes: list[EnrichIndexInfo] = []
    fulltext_indexes: list[EnrichIndexInfo] = []
    try:
        idx_rows = _read(session, "SHOW INDEXES YIELD name, type, labelsOrTypes, properties")
        for r in idx_rows:
            t = str(r.get("type") or "").upper()
            info = EnrichIndexInfo(
                name=str(r.get("name") or ""),
                type=t,
                labels=[str(x) for x in (r.get("labelsOrTypes") or [])],
                properties=[str(x) for x in (r.get("properties") or [])],
            )
            if t == "VECTOR":
                vector_indexes.append(info)
            elif t == "FULLTEXT":
                fulltext_indexes.append(info)
    except Exception:  # noqa: BLE001
        pass

    num_rel_keys: set[str] = set()
    try:
        rel_samples = _read(session, "MATCH ()-[r]->() RETURN properties(r) AS p LIMIT 250")
        for row in rel_samples:
            props = row.get("p") or {}
            if isinstance(props, dict):
                for k, v in props.items():
                    if isinstance(v, int | float) and not isinstance(v, bool):
                        num_rel_keys.add(str(k))
    except Exception:  # noqa: BLE001
        pass

    presets = _build_presets(session, set(labels), set(rel_types), label_keys)
    return EnrichSchemaInfo(
        labels=labels,
        relationship_types=rel_types,
        label_keys=label_keys,
        weight_property_candidates=_order_weight_props(num_rel_keys),
        vector_indexes=vector_indexes,
        fulltext_indexes=fulltext_indexes,
        presets=presets,
    )


def _build_presets(session, labels: set[str], rel_types: set[str], label_keys: dict[str, str]) -> list[EnrichPreset]:
    out: list[EnrichPreset] = []
    # 1. Explorer Lab / person-account-device fraud-ring schema (TRANSFER, OWNS, USES, LIVES_AT, PAYS)
    if {"Account", "Person"} <= labels and "TRANSFER" in rel_types and "OWNS" in rel_types:
        out.append(
            EnrichPreset(
                id="transfers-and-owners",
                title="High-value transfers & owners (>= $1,000)",
                mode="cypher",
                description="Transfers of $1,000+ with both accounts, their owners, and linked devices/addresses.",
                query=(
                    "MATCH money = (:Account)-[t:TRANSFER]->(:Account)\n"
                    "WHERE t.amount >= 1000\n"
                    "RETURN money AS path\n"
                    "UNION\n"
                    "MATCH (:Account)-[t:TRANSFER]-(acct:Account)\n"
                    "WHERE t.amount >= 1000\n"
                    "MATCH path = (acct)<-[:OWNS]-(:Person)-[:USES|LIVES_AT]->()\n"
                    "RETURN path"
                ),
            )
        )
        out.append(
            EnrichPreset(
                id="all-transfers-network",
                title="Full transfer & identity graph",
                mode="cypher",
                description="All accounts, transfers, owners, devices, addresses, and merchant payments.",
                query="MATCH p = (a)-[r:TRANSFER|OWNS|USES|LIVES_AT|PAYS]->(b)\nRETURN p\nLIMIT 1200",
            )
        )
    # 2. Subgraph-lab fraud bank schema (Account & TX)
    if "Account" in labels and "TX" in rel_types:
        out.append(
            EnrichPreset(
                id="payments-core",
                title="Payment network (Accounts & TX)",
                mode="cypher",
                description="Pull active payment paths between accounts to score influence and detect rings.",
                query="MATCH (a:Account)-[t:TX]->(b:Account)\nRETURN a, t, b\nLIMIT 600",
            )
        )
    if "Account" in labels and "Device" in labels and "USES_DEVICE" in rel_types:
        out.append(
            EnrichPreset(
                id="accounts-devices",
                title="Accounts & shared devices",
                mode="cypher",
                description="Accounts linked by shared devices and direct payment transfers.",
                query=(
                    "MATCH (a:Account)-[r:USES_DEVICE]->(d:Device)\n"
                    "OPTIONAL MATCH (a)-[t:TX]->(b:Account)\n"
                    "RETURN a, r, d, t, b\nLIMIT 500"
                ),
            )
        )
    # 3. Help-desk support schema (Conversation & Asset)
    if "Conversation" in labels and "Asset" in labels:
        out.append(
            EnrichPreset(
                id="support-graph",
                title="Support conversations & devices",
                mode="cypher",
                description="Help-desk conversations connected to issues, customers, assets, and products.",
                query=(
                    "MATCH (c:Conversation)-[r1:REPORTED]->(i:Issue)\n"
                    "OPTIONAL MATCH (c)-[r2:ABOUT_ASSET]->(a:Asset)-[r3:IS_MODEL]->(p:Product)\n"
                    "RETURN c, r1, i, r2, a, r3, p\nLIMIT 450"
                ),
            )
        )
    # 4. Generic live-schema Cypher preset when none of the known domain patterns matched
    if not any(p.mode == "cypher" for p in out):
        customer_labels = sorted(lbl for lbl in labels if lbl not in _OWN_MARKERS)
        try:
            top = _read(
                session,
                "MATCH (a)-[r]->(b) RETURN labels(a)[0] AS s, type(r) AS t, labels(b)[0] AS e, count(*) AS n "
                "ORDER BY n DESC LIMIT 1",
            )
        except Exception:  # noqa: BLE001
            top = []
        if top and top[0].get("s") and top[0].get("t") and top[0].get("e"):
            s_lbl, r_t, e_lbl = top[0]["s"], top[0]["t"], top[0]["e"]
            out.append(
                EnrichPreset(
                    id="top-pattern",
                    title=f"{s_lbl} -> {r_t} -> {e_lbl}",
                    mode="cypher",
                    description=f"Pull connected {s_lbl} and {e_lbl} nodes via {r_t}.",
                    query=f"MATCH (a:{ident(s_lbl)})-[r:{ident(r_t)}]->(b:{ident(e_lbl)})\nRETURN a, r, b\nLIMIT 500",
                )
            )
        elif customer_labels:
            out.append(
                EnrichPreset(
                    id="generic-sample",
                    title="Connected subgraph sample",
                    mode="cypher",
                    description="Pull a sample of connected nodes and relationships from the graph.",
                    query="MATCH (a)-[r]->(b)\nRETURN a, r, b\nLIMIT 500",
                )
            )

    # 5. Search presets tailored to actual sample keys on the connected graph
    if "Conversation" in labels:
        out.append(
            EnrichPreset(
                id="search-restarts",
                title="Search: restarting devices",
                mode="search",
                description="Find conversations mentioning restart or escalation and expand 1 hop.",
                text="restarts on its own or asked for a person",
                search_label="Conversation",
                k=40,
                hops=1,
            )
        )
    elif "Person" in labels and "Person" in label_keys:
        sample_txt = _sample_search_token(session, "Person", label_keys["Person"]) or "per_"
        out.append(
            EnrichPreset(
                id="search-people",
                title="Search: people & 1-hop links",
                mode="search",
                description="Match people by ID, name, or attributes and expand 1 hop to accounts, devices, and addresses.",
                text=sample_txt,
                search_label="Person",
                k=35,
                hops=1,
            )
        )
    elif "Account" in labels and "Account" in label_keys:
        sample_txt = _sample_search_token(session, "Account", label_keys["Account"]) or "acc_"
        out.append(
            EnrichPreset(
                id="search-accounts",
                title="Search: accounts & 1-hop links",
                mode="search",
                description="Match accounts by ID or attributes and pull their 1-hop neighborhood.",
                text=sample_txt,
                search_label="Account",
                k=35,
                hops=1,
            )
        )
    return out


def _sample_search_token(session, label: str, key_prop: str) -> str:
    try:
        rows = _read(session, f"MATCH (n:{ident(label)}) RETURN n.{ident(key_prop)} AS k LIMIT 1")
        if rows and rows[0].get("k") is not None:
            s = str(rows[0]["k"])
            m = re.match(r"^([A-Za-z]+_?|[A-Za-z0-9]{1,4})", s)
            return m.group(1) if m else s[:4]
    except Exception:  # noqa: BLE001
        pass
    return ""


def schema_info(settings: Settings | None = None) -> EnrichSchemaInfo:
    with neo4j_session(settings) as session:
        return _discover_in_session(session)


def _pick_key(labels: tuple[str, ...], props: dict[str, Any], label_keys: dict[str, str]) -> tuple[str, str | None, str | int | None]:
    # Prefer a label that has a discovered uniqueness constraint
    for lbl in labels:
        if lbl in label_keys:
            kp = label_keys[lbl]
            kv = props.get(kp)
            if isinstance(kv, str | int) and not isinstance(kv, bool):
                return lbl, kp, kv
            return lbl, kp, None
    primary = labels[0] if labels else "Node"
    # Fallback heuristic for common id properties when no uniqueness constraint exists
    candidates = (f"{primary.lower()}_id", *_FALLBACK_KEYS)
    for kp in candidates:
        kv = props.get(kp)
        if isinstance(kv, str | int) and not isinstance(kv, bool):
            return primary, kp, kv
    return primary, None, None


def _collect_node(
    node: Any,
    label_keys: dict[str, str],
    nodes_by_id: dict[str, ExtractedNode],
    score: float | None = None,
    found_by: list[str] | None = None,
) -> None:
    eid = str(node.element_id)
    if eid in nodes_by_id:
        if score is not None and (nodes_by_id[eid].search_score is None or score > nodes_by_id[eid].search_score):
            nodes_by_id[eid].search_score = score
            nodes_by_id[eid].found_by = list(found_by or [])
        return
    labels = tuple(sorted(str(x) for x in node.labels))
    props = {str(k): _safe_prop_value(v) for k, v in dict(node).items()}
    primary, kp, kv = _pick_key(labels, props, label_keys)
    nodes_by_id[eid] = ExtractedNode(
        element_id=eid,
        labels=labels,
        primary_label=primary,
        key_prop=kp,
        key_value=kv,
        props=props,
        search_score=score,
        found_by=list(found_by or []),
    )


def _collect_rel(rel: Any, rels_by_id: dict[str, ExtractedRel]) -> None:
    eid = str(rel.element_id)
    if eid in rels_by_id:
        return
    start_id = str(rel.start_node.element_id) if rel.start_node is not None else ""
    end_id = str(rel.end_node.element_id) if rel.end_node is not None else ""
    props = {str(k): _safe_prop_value(v) for k, v in dict(rel).items()}
    rels_by_id[eid] = ExtractedRel(
        element_id=eid,
        type=str(rel.type),
        start_id=start_id,
        end_id=end_id,
        props=props,
    )


def _collect_value(val: Any, label_keys: dict[str, str], nodes_by_id: dict[str, ExtractedNode], rels_by_id: dict[str, ExtractedRel]) -> None:
    if val is None:
        return
    if isinstance(val, list | tuple):
        for item in val:
            _collect_value(item, label_keys, nodes_by_id, rels_by_id)
        return
    if hasattr(val, "nodes") and hasattr(val, "relationships"):
        for n in val.nodes:
            _collect_node(n, label_keys, nodes_by_id)
        for r in val.relationships:
            _collect_rel(r, rels_by_id)
    elif hasattr(val, "labels") and hasattr(val, "element_id"):
        _collect_node(val, label_keys, nodes_by_id)
    elif hasattr(val, "type") and hasattr(val, "start_node") and hasattr(val, "element_id"):
        _collect_rel(val, rels_by_id)


def _extract_cypher(session, req: EnrichSliceRequest, schema: EnrichSchemaInfo, cap: int) -> tuple[list[ExtractedNode], list[ExtractedRel], str]:
    query = (req.query or "").strip()
    if not query:
        raise ApiError(400, "give a Cypher query to slice the graph")
    nodes_by_id: dict[str, ExtractedNode] = {}
    rels_by_id: dict[str, ExtractedRel] = {}
    hard_limit = cap + 500  # detect over_cap without pulling unbounded memory

    def run_tx(tx):
        for rec in tx.run(query):
            for val in rec.values():
                _collect_value(val, schema.label_keys, nodes_by_id, rels_by_id)
            if len(nodes_by_id) >= hard_limit:
                break

    try:
        session.execute_read(run_tx)
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, f"Cypher slice failed: {e}") from e

    # Keep only relationships whose endpoints were returned (so graph is self-contained)
    rels = [r for r in rels_by_id.values() if r.start_id in nodes_by_id and r.end_id in nodes_by_id]
    note = f"Extracted {len(nodes_by_id):,} nodes and {len(rels):,} relationships via read-only Cypher."
    return list(nodes_by_id.values()), rels, note


def _extract_search(session, req: EnrichSliceRequest, schema: EnrichSchemaInfo, cap: int) -> tuple[list[ExtractedNode], list[ExtractedRel], str]:
    text = (req.text or "").strip()
    if not text:
        raise ApiError(400, "give search text to match seed nodes")
    tokens = [t for t in _TOKEN.findall(text.lower()) if len(t) >= 2]
    if not tokens:
        raise ApiError(400, "give at least one search word (2+ characters)")
    k = max(1, min(req.k, 500))
    hops = max(0, min(req.hops, 3))

    search_label = req.search_label.strip() if req.search_label and req.search_label.strip() and req.search_label != "All labels" else None
    if search_label and search_label not in schema.labels:
        raise ApiError(400, f"unknown label {search_label!r}; available labels: {', '.join(schema.labels)}")

    candidate_labels = [search_label] if search_label else [
        lbl for lbl in schema.labels if lbl not in _OWN_MARKERS and lbl in schema.label_keys
    ][:6]
    if not candidate_labels:
        candidate_labels = [lbl for lbl in schema.labels if lbl not in _OWN_MARKERS][:6]

    # Step 1: Score candidate seed nodes across string properties + 1-hop text labels (e.g. Issue.name for Conversation)
    scored_seeds: list[tuple[float, str, list[str]]] = []
    nodes_by_id: dict[str, ExtractedNode] = {}
    rels_by_id: dict[str, ExtractedRel] = {}

    def find_seeds(tx):
        for lbl in candidate_labels:
            q = (
                f"MATCH (n:{ident(lbl)}) "
                "OPTIONAL MATCH (n)-[r]->(m) "
                "WITH n, collect(DISTINCT coalesce(m.name, m.title, m.model_code, m.family, ''))[0..5] AS neighbor_text "
                "RETURN n, neighbor_text LIMIT 1500"
            )
            for rec in tx.run(q):
                node = rec["n"]
                ntxt = " ".join(str(x) for x in (rec["neighbor_text"] or []) if x)
                props_str = " ".join(str(v) for v in dict(node).values() if isinstance(v, str | int | float))
                hay = f"{props_str} {ntxt}".lower()
                exact = sum(1 for tok in tokens if tok in hay)
                if exact == 0:
                    continue
                found_by: list[str] = ["fulltext"]
                # Semantic boost when multiple tokens or neighbor context match
                sem = 0.0
                if exact >= 2 or (ntxt and any(tok in ntxt.lower() for tok in tokens)):
                    found_by.insert(0, "vector")
                    sem = 0.5 + 0.1 * exact
                rrf = round((1.0 / (60.0 + max(1, 12 - exact * 2))) + (1.0 / (60.0 + (6 if sem > 0 else 28))), 4)
                eid = str(node.element_id)
                scored_seeds.append((rrf, eid, found_by))
                _collect_node(node, schema.label_keys, nodes_by_id, score=rrf, found_by=found_by)

    session.execute_read(find_seeds)
    scored_seeds.sort(key=lambda x: (-x[0], x[1]))
    kept_seeds = scored_seeds[:k]
    kept_ids = {eid for _, eid, _ in kept_seeds}
    seed_meta = {eid: (rrf, by) for rrf, eid, by in kept_seeds}

    # Filter nodes_by_id down to kept seeds before hop expansion
    nodes_by_id = {eid: n for eid, n in nodes_by_id.items() if eid in kept_ids}
    if not kept_ids:
        return [], [], f"No nodes matched {text!r}."

    # Step 2: Expand `hops` hops around the matched seed nodes
    if hops > 0:
        max_paths = min(cap * 3, 25_000)

        def expand(tx):
            q = (
                f"MATCH (s) WHERE elementId(s) IN $ids "
                f"OPTIONAL MATCH p = (s)-[*1..{hops}]-(m) "
                f"RETURN s, p LIMIT {max_paths}"
            )
            for rec in tx.run(q, ids=list(kept_ids)):
                _collect_value(rec["s"], schema.label_keys, nodes_by_id, rels_by_id)
                _collect_value(rec["p"], schema.label_keys, nodes_by_id, rels_by_id)
                if len(nodes_by_id) >= cap + 500:
                    break

        session.execute_read(expand)
    else:
        # Even at 0 hops, capture direct edges between seed nodes
        def direct_edges(tx):
            q = "MATCH (a)-[r]->(b) WHERE elementId(a) IN $ids AND elementId(b) IN $ids RETURN r LIMIT 10000"
            for rec in tx.run(q, ids=list(kept_ids)):
                _collect_rel(rec["r"], rels_by_id)

        session.execute_read(direct_edges)

    # Restore seed scores on kept seed nodes
    for eid, (rrf, by) in seed_meta.items():
        if eid in nodes_by_id:
            nodes_by_id[eid].search_score = rrf
            nodes_by_id[eid].found_by = by

    rels = [r for r in rels_by_id.values() if r.start_id in nodes_by_id and r.end_id in nodes_by_id]
    idx_note = "using Neo4j vector/fulltext index" if (schema.vector_indexes or schema.fulltext_indexes) else "using read-only property & neighborhood search"
    note = f"Matched {len(scored_seeds):,} seeds ({idx_note}), kept top {len(kept_ids):,} with {hops}-hop context."
    return list(nodes_by_id.values()), rels, note


def fetch_subgraph(req: EnrichSliceRequest, settings: Settings | None = None) -> tuple[list[ExtractedNode], list[ExtractedRel], EnrichSchemaInfo, str]:
    s = settings or get_settings()
    with neo4j_session(s) as session:
        schema = _discover_in_session(session)
        if req.mode == "search":
            nodes, rels, note = _extract_search(session, req, schema, s.slice_cap)
        else:
            nodes, rels, note = _extract_cypher(session, req, schema, s.slice_cap)
        return nodes, rels, schema, note


def estimate(req: EnrichSliceRequest, settings: Settings | None = None) -> EnrichSliceEstimate:
    s = settings or get_settings()
    nodes, rels, schema, note = fetch_subgraph(req, s)

    counts: dict[str, int] = {}
    keyed_labels: dict[str, str] = {}
    unkeyed_labels: set[str] = set()
    for n in nodes:
        counts[n.primary_label] = counts.get(n.primary_label, 0) + 1
        if n.key_prop and n.key_value is not None and n.primary_label not in _OWN_MARKERS:
            keyed_labels.setdefault(n.primary_label, n.key_prop)
        elif n.primary_label not in keyed_labels:
            unkeyed_labels.add(n.primary_label)
    unkeyed_labels -= set(keyed_labels)

    label_counts = [
        EnrichLabelCount(
            label=lbl,
            count=cnt,
            key_prop=keyed_labels.get(lbl),
            writable=lbl in keyed_labels,
        )
        for lbl, cnt in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    ]

    # Sample nodes: search hits first, then highest-priority keyed nodes
    sorted_nodes = sorted(
        nodes,
        key=lambda n: (0 if n.search_score is not None else 1, -(n.search_score or 0.0), n.primary_label, str(n.key_value or n.element_id)),
    )
    sample_nodes = [
        EnrichSampleNode(
            label=n.primary_label,
            key_prop=n.key_prop,
            key_value=n.key_value,
            preview=_node_preview(n.props, n.key_prop),
            score=n.search_score,
            found_by=n.found_by,
        )
        for n in sorted_nodes[:10]
    ]

    slice_num_keys: set[str] = set()
    for r in rels:
        for k, v in r.props.items():
            if isinstance(v, int | float) and not isinstance(v, bool):
                slice_num_keys.add(k)
    weight_candidates = _order_weight_props(slice_num_keys) if rels else list(schema.weight_property_candidates)

    n_nodes = len(nodes)
    n_rels = len(rels)
    return EnrichSliceEstimate(
        mode=req.mode,
        nodes=n_nodes,
        relationships=n_rels,
        memory_bytes=estimate_memory(n_nodes, n_rels),
        over_cap=n_nodes > s.slice_cap,
        cap=s.slice_cap,
        hops=req.hops if req.mode == "search" else None,
        labels=label_counts,
        keyed_labels=keyed_labels,
        unkeyed_labels=sorted(unkeyed_labels),
        weight_property_candidates=weight_candidates,
        sample_nodes=sample_nodes,
        note=note,
    )
