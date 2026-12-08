"""The pack's Relate route, end to end on a ten-node toy graph (page 09, "Relate at each step"; wave-0 review).

`relate pull --query` with the pack's labels into an empty store, read back through Arrow, a push store with `map_*`
properties, a `MapCluster`, `HAS_MEMBER` and `RECOMMENDED` keyed by a relationship constraint, the dry run, the push, a
second push that creates nothing, `NextActionRun` last, then the retract statements, which leave the graph as loaded. Live: it wipes the Neo4j it points at, so it refuses anything but a local one.

    NEO4J_PASSWORD=... uv run pytest -m live tests/next_action
"""
from __future__ import annotations

import pytest

from lab.common.relate_cli import credentials_file, plaintext_flag, relate_cli
from lab.common.store import open_store
from lab.roundtrip.pull import parse_summary

pytestmark = pytest.mark.live

RUN = "run-20261206T120000Z-na0001"
LOAD = """
CREATE (cu:Customer {customer_id:'CU-0001', segment:'home'})
CREATE (p:Product {product_id:'P-RT-200', family:'router'})
CREATE (as:Asset {asset_id:'AS-00001', serial:'RT200-000001'})
CREATE (v1:Conversation {conversation_id:'CV-00001', outcome:'resolved', quality:82.0, split:'train'})
CREATE (v2:Conversation {conversation_id:'CV-00002', outcome:'asked_for_person', quality:12.0, split:'holdout'})
CREATE (t1:Turn {turn_id:'CV-00001-01', index:1, reaction:'neutral'})
CREATE (t2:Turn {turn_id:'CV-00001-02', index:2, reaction:'helped'})
CREATE (t3:Turn {turn_id:'CV-00002-01', index:1, reaction:'unhelpful'})
CREATE (a1:Action {action_id:'ask_clarifying', kind:'ask'})
CREATE (a2:Action {action_id:'look_up_device', kind:'lookup'})
CREATE (cu)-[:OWNS]->(as), (as)-[:IS_MODEL]->(p), (cu)-[:STARTED]->(v1), (cu)-[:STARTED]->(v2)
CREATE (v1)-[:HAS_TURN]->(t1), (v1)-[:HAS_TURN]->(t2), (v2)-[:HAS_TURN]->(t3), (t1)-[:NEXT]->(t2)
CREATE (t1)-[:TOOK]->(a1), (t2)-[:TOOK]->(a2), (t3)-[:TOOK]->(a1)
"""
KEYS = [("Customer", "customer_id"), ("Product", "product_id"), ("Asset", "asset_id"),
        ("Conversation", "conversation_id"), ("Turn", "turn_id"), ("Action", "action_id")]
PULL = ";\n".join([
    "MATCH (a:Customer)-[r:OWNS]->(b:Asset) RETURN a, r, b", "MATCH (a:Asset)-[r:IS_MODEL]->(b:Product) RETURN a, r, b",
    "MATCH (a:Customer)-[r:STARTED]->(b:Conversation) RETURN a, r, b",
    "MATCH (a:Conversation)-[r:HAS_TURN]->(b:Turn) RETURN a, r, b", "MATCH (a:Turn)-[r:NEXT]->(b:Turn) RETURN a, r, b",
    "MATCH (a:Turn)-[r:TOOK]->(b:Action) RETURN a, r, b",
])
LABELS = "Conversation,MapCluster,Turn,Action"


@pytest.fixture
def neo4j(next_action_neo4j):
    from lab.common.neo4j import neo4j_session

    s = next_action_neo4j

    def wipe(session):
        session.run("MATCH (n) DETACH DELETE n").consume()
        for r in session.run("SHOW CONSTRAINTS YIELD name RETURN name").data():
            session.run(f"DROP CONSTRAINT {r['name']}").consume()

    with neo4j_session(s) as session:
        wipe(session)
        for label, key in KEYS:
            session.run(f"CREATE CONSTRAINT FOR (n:{label}) REQUIRE n.{key} IS UNIQUE").consume()
        session.run(LOAD).consume()
        yield s, session
        wipe(session)


def snapshot(session) -> list:
    found = session.run("MATCH (n) RETURN labels(n)[0] AS l, properties(n) AS p").data()
    return sorted((r["l"], sorted(r["p"].items())) for r in found)


