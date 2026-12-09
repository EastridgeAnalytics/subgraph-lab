"""Drive the app at http://localhost:8000 with Playwright and save a screenshot at each beat of the walkthrough.

    uv run python demo/walk.py run            Connect, Models, Slice and estimate, Run until done; prints the run id
    uv run python demo/walk.py ring RUN KEY   Results, the community KEY, a reviewer decision, search, Review and push
    uv run python demo/walk.py neo4j RUN KEY PASSWORD   Neo4j Browser on the bundled Neo4j: the ring on the master graph
    uv run python demo/walk.py agent RUN KEY  The agent's run (demo/agent.md): the Run screen, its community's summary,
                                              and Review and push saying the agent asked for the push
    uv run python demo/walk.py lpformer       Another run, on a search slice under LAB_LPFORMER_MAX_ACCOUNTS, so the
                                              LPFormer model runs: the estimate, the Run screen, and the evidence of the
                                              top community where its factor fired. Prints the run id; never pushed

Take them in this order: lpformer, on a master graph with no lab results; then run, ring and neo4j. A search estimate
on Slice searches the newest run whose first pass is done, so the main run must be the newest when ring searches it.

Screenshots go to demo/shots/, which is not committed. `build_walkthrough.py` crops them into img/ and writes the
pages. Needs the lab running (`docker compose --profile local up`, or `uv run python -m lab serve` against it) and
Playwright with Chromium (`uv run --with playwright python -m playwright install chromium`). A lab on another port,
or another folder for the shots: set LAB_WALK_URL or LAB_WALK_SHOTS. The bundled Neo4j on other host ports: set
LAB_NEO4J_HTTP_PORT and LAB_NEO4J_BOLT_PORT, as in .env.
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

expect.set_options(timeout=60_000)  # a first estimate on a cold Neo4j takes more than the default five seconds

BASE = os.environ.get("LAB_WALK_URL", "http://localhost:8000").rstrip("/")
NEO4J_HTTP = os.environ.get("LAB_NEO4J_HTTP_PORT") or "17474"
NEO4J_BOLT = os.environ.get("LAB_NEO4J_BOLT_PORT") or "17687"
NEO4J_BROWSER = f"http://localhost:{NEO4J_HTTP}/browser/?dbms=neo4j://neo4j@localhost:{NEO4J_BOLT}&db=neo4j"
OUT = Path(os.environ.get("LAB_WALK_SHOTS") or Path(__file__).resolve().parent / "shots")
SINCE = "2026-10-20"
SEARCH_TEXT = "new accounts sharing one device and address"
REVIEWER = "Demo reviewer"
# The LPFormer run: the acceptance loop's own pull window and search (tests/acceptance/loop.py), a slice under the cap
LPF_SINCE = "2026-08-15"
LPF_SEARCH = "money in and out within a day across new accounts"
RUN_ID = re.compile(r"^run-\d{8}T\d{6}Z-[0-9a-f]{6}$")


def browser(p):
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1280, "height": 820}, device_scale_factor=1)
    page.set_default_timeout(60_000)
    return b, page


def shot(page, name: str, full: bool = False, clip=None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.png"
    if clip is not None:
        clip.screenshot(path=str(path))
    else:
        page.screenshot(path=str(path), full_page=full)
    print("shot", path.name, flush=True)


def stage_run() -> None:
    with sync_playwright() as p:
        b, page = browser(p)
        page.goto(f"{BASE}/connect")
        page.get_by_role("button", name="Test connection").click()
        expect(page.get_by_text("Test result")).to_be_visible()
        shot(page, "01-connect", full=True)
        page.get_by_role("button", name="Use this connection").click()
        time.sleep(1)

        page.get_by_role("link", name="Models").click()
        tgn = page.get_by_label("tgn", exact=True)
        tgn.wait_for()
        if tgn.is_checked():
            tgn.uncheck()
        time.sleep(0.5)
        shot(page, "02-models", full=True)
        page.get_by_role("button", name="Show code for factor new_accounts_shared_identifier").click()
        time.sleep(2)
        shot(page, "03-factor-code")
        page.keyboard.press("Escape")
        time.sleep(0.5)

        page.get_by_role("link", name="Slice").click()
        page.get_by_role("tab", name="By schema").click()
        page.get_by_label("Since").fill(SINCE)
        page.get_by_role("button", name="Estimate").click()
        expect(page.get_by_text("Memory", exact=True)).to_be_visible()
        time.sleep(0.5)
        shot(page, "04-slice-estimate", full=True)
        page.get_by_role("button", name="Run this slice").click()
        page.wait_for_url("**/run**")
        time.sleep(25)  # a moment into the run: the steps filling in
        shot(page, "05-run-in-progress", full=True)
        page.get_by_role("button", name="See the results").wait_for(timeout=30 * 60 * 1000)
        time.sleep(1)
        shot(page, "06-run-done", full=True)
        run_id = page.evaluate("() => [...document.querySelectorAll('code, span, p')].map(e => e.textContent)"
                               ".find(t => /^run-\\d{8}T\\d{6}Z-[0-9a-f]{6}$/.test((t||'').trim()))")
        print("RUN", (run_id or "").strip(), flush=True)
        b.close()


def results_lists(page, run_id: str) -> None:
    """Results, the accounts and then the communities, each once its list has loaded."""
    page.goto(f"{BASE}/results?run={run_id}")
    expect(page.get_by_role("tab", name="Accounts")).to_be_visible()
    expect(page.get_by_text(re.compile(r"accounts? scored, highest risk score first"))).to_be_visible()
    time.sleep(2)
    shot(page, "07-results-accounts")
    page.get_by_role("tab", name="Communities").click()
    expect(page.get_by_text(re.compile(r"communit(y|ies), highest risk score first"))).to_be_visible()
    time.sleep(2)
    shot(page, "08-results-communities")


def stage_ring(run_id: str, key: str) -> None:
    with sync_playwright() as p:
        b, page = browser(p)
        results_lists(page, run_id)

        page.goto(f"{BASE}/results?run={run_id}&community={key}")
        expect(page.get_by_text("Score and its parts")).to_be_visible()
        time.sleep(3)
        shot(page, "09-community-full", full=True)
        page.get_by_label("Your name").fill(REVIEWER)
        confirm = page.get_by_role("button", name=re.compile(r"as confirmed$", re.I)).first
        confirm.scroll_into_view_if_needed()
        confirm.click()
        time.sleep(2)
        shot(page, "09b-decision")
        for title, name in (("Summary", "10-community-summary"), ("Score and its parts", "11-community-parts"),
                            ("Members and links", "12-community-graph"), ("Evidence", "13-community-evidence"),
                            ("Communities like this one", "14-community-like-this")):
            card = page.locator("section, div").filter(has=page.get_by_role("heading", name=title, exact=True)).last
            try:
                card.scroll_into_view_if_needed()
                time.sleep(0.5)
                shot(page, name, clip=card)
            except Exception as e:  # noqa: BLE001 (a card missing is reported, not fatal)
                print("no card", title, e, flush=True)

        page.goto(f"{BASE}/slice?run={run_id}")
        page.get_by_role("tab", name="By search").click()
        page.get_by_label("Search text").fill(SEARCH_TEXT)
        page.get_by_role("button", name="Estimate").click()
        expect(page.get_by_text("Memory", exact=True)).to_be_visible()
        time.sleep(1)
        shot(page, "15-search-estimate", full=True)

        page.goto(f"{BASE}/review?run={run_id}")
        expect(page.get_by_text("What changes")).to_be_visible(timeout=10 * 60 * 1000)
        time.sleep(1)
        shot(page, "16-review", full=True)
        page.get_by_role("button", name="Push to the master graph").click()
        time.sleep(1)
        shot(page, "17-confirm")
        page.get_by_role("button", name="Confirm and push").click()
        expect(page.get_by_text("Pushed to the master graph")).to_be_visible(timeout=10 * 60 * 1000)
        time.sleep(1)
        shot(page, "18-pushed", full=True)
        b.close()


def stage_agent(run_id: str, key: str) -> None:
    """The agent's run as the app shows it: every step done, and the community it found."""
    with sync_playwright() as p:
        b, page = browser(p)
        page.goto(f"{BASE}/run?run={run_id}")
        expect(page.get_by_text(run_id).first).to_be_visible()
        time.sleep(3)
        shot(page, "30-agent-run", full=True)
        page.goto(f"{BASE}/results?run={run_id}&community={key}")
        expect(page.get_by_text("Score and its parts")).to_be_visible()
        time.sleep(3)
        card = page.locator("section, div").filter(has=page.get_by_role("heading", name="Summary", exact=True)).last
        card.scroll_into_view_if_needed()
        time.sleep(0.5)
        shot(page, "31-agent-summary", clip=card)
        # Decision 54: the agent asked for the push; the person reads the review and confirms. Opening the screen
        # records a review and sends nothing.
        page.goto(f"{BASE}/review?run={run_id}")
        expect(page.get_by_text("An agent asked for this push")).to_be_visible()
        time.sleep(1)
        shot(page, "32-agent-asked")  # the top of the screen: the sentence, the target graph and the notice
        b.close()


