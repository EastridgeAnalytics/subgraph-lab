"""`python -m lab.packs.next_action <command>`: the next-best-action pack from the command line (page 09).

    generate --size small --out DIR      the stub generator's frames and generator.json (works in wave 0)
    load --frames DIR [--alongside fraud]   the frames into Neo4j over Bolt, with the pack's guard (data track)
    run --frames DIR | --neo4j           one run to its review, in this process (all three tracks)
    train --frames DIR [--epochs N] [--evaluate]   a run from frames, trained (and evaluated, with the table printed)
    review RUN_ID                        print the dry run from the running lab (LAB_PACKS=fraud,next_action on the server)
    push RUN_ID [--confirm]              the review, then, with --confirm, a person's push through the running lab
    retract RUN_ID --confirm             remove one run's writes from the master graph (map track)
    evaluate RUN_ID [--frames DIR]       holdout and test metrics by replay, as JSON, then as a table (model track)
    schemas                              write the pack's contract schemas to contracts/schemas/

The director owns this file; each command delegates to the track that owns the work.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("DO_NOT_TRACK", "1")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m lab.packs.next_action", description="the next-best-action pack")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="write the generator's frames")
    g.add_argument("--size", choices=["small", "default"], default="default")
    g.add_argument("--seed", type=int, default=None, help="default LAB_NEXT_ACTION_SEED")
    g.add_argument("--out", required=True)
    lo = sub.add_parser("load", help="load the frames into Neo4j over Bolt (empty, or this seed only)")
    lo.add_argument("--frames", required=True)
    lo.add_argument("--alongside", choices=["fraud"], default=None,
                    help="also accept the fraud example's seed and write-backs in the same database "
                         "(default: LAB_NEXT_ACTION_SEED_ALONGSIDE, else strict)")
    r = sub.add_parser("run", help="one run to its review, in this process")
    src = r.add_mutually_exclusive_group(required=True)
    src.add_argument("--frames", help="build the run store from a generator folder (route: frames)")
    src.add_argument("--neo4j", action="store_true", help="relate pull from the master graph (route: relate)")
    r.add_argument("--answers", default=None, help="the generator folder with the answer key, for evaluation")
    t = sub.add_parser("train", help="a run from frames, trained; with --evaluate, evaluated and its table printed")
    t.add_argument("--frames", required=True)
    t.add_argument("--epochs", type=int, default=None, help="default LAB_NEXT_ACTION_EPOCHS")
    t.add_argument("--evaluate", action="store_true")
    t.add_argument("--no-mlp", action="store_true", help="skip the no-graph baseline")
    for name in ("review", "push", "retract", "evaluate"):
        c = sub.add_parser(name)
        c.add_argument("run_id", metavar="RUN_ID")
        if name in ("push", "retract"):
            c.add_argument("--confirm", action="store_true")
        if name in ("review", "push"):
            c.add_argument("--url", default=None, help="the running lab; default http://127.0.0.1:LAB_PORT")
        if name == "evaluate":
            c.add_argument("--frames", default=None)
    sub.add_parser("schemas", help="write the pack's contract schemas")
    a = p.parse_args(argv)

    if a.cmd == "generate":
        from lab.packs.next_action.sim.writer import generate

        meta = generate(Path(a.out), a.size, a.seed)
        print(json.dumps(meta.model_dump(), indent=2, sort_keys=True))
        return 0
    if a.cmd == "load":
        from lab.packs.next_action.sim.loader import Refused, load

        try:
            print(json.dumps(load(Path(a.frames), alongside=a.alongside), indent=2, sort_keys=True))
        except Refused as e:  # as the bank's loader says it: the reason, no traceback, exit 2
            beside = ", beside the fraud example's seed" if a.alongside else ""
            print(f"Refused: {e}. This loader only fills an empty database or finishes its own "
                  f"load{beside}. Nothing was written.", file=sys.stderr)
            return 2
        return 0
    if a.cmd == "run":
        from lab.packs.next_action.contracts.manifest import NextActionRunSpec
        from lab.packs.next_action.pipeline import run_all
        from lab.packs.next_action.run import NextActionRun

        spec = (NextActionRunSpec(source="frames", frames_dir=a.frames) if a.frames
                else NextActionRunSpec(source="neo4j", frames_dir=a.answers))
        run = NextActionRun.create(spec)
        print(run.id)
        run_all(run)
        return 0
    if a.cmd == "train":
        from lab.packs.next_action.model.train import main as train_main

        return train_main(["--frames", a.frames, *(["--epochs", str(a.epochs)] if a.epochs is not None else []),
                           *(["--evaluate"] if a.evaluate else []), *(["--no-mlp"] if a.no_mlp else [])])
    if a.cmd in ("review", "push"):
        return _through_lab(a.cmd, a.run_id, confirm=getattr(a, "confirm", False), url=a.url)
    if a.cmd == "retract":
        from lab.packs.next_action.run import NextActionRun
        from lab.packs.next_action.writeback.retract import retract
        from lab.writeback.common import WritebackRetractNotConfirmed

        try:
            print(retract(NextActionRun(a.run_id), confirm=a.confirm))
        except WritebackRetractNotConfirmed as e:  # the refusal and how to go on, no traceback
            print(e, file=sys.stderr)
            print("Run again with --confirm to retract it.", file=sys.stderr)
            return 1
        return 0
    if a.cmd == "evaluate":
        from lab.packs.next_action.model.evaluate import evaluate, load_evaluation, table
        from lab.packs.next_action.run import NextActionRun

        run = NextActionRun(a.run_id)
        try:
            print(json.dumps(evaluate(run, a.frames), indent=2, sort_keys=True))
        finally:
            run.close()
        print(table(load_evaluation(run)))
        return 0
    if a.cmd == "schemas":
        from lab.packs.next_action.contracts.export import main as export

        return export()
    return 2


def _through_lab(cmd: str, run_id: str, *, confirm: bool, url: str | None) -> int:
    """The pack's review and push over HTTP, through the routes an agent's tools and a person both meet (decision 54).
    Exit 0 when it printed the review or the push landed, 1 when the push stopped, 2 when the lab refused."""
    import httpx

    from lab.settings import get_settings

    base = (url or f"http://127.0.0.1:{get_settings().port}").rstrip("/")
    try:
        with httpx.Client(base_url=base, timeout=600) as client:
            review = client.get(f"/api/next-action/runs/{run_id}/review")
            if review.status_code != 200:
                print(review.json().get("detail", review.text), file=sys.stderr)
                return 2
            print(review.json()["plan_text"])
            if cmd == "review" or not confirm:
                print("Nothing was sent. Run again with --confirm to push." if cmd == "push" else "")
                return 0
            pushed = client.post(f"/api/next-action/runs/{run_id}/push", json={"confirm": True})
    except httpx.HTTPError as e:
        print(f"the lab at {base} could not be reached: {e}", file=sys.stderr)
        return 2
    if pushed.status_code != 200:
        print(pushed.json().get("detail", pushed.text), file=sys.stderr)
        return 2
    body = pushed.json()
    print(body["message"])
    return 0 if body["pushed"] else 1


if __name__ == "__main__":
    sys.exit(main())
