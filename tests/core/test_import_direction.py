"""The import direction: the clean core imports no pack, no fraud-bound module and no model example (`examples/`), and
the two packs never import each other. A static scan with `ast` of every module under `lab/`, so an import inside a function, one under `TYPE_CHECKING`,
a relative one, and `importlib.import_module("...")` with a literal name all count as much as one at the top."""
from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LAB = REPO / "lab"

# The fraud example is one folder, `lab/packs/fraud/`.
FRAUD_BOUND = ("lab.packs.fraud",)
PACKS_BY_NAME = ("lab.packs.fraud", "lab.packs.next_action")
EXAMPLES = ("examples",)  # the model examples sit on the core (an example may import the core, never the reverse)

# The core: every folder and file under lab/ but the packs' own folders, `lab/writeback/`, `lab/mapping/` and `lab/gnn/`
# among them. It imports no pack by name and no model example; `lab/packs/__init__.py`
# (the registry, which is core) is the one module that loads a pack, with `importlib`, and the only one with a dynamic
# import at all, so the scan sees every import the core makes.
CLEAN_CORE = ("lab/",)
REGISTRY = "lab/packs/__init__.py"

NEXT_ACTION = "lab/packs/next_action/"
FRAUD = "lab/packs/fraud/"
IMPORTERS = ("import_module", "__import__")


def _package(rel: str) -> list[str]:
    """The dotted package a module at `rel` (a repo-relative POSIX path) belongs to."""
    parts = rel.removesuffix(".py").split("/")
    return parts[:-1]  # `a/b/c.py` is in `a.b`; `a/b/__init__.py` is the package `a.b` itself


def imports(source: str, rel: str) -> list[tuple[int, list[str]]]:
    """Every import in `source`, with its line and the module names it may load: `import M` (M), `from M import a`
    (M, then M.a, since `a` may be a submodule), relative imports resolved against `rel`, and
    `importlib.import_module("M")` or `__import__("M")` with a literal name."""
    found: list[tuple[int, list[str]]] = []
    for node in ast.walk(ast.parse(source, filename=rel)):
        if isinstance(node, ast.Import):
            found += [(node.lineno, [alias.name]) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package = _package(rel)
                base = package[: len(package) - (node.level - 1)]
                module = ".".join([*base, *(node.module.split(".") if node.module else [])])
            else:
                module = node.module or ""
            found.append((node.lineno, [module, *(f"{module}.{a.name}" for a in node.names if a.name != "*")]))
        elif isinstance(node, ast.Call) and node.args:
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            first = node.args[0]
            if name in IMPORTERS and isinstance(first, ast.Constant) and isinstance(first.value, str):
                if not first.value.startswith("."):
                    found.append((node.lineno, [first.value]))
    return found


def dynamic_imports(source: str, rel: str) -> list[int]:
    """The lines of every `importlib.import_module(...)` or `__import__(...)` call, whatever its argument."""
    lines = []
    for node in ast.walk(ast.parse(source, filename=rel)):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            if name in IMPORTERS:
                lines.append(node.lineno)
    return lines


def _under(name: str, prefixes: tuple[str, ...]) -> str | None:
    return next((p for p in prefixes if name == p or name.startswith(p + ".")), None)


def violations(rel: str, source: str) -> list[str]:
    """`file:line imports NAME (rule)` for every import of `source` that crosses the boundary."""
    out = []
    if rel.startswith(NEXT_ACTION):
        rule, banned = "the next-action pack imports only the core", FRAUD_BOUND
    elif rel.startswith(FRAUD):
        rule, banned = "the fraud example never imports the next-action pack", ("lab.packs.next_action",)
    elif rel.startswith(CLEAN_CORE):
        rule, banned = "the core imports no pack by name and no model example", PACKS_BY_NAME + EXAMPLES
        if rel != REGISTRY:
            out += [f"{rel}:{line} loads a module dynamically (only {REGISTRY} may)"
                    for line in dynamic_imports(source, rel)]
    else:
        return []
    for line, names in imports(source, rel):
        for name in names:
            if hit := _under(name, banned):
                out.append(f"{rel}:{line} imports {name} ({rule}: {hit} is out of bounds)")
                break
    return out


def _modules() -> list[str]:
    return sorted(p.relative_to(REPO).as_posix() for p in LAB.rglob("*.py"))


def test_no_module_under_lab_imports_across_the_boundary():
    modules = _modules()
    for folder in ("lab/api/", "lab/roundtrip/", "lab/common/", "lab/writeback/", "lab/mapping/", "lab/gnn/",
                   NEXT_ACTION, FRAUD):
        assert any(rel.startswith(folder) for rel in modules), f"no module found under {folder}: the scan would pass empty"
    found = [v for rel in modules for v in violations(rel, (REPO / rel).read_text(encoding="utf-8"))]
    assert not found, "imports across the boundary:\n" + "\n".join(found)


def test_the_scan_sees_every_import_form():
    source = "\n".join([
        "from __future__ import annotations",
        "import importlib",
        "from typing import TYPE_CHECKING",
        "import lab.packs.fraud.scoring.signals as signals",
        "from lab.packs.fraud.contracts import graph",
        "if TYPE_CHECKING:",
        "    from lab.packs.fraud.run import Run",
        "def late():",
        "    from lab.packs.fraud.roundtrip.push import apply",
        "    importlib.import_module('lab.packs.fraud.slice.search')",
        "    __import__('lab.packs.fraud.pipeline')",
        "from ...fraud import keys",
        "from lab.roundtrip.ledger import fresh",
        "from .. import run",
    ])
    rel = "lab/packs/next_action/writeback/example.py"
    lines = [int(v.split(":")[1].split()[0]) for v in violations(rel, source)]
    assert sorted(lines) == [4, 5, 7, 9, 10, 11, 12]  # the core ledger (13) and the pack's own run (14) are in bounds
    assert violations("lab/common/example.py", "from lab.packs.fraud.keys import alert_key")
    assert violations("lab/api/example.py", "from lab.packs import fraud")
    assert not violations("lab/api/example.py", "from lab.packs import PackTool")  # the registry is core
    assert violations("lab/api/example.py", "import importlib\nimportlib.import_module(name)")
    assert not violations(REGISTRY, "import importlib\nimportlib.import_module(name)")
    assert violations("lab/packs/fraud/example.py", "from lab.packs.next_action.run import NextActionRun")
    assert not violations("lab/packs/fraud/example.py", "from lab.packs.fraud.scoring import score")
    assert violations("lab/mapping/example.py", "from examples.node2vec.example import embed")
    assert violations("lab/gnn/example.py", "import examples.tgn")
    assert not violations("lab/mapping/example.py", "from lab.gnn.graph import to_hetero")
    assert not violations("lab/packs/fraud/example.py", "from examples.node2vec import embed")  # a pack may run one