def stage_lpformer() -> None:
    """LPFormer is ticked by default and skips itself over LAB_LPFORMER_MAX_ACCOUNTS accounts, so the main run's 7,254
    leave it out. A search slice is small enough: this run pulls the payments since LPF_SINCE, searches, and runs the
    models on the slice. Then the evidence of the highest-scoring community where the lpformer factor fired, the place
    the app shows its predicted counterparties. Nothing is pushed."""
    with sync_playwright() as p:
        b, page = browser(p)
        page.goto(f"{BASE}/connect")  # a fresh browser holds the default recipe: set everything this run needs
        page.get_by_role("button", name="Test connection").click()
        expect(page.get_by_text("Test result")).to_be_visible()
        page.get_by_role("button", name="Use this connection").click()
        time.sleep(1)

        page.get_by_role("link", name="Models").click()
        tgn = page.get_by_label("tgn", exact=True)
        tgn.wait_for()
        if tgn.is_checked():
            tgn.uncheck()
        if not page.get_by_label("lpformer", exact=True).is_checked():
            sys.exit("lpformer is not ticked on Models: it is ticked by default")
        time.sleep(0.5)

        page.get_by_role("link", name="Slice").click()
        page.get_by_role("tab", name="By schema").click()
        page.get_by_label("Since").fill(LPF_SINCE)
        page.get_by_role("tab", name="By search").click()
        page.get_by_label("Search text").fill(LPF_SEARCH)
        page.get_by_role("button", name="Estimate").click()
        expect(page.get_by_text("Memory", exact=True)).to_be_visible(timeout=10 * 60 * 1000)
        time.sleep(1)
        shot(page, "40-lpformer-estimate", full=True)
        page.get_by_role("button", name="Run this slice").click()
        page.wait_for_url("**/run**")
        page.get_by_role("button", name="See the results").wait_for(timeout=30 * 60 * 1000)
        time.sleep(1)
        shot(page, "41-lpformer-run", full=True)
        run_id = (page.evaluate("() => [...document.querySelectorAll('code, span, p')].map(e => e.textContent)"
                                ".find(t => /^run-\\d{8}T\\d{6}Z-[0-9a-f]{6}$/.test((t||'').trim()))") or "").strip()
        print("RUN", run_id, flush=True)
        if not RUN_ID.match(run_id):
            sys.exit("no run id on the Run screen")

        # The community: the highest-scoring one whose evidence lists the lpformer factor.
        api = f"{BASE}/api/runs/{run_id}/results"
        rows = page.request.get(f"{api}/communities?limit=100&offset=0").json()["rows"]
        key = None
        for row in sorted(rows, key=lambda r: -r["score"]):
            detail = page.request.get(f"{api}/community/{row['key']}").json()
            hit = [f for f in detail["evidence"]["factors"] if f["factor_id"] == "lpformer"]
            if hit:
                key = row["key"]
                print("COMMUNITY", key, "score", row["score"], "members", row["size"], "lpformer", hit[0], flush=True)
                break
        if key is None:
            sys.exit("the lpformer factor fired in none of the top 100 communities")

        page.goto(f"{BASE}/results?run={run_id}&community={key}")
        expect(page.get_by_text("Score and its parts")).to_be_visible()
        time.sleep(3)
        shot(page, "42-lpformer-community", full=True)
        card = page.locator("section, div").filter(has=page.get_by_role("heading", name="Evidence", exact=True)).last
        card.scroll_into_view_if_needed()
        time.sleep(0.5)
        shot(page, "43-lpformer-evidence", clip=card)
        b.close()


