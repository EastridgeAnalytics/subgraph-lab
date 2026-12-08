"""Write every pack contract's JSON schema to `lab/packs/next_action/contracts/schemas/`, as `tools/export_schemas.py` does for
the lab's. `tests/next_action/test_contracts.py` fails when the files and the models disagree.

    uv run python -m lab.packs.next_action schemas
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from lab.packs.next_action.contracts import api, frames, graph, manifest, sim

OUT = Path(__file__).resolve().parent / "schemas"


def models() -> dict[str, type[BaseModel]]:
    found: dict[str, type[BaseModel]] = {}
    for mod in (api, frames, graph, manifest, sim):
        for name, obj in vars(mod).items():
            if isinstance(obj, type) and issubclass(obj, BaseModel) and obj.__module__ == mod.__name__:
                found[name] = obj
    return dict(sorted(found.items()))


def render() -> dict[str, str]:
    return {f"{name}.json": json.dumps(m.model_json_schema(), indent=2, sort_keys=True) + "\n"
            for name, m in models().items()}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    files = render()
    for old in OUT.glob("*.json"):
        if old.name not in files:
            old.unlink()
    for name, text in files.items():
        with (OUT / name).open("w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(f"wrote {len(files)} schemas to {OUT}")
    return 0
