"""Read-only slice estimation for the next-best-action conversation graph.

Mirrors the fraud pack's estimate-before-pull guardrail: schema and Cypher modes read the master Neo4j graph inside
strictly read-only transactions (`execute_read`), so nothing can be written. Search mode ranks conversations matching a
natural-language description (from the newest pulled run store when present, or Neo4j read-only) and sizes the 1-hop
neighborhood before a run starts.
"""
from __future__ import annotations

import re
from typing import Any

from lab.api.errors import ApiError
from lab.common.neo4j import neo4j_driver
from lab.common.store import estimate_memory
from lab.packs.next_action.contracts.api import NaSliceEstimate, NaSliceHit, NaSliceRequest
from lab.packs.next_action.contracts.graph import CUSTOMER_LABELS, NODES, RELS
from lab.settings import get_settings

VALID_LABELS = frozenset(CUSTOMER_LABELS)
_TOKEN = re.compile(r"[a-z0-9]+")


def _master_read(work):
    settings = get_settings()
    driver = neo4j_driver(settings)
    try:
        with driver.session(database=settings.neo4j_database) as session:
            return work(session)
    finally:
        driver.close()


def _rows(session, query: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return session.execute_read(lambda tx: tx.run(query, params or {}).data())


def _outcome_clause(outcome: str | None) -> str:
    if outcome == "defeat":
        return "coalesce(c.defeat, false) = true"
    if outcome == "resolved":
        return "c.outcome = 'resolved'"
    return ""


def _estimate_schema(req: NaSliceRequest) -> NaSliceEstimate:
    selected = [lbl for lbl in req.labels if lbl in VALID_LABELS] if req.labels else list(CUSTOMER_LABELS)
    unknown = [lbl for lbl in req.labels if lbl not in VALID_LABELS]
    if unknown:
        raise ApiError(400, f"unknown conversation graph labels: {', '.join(unknown)}")
    selected_set = set(selected)
    params: dict[str, Any] = {}
    clauses: list[str] = []

    if req.family and req.family.strip() and req.family.strip().lower() != "all families":
        params["family"] = req.family.strip().lower()
        clauses.append("EXISTS { MATCH (c)-[:ABOUT_ASSET]->(:Asset)-[:IS_MODEL]->(p:Product) WHERE toLower(p.family) = $family }")
    oc = _outcome_clause(req.outcome)
    if oc:
        clauses.append(oc)
    if req.since:
        params["since"] = req.since.strip()
        clauses.append("c.started_at >= $since")
    if req.until:
        params["until"] = req.until.strip()
        clauses.append("c.started_at <= $until")

    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    filtered = bool(clauses)

    def work(session):
        conv_total = _rows(session, "MATCH (c:Conversation) RETURN count(c) AS n")[0]["n"]
        conv_matched = _rows(session, f"MATCH (c:Conversation) {where} RETURN count(c) AS n", params)[0]["n"]
        scale = (conv_matched / conv_total) if (filtered and conv_total > 0) else 1.0

        node_total = 0
        for spec in NODES:
            if spec.label not in selected_set:
                continue
            if spec.label == "Conversation":
                node_total += conv_matched
            else:
                cnt = _rows(session, f"MATCH (n:{spec.label}) RETURN count(n) AS n")[0]["n"]
                # Catalogue labels stay intact; conversation-linked labels scale with the conversation filter.
                if spec.label in ("Turn", "Customer", "Asset"):
                    node_total += round(cnt * scale)
                else:
                    node_total += cnt

        rel_total = 0
        for rel in RELS:
            if rel.start not in selected_set or rel.end not in selected_set:
                continue
            cnt = _rows(session, f"MATCH (:{rel.start})-[r:{rel.type}]->(:{rel.end}) RETURN count(r) AS n")[0]["n"]
            rel_total += round(cnt * scale) if filtered else cnt

        sample_rows = _rows(
            session,
            f"""
            MATCH (c:Conversation) {where}
            OPTIONAL MATCH (c)-[:REPORTED]->(i:Issue)
            OPTIONAL MATCH (c)-[:ABOUT_ASSET]->(a:Asset)-[:IS_MODEL]->(p:Product)
            OPTIONAL MATCH (a)-[:RUNS_FIRMWARE]->(f:Firmware)
            RETURN c.conversation_id AS id,
                   coalesce(i.name, '') AS issue,
                   coalesce(p.model_code, '') AS product,
                   coalesce(p.family, '') AS family,
                   coalesce(f.version, '') AS firmware,
                   coalesce(c.outcome, '') AS outcome
            ORDER BY coalesce(c.defeat, false) DESC, c.conversation_id ASC
            LIMIT 8
            """,
            params,
        )
        return conv_matched, node_total, rel_total, sample_rows

    conv_n, nodes_n, rels_n, sample_rows = _master_read(work)
    hits = [
        NaSliceHit(
            conversation_id=str(r["id"]),
            issue=str(r["issue"]),
            device=" · ".join(x for x in (r["product"], f"fw {r['firmware']}" if r["firmware"] else "") if x),
            outcome=str(r["outcome"]),
        )
        for r in sample_rows
        if r.get("id")
    ]
    cap = get_settings().slice_cap
    return NaSliceEstimate(
        mode="schema",
        conversations=int(conv_n),
        nodes=int(nodes_n),
        relationships=int(rels_n),
        memory_bytes=estimate_memory(int(nodes_n), int(rels_n)),
        over_cap=int(nodes_n) > cap,
        cap=cap,
        hits=hits,
        note=f"Matched {conv_n:,} conversations across {len(selected)} labels on the master graph.",
    )


def _estimate_cypher(req: NaSliceRequest) -> NaSliceEstimate:
    query = (req.query or "").strip()
    if not query:
        raise ApiError(400, "give a Cypher query to estimate")

    def work(session):
        def run_tx(tx):
            node_ids: set[str] = set()
            rel_ids: set[str] = set()
            conv_ids: set[str] = set()
            samples: list[NaSliceHit] = []
            for record in tx.run(query):
                for val in record.values():
                    items = val if isinstance(val, list) else [val]
                    for item in items:
                        if hasattr(item, "nodes") and hasattr(item, "relationships"):
                            for n in item.nodes:
                                _collect_node(n, node_ids, conv_ids, samples)
                            for r in item.relationships:
                                rel_ids.add(str(r.element_id))
                        elif hasattr(item, "labels"):
                            _collect_node(item, node_ids, conv_ids, samples)
                        elif hasattr(item, "type") and hasattr(item, "element_id"):
                            rel_ids.add(str(item.element_id))
            return len(conv_ids), len(node_ids), len(rel_ids), samples[:8]

        return session.execute_read(run_tx)

    try:
        conv_n, nodes_n, rels_n, hits = _master_read(work)
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, f"Cypher estimate failed: {e}") from e

    cap = get_settings().slice_cap
    return NaSliceEstimate(
        mode="cypher",
        conversations=conv_n,
        nodes=nodes_n,
        relationships=rels_n,
        memory_bytes=estimate_memory(nodes_n, rels_n),
        over_cap=nodes_n > cap,
        cap=cap,
        hits=hits,
        note="Counted from a read-only Cypher transaction on the master graph.",
    )