def test_pull_stage_dry_run_push_and_retract_through_relate(neo4j, tmp_path):
    settings, session = neo4j
    before = snapshot(session)
    store, push = tmp_path / "store", tmp_path / "push"
    with credentials_file(settings) as creds:
        out = relate_cli(["pull", "--from", str(creds), "--query", PULL, "--database", str(store),
                          *plaintext_flag(settings)], settings=settings)
    counts = parse_summary(out.stdout)
    assert (counts.nodes, counts.relationships, counts.constraints) == (10, 11, 6)

    conn = open_store(store, read_only=True)
    assert conn.execute("MATCH (t:Turn)-[:TOOK]->(a:Action) RETURN count(*) AS n").data() == [{"n": 3}]
    conn.close()

    p = open_store(push)
    for label, key in [*KEYS[3:], ("MapCluster", "cluster_key"), ("NextActionRun", "run_id")]:
        p.execute(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE")
    p.execute("CREATE CONSTRAINT IF NOT EXISTS FOR ()-[r:RECOMMENDED]-() REQUIRE r.next_action_rec_key IS UNIQUE")
    p.execute("UNWIND ['CV-00001', 'CV-00002'] AS id MERGE (c:Conversation {conversation_id: id}) "
              "SET c.map_run_id = $run, c.map_x = 1.5, c.map_y = -0.5, c.map_cluster = 0", {"run": RUN})
    p.execute("MERGE (k:MapCluster {cluster_key: 'k0'}) SET k.run_id = $run, k.size = 2, k.level = 0", {"run": RUN})
    p.execute("MATCH (c:Conversation), (k:MapCluster) MERGE (k)-[:HAS_MEMBER]->(c)")
    p.execute("MERGE (t:Turn {turn_id: 'CV-00002-01'}) MERGE (a:Action {action_id: 'look_up_device'}) "
              "MERGE (t)-[r:RECOMMENDED {next_action_rec_key: 'r1'}]->(a) SET r.next_action_run_id = $run, r.next_action_score = 0.9",
              {"run": RUN})
    p.execute("MERGE (n:NextActionRun {run_id: $run})", {"run": RUN})
    p.close()

    with credentials_file(settings) as creds:
        base = ["push", "--to", str(creds), "--database", str(push), *plaintext_flag(settings)]
        dry = relate_cli([*base, "--labels", LABELS, "--dry-run", "--json"], settings=settings).json
        plan = {e["entity"]: e for e in dry["entities"]}
        assert plan["(Turn)-[:RECOMMENDED]->(Action)"]["mergeKey"] == ["next_action_rec_key"]
        assert plan["Conversation"]["policy"] == "add" and "NextActionRun" not in plan
        first = relate_cli([*base, "--labels", LABELS, "--json"], settings=settings).json
        assert {e["entity"]: e["created"] for e in first["entities"]}["MapCluster"] == 1
        second = relate_cli([*base, "--labels", LABELS, "--json"], settings=settings).json
        assert sum(e["created"] for e in second["entities"]) == 0
        relate_cli([*base, "--labels", "NextActionRun", "--json"], settings=settings)

    conv = session.run("MATCH (c:Conversation {conversation_id:'CV-00001'}) RETURN properties(c) AS p").single()["p"]
    assert conv["outcome"] == "resolved" and conv["map_x"] == 1.5  # SET +=: the customer's properties stay
    assert session.run("MATCH (:Turn)-[r:RECOMMENDED]->(:Action) RETURN r.next_action_score AS s").single()["s"] == 0.9
    assert session.run("MATCH (n) RETURN count(n) AS n").single()["n"] == 12

    session.run("MATCH ()-[r:RECOMMENDED]->() WHERE r.next_action_run_id = $run DELETE r", run=RUN).consume()
    session.run("MATCH (k:MapCluster) WHERE k.run_id = $run DETACH DELETE k", run=RUN).consume()
    session.run("MATCH (c:Conversation) WHERE c.map_run_id = $run REMOVE c.map_run_id, c.map_x, c.map_y, c.map_cluster",
                run=RUN).consume()
    session.run("MATCH (n:NextActionRun {run_id: $run}) DETACH DELETE n", run=RUN).consume()
    assert snapshot(session) == before
