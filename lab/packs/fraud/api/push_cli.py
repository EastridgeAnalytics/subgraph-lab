"""`python -m lab push RUN_ID [--confirm] [--url URL]`: a person's door to the push, beside the app's Review and push
screen (decision 54). In Docker: `docker compose exec lab python -m lab push RUN_ID --confirm`.

It talks to the running lab over HTTP, through the two routes the screen uses, so every refusal the API makes applies:
no confirm, a malformed or missing run, no review newer than the last thing staged. Without `--confirm` it prints the
review and sends nothing. With it, it prints the review first (that request is also the fresh review the push needs),
then pushes.

Exit codes: 0 pushed, or the review printed without `--confirm`; 1 the push stopped part way (the lab's manifest keeps
what landed, and the same command resumes it); 2 the lab refused or answered with an error, the answer was not the
lab's, or the lab could not be reached. Each of those is one line on stderr.
"""
from __future__ import annotations

import sys
from typing import TextIO

import httpx

from lab.contracts.api import PushResult
from lab.packs.fraud.contracts.api import Delta, PushEntity, Review

OK, STOPPED, REFUSED = 0, 1, 2


def default_url() -> str:
    """The lab on this machine: `LAB_PORT` on the host, 8000 inside the container (`serve_ports`)."""
    from lab.api.relate_server import serve_ports

    return f"http://127.0.0.1:{serve_ports()['lab']}"


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def _mb(n: int) -> str:
    """Bytes as MB (1,000,000 bytes), one decimal, two under 1 MB: `formatMB` in the app."""
    mb = n / 1_000_000
    return f"{mb:,.2f} MB" if mb < 1 else f"{mb:,.1f} MB"


def summary_sentence(d: Delta) -> str:
    """The sentence the Review and push screen opens with (`summarySentence` in app/src/screens/Review.tsx)."""
    return (f"This push adds {_plural(d.new_alerts, 'alert')} and "
            f"{_plural(d.new_communities, 'community', 'communities')}, updates scores on "
            f"{_plural(d.accounts_scored, 'account')}, and deletes nothing.")


def _table(entities: list[PushEntity], columns: tuple[str, ...]) -> list[str]:
    """Plain columns: the two text columns to the left, the numbers to the right."""

    def cell(e: PushEntity, c: str) -> str:
        value = getattr(e, c)
        if c == "landed":
            return "yes" if value else "no"
        return f"{value:,}" if isinstance(value, int) else str(value)

    rows = [list(columns)] + [[cell(e, c) for c in columns] for e in entities]
    widths = [max(len(r[i]) for r in rows) for i in range(len(columns))]
    return ["  " + "  ".join(v.ljust(w) if i < 2 else v.rjust(w) for i, (v, w) in enumerate(zip(r, widths, strict=True)))
            for r in rows]


def print_review(review: Review, out: TextIO) -> None:
    d = review.delta
    lines = [f"Run {review.run_id}", summary_sentence(d)]
    if review.push_requested_at:
        lines.append(f"An agent asked for this push at {review.push_requested_at}. Nothing has been sent.")
    lines += ["", "The plan, from relate push --dry-run (created and updated are the lab's own counts):"]
    lines += _table(review.plan, ("kind", "entity", "total", "created", "updated", "skipped", "batches"))
    if not review.plan:
        lines.append("  The dry run lists nothing to send.")
    lines += ["", "What changes, from the lab's own comparison with the master graph:",
              f"  {d.new_alerts:,} new alerts, {d.new_communities:,} new communities, {d.accounts_scored:,} accounts "
              f"scored, {d.vectors:,} vectors, {d.dispositions:,} reviewer decisions, about {_mb(d.bytes_estimate)} "
              "to send."]
    if d.missing_remote_keys:
        lines.append(f"  {d.missing_remote_keys:,} of the {d.sampled:,} accounts sampled are not on the master graph.")
    out.write("\n".join(lines) + "\n")


def print_result(result: PushResult, out: TextIO) -> None:
    head = "Pushed." if result.pushed else "The push stopped part way. Nothing was deleted."
    lines = ["", head, result.message, ""]
    lines += _table(result.entities, ("kind", "entity", "created", "updated", "landed"))
    if not result.pushed:
        lines += ["", f"Run python -m lab push {result.run_id} --confirm again to send what did not land."]
    out.write("\n".join(lines) + "\n")


def _detail(response: httpx.Response) -> str:
    """The lab's one sentence (`{"detail": ...}`), or what there is instead."""
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, list):  # a body the route could not read: where and why
        detail = "; ".join(f"{'.'.join(map(str, e.get('loc', [])))}: {e.get('msg')}" for e in detail
                           if isinstance(e, dict))
    return str(detail or response.text.strip()[:300] or response.reason_phrase)


def push_command(run_id: str, *, confirm: bool = False, url: str | None = None, client: httpx.Client | None = None,
                 out: TextIO | None = None, err: TextIO | None = None) -> int:
    """Print the review of `run_id` and, with `confirm`, push it through the running lab. Returns the exit code.

    `client` is any httpx client whose base URL is the lab (a test passes FastAPI's `TestClient`); without one, it
    makes its own for `url`, or for `default_url()`."""
    out, err = out or sys.stdout, err or sys.stderr
    http = client or httpx.Client(base_url=(url or default_url()).rstrip("/"),
                                  timeout=httpx.Timeout(None, connect=10.0))  # a large push takes a while
    where = str(http.base_url).rstrip("/")
    try:
        r = http.get(f"/api/runs/{run_id}/review")
        if r.status_code != 200:
            err.write(f"The lab answered {r.status_code}: {_detail(r)}\n")
            return REFUSED
        print_review(Review.model_validate(r.json()), out)
        if not confirm:
            out.write(f"\nNothing was sent. To push it: python -m lab push {run_id} --confirm\n")
            return OK
        r = http.post(f"/api/runs/{run_id}/push", json={"confirm": True})
        if r.status_code != 200:
            err.write(f"The lab answered {r.status_code}: {_detail(r)}\n")
            return REFUSED
        result = PushResult.model_validate(r.json())
        print_result(result, out)
        return OK if result.pushed else STOPPED
    except (httpx.ConnectError, httpx.ConnectTimeout):
        err.write(f"The lab is not reachable at {where}: start it, or pass --url. Nothing was sent.\n")
        return REFUSED
    except httpx.TransportError as e:  # the connection broke after the request went: say so, claim nothing
        err.write(f"The connection to the lab at {where} broke ({type(e).__name__}). Open the review to see what "
                  "landed.\n")
        return REFUSED
    except ValueError as e:  # an answer that is not the lab's JSON: another server on that port, say
        err.write(f"The answer from {where} is not the lab's ({type(e).__name__}). Check --url.\n")
        return REFUSED
    finally:
        if client is None:
            http.close()