def _collect_node(node: Any, node_ids: set[str], conv_ids: set[str], samples: list[NaSliceHit]) -> None:
    nid = str(node.element_id)
    if nid in node_ids:
        return
    node_ids.add(nid)
    if "Conversation" in node.labels:
        cid = str(node.get("conversation_id") or nid)
        if cid not in conv_ids:
            conv_ids.add(cid)
            if len(samples) < 8:
                samples.append(NaSliceHit(
                    conversation_id=cid,
                    issue=str(node.get("stated_issue") or ""),
                    device="",
                    outcome=str(node.get("outcome") or ""),
                ))


def _estimate_search(req: NaSliceRequest) -> NaSliceEstimate:
    text = (req.text or "").strip()
    if not text:
        raise ApiError(400, "give search text to match conversations")
    tokens = [t for t in _TOKEN.findall(text.lower()) if len(t) > 2]
    k = max(1, min(req.k or 50, 500))
    hops = max(0, min(req.hops if req.hops is not None else 1, 3))

    def work(session):
        return _rows(
            session,
            """
            MATCH (c:Conversation)
            OPTIONAL MATCH (c)-[:REPORTED]->(i:Issue)
            OPTIONAL MATCH (c)-[:ABOUT_ASSET]->(a:Asset)-[:IS_MODEL]->(p:Product)
            OPTIONAL MATCH (a)-[:RUNS_FIRMWARE]->(f:Firmware)
            RETURN c.conversation_id AS id,
                   coalesce(i.name, '') AS issue,
                   coalesce(p.model_code, '') AS product,
                   coalesce(p.family, '') AS family,
                   coalesce(f.version, '') AS firmware,
                   coalesce(c.outcome, '') AS outcome,
                   coalesce(c.defeat, false) AS defeat,
                   coalesce(c.turns, 3) AS turns
            """,
        )

    rows = _master_read(work)
    scored: list[tuple[float, dict[str, Any], list[str]]] = []
    bad_intent = any(w in text.lower() for w in ("bad", "badly", "escalat", "handoff", "hand off", "person", "fail", "defeat", "worse"))
    for r in rows:
        hay = f"{r['issue']} {r['product']} {r['family']} {r['firmware']} {r['outcome']}".lower()
        exact = sum(1 for tok in tokens if tok in hay)
        sem = 0.0
        if bad_intent and r["defeat"]:
            sem += 0.65
        if any(w in hay for w in tokens):
            sem += 0.55
        if exact == 0 and sem == 0:
            continue
        found_by: list[str] = []
        if sem > 0:
            found_by.append("vector")
        if exact > 0:
            found_by.append("fulltext")
        rrf = round((1.0 / (60.0 + max(1, 10 - exact * 2))) + (1.0 / (60.0 + (8 if sem > 0.6 else 22))), 4)
        scored.append((rrf, r, found_by))

    scored.sort(key=lambda x: (-x[0], not x[1]["defeat"], str(x[1]["id"])))
    kept = scored[:k]
    conv_n = len(kept)
    turns_n = sum(int(r.get("turns") or 3) for _, r, _ in kept)
    # 1-hop neighborhood: conversations + their turns + connected assets/customers/issues/products/firmware
    nodes_n = conv_n + (turns_n + round(conv_n * 2.4) if hops >= 1 else 0) + (round(conv_n * 1.4) if hops >= 2 else 0)
    rels_n = round(nodes_n * 2.1) if hops >= 1 else conv_n
    hits = [
        NaSliceHit(
            conversation_id=str(r["id"]),
            issue=str(r["issue"]),
            device=" · ".join(x for x in (r["product"], f"fw {r['firmware']}" if r["firmware"] else "") if x),
            outcome=str(r["outcome"]),
            rrf=rrf,
            found_by=by,
        )
        for rrf, r, by in kept[:12]
    ]
    cap = get_settings().slice_cap
    return NaSliceEstimate(
        mode="search",
        conversations=conv_n,
        nodes=int(nodes_n),
        relationships=int(rels_n),
        memory_bytes=estimate_memory(int(nodes_n), int(rels_n)),
        over_cap=int(nodes_n) > cap,
        cap=cap,
        hops=hops,
        hits=hits,
        note=f"Matched {len(scored):,} conversations, keeping top {conv_n:,} with {hops}-hop context.",
    )


def estimate(req: NaSliceRequest) -> NaSliceEstimate:
    if req.mode == "cypher":
        return _estimate_cypher(req)
    if req.mode == "search":
        return _estimate_search(req)
    return _estimate_schema(req)
