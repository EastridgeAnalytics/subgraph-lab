"""`python -m lab <command>`. Each command delegates to the code that owns it: `run` and `push` to the default pack
(`lab.packs`; the fraud example's pipeline and push command, `lab/packs/fraud/run.py` has the table)."""
from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("DO_NOT_TRACK", "1")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m lab", description="subgraph-lab")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("version", help="print the lab's and Relate's versions")
    sub.add_parser("serve", help="the API, the app, the MCP tools, and relate serve for the current run")
    r = sub.add_parser("run", help="run a recipe end to end, stopping before the push")
    r.add_argument("--recipe", default=None, help="a recipe YAML; default is the default recipe")
    pu = sub.add_parser("push", help="print a run's review from the running lab and, with --confirm, push it "
                                     "(a person's confirm, decision 54)")
    pu.add_argument("run_id", metavar="RUN_ID")
    pu.add_argument("--confirm", action="store_true", help="push after printing the review; without it nothing is sent")
    pu.add_argument("--url", default=None,
                    help="the running lab; default http://127.0.0.1:LAB_PORT, or port 8000 inside the lab's container")
    a = p.parse_args(argv)

    if a.cmd == "version":
        from lab import __version__
        from lab.common.relate_cli import relate_cli

        print(f"subgraph-lab {__version__}; {relate_cli(['--version']).stdout.splitlines()[0]}")
        return 0
    if a.cmd == "serve":
        from lab.api.server import serve

        return serve()
    if a.cmd == "run":
        from lab.packs import default_hook

        run = default_hook("pipeline", "run_file")(a.recipe)
        print(run.id)
        return 0
    if a.cmd == "push":
        from lab.packs import default_hook

        return default_hook("api.push_cli", "push_command")(a.run_id, confirm=a.confirm, url=a.url)
    return 2


if __name__ == "__main__":
    sys.exit(main())