def stage_neo4j(run_id: str, key: str, password: str) -> None:
    queries = [
        ("20-neo4j-ring",
         f"MATCH (c:RiskCommunity {{community_key: '{key}'}})<-[r:IN_RISK_COMMUNITY]-(a:Account) "
         "OPTIONAL MATCH (a)-[s:USES_DEVICE|HAS_ADDRESS]->(i) RETURN c, r, a, s, i"),
        ("21-neo4j-table",
         f"MATCH (c:RiskCommunity {{community_key: '{key}'}}) MATCH (l:LabRun {{run_id: c.run_id}}) "
         "RETURN round(c.score, 2) AS score, c.size AS members, c.risk_disposition AS decision, c.risk_disposition_by AS by, "
         "c.summary_source AS summary, l.run_id AS run, l.route_pull AS pulled_by, l.route_push AS pushed_by"),
    ]
    with sync_playwright() as p:
        b, page = browser(p)
        page.set_viewport_size({"width": 1400, "height": 900})
        page.goto(NEO4J_BROWSER)
        page.get_by_label("Password").fill(password)
        page.keyboard.press("Enter")
        time.sleep(6)
        try:
            page.get_by_role("button", name="Dismiss").click(timeout=3000)
        except Exception:  # noqa: BLE001 (no tip shown)
            pass
        try:  # fold the Queries side panel for room
            page.locator("button").filter(has=page.locator("svg")).nth(6).click(timeout=2000)
        except Exception:  # noqa: BLE001
            pass
        for name, q in queries:
            editor = page.locator(".cm-content, [role='textbox'], textarea").first
            editor.click()
            page.keyboard.press("Control+A")
            page.keyboard.type(q)
            page.keyboard.press("Escape")
            page.keyboard.press("Control+Enter")
            time.sleep(6)
            try:
                page.get_by_role("button", name="Dismiss").click(timeout=1500)
            except Exception:  # noqa: BLE001
                pass
            page.mouse.move(5, 400)
            time.sleep(1)
            shot(page, name)
        b.close()


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "run"
    if stage == "run":
        stage_run()
    elif stage == "ring":
        stage_ring(sys.argv[2], sys.argv[3])
    elif stage == "neo4j":
        stage_neo4j(sys.argv[2], sys.argv[3], sys.argv[4])
    elif stage == "agent":
        stage_agent(sys.argv[2], sys.argv[3])
    elif stage == "lpformer":
        stage_lpformer()
    else:
        sys.exit(__doc__)
