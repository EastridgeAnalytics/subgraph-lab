"""Statements for a pull, the generic part: names in Cypher, `--param` binding, and a recipe's own Cypher.

`relate pull --query` takes one statement or a `;`-separated list, and every statement must RETURN graph
elements. Parameters travel as `--param N=V`, which binds JSON scalars only. A pack builds its own statements from
its schema; the fraud example's schema mode is in `lab.packs.fraud.roundtrip.queries`.

The same statements run over Bolt in the fallback. There a pack can also give them a key range (`KEY_LO`, `KEY_HI`),
so parallel readers read disjoint slices.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

Scalar = str | int | float | bool | None

KEY_LO, KEY_HI = "key_lo", "key_hi"  # the Bolt fallback's key-range parameters
SINCE, UNTIL = "since", "until"

_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def ident(name: str) -> str:
    """A label, relationship type or property name, in backticks only when Cypher needs them."""
    return name if _PLAIN.fullmatch(name) else "`" + name.replace("`", "``") + "`"


def literal(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


@dataclass(frozen=True)
class PullStatements:
    """What to run: the statements, and the parameters they bind."""

    statements: tuple[str, ...]
    params: dict[str, Scalar] = field(default_factory=dict)
    raw: str | None = None  # cypher mode: the query exactly as the recipe wrote it

    @property
    def query(self) -> str:
        """The text for `relate pull --query`."""
        return self.raw if self.raw is not None else ";\n".join(self.statements)

    def cli_params(self) -> list[str]:
        return param_args(self.params)


def param_args(params: dict[str, Scalar]) -> list[str]:
    """`--param N=V` pairs. Values are JSON, so the string "123" stays a string and 123 stays an integer."""
    args: list[str] = []
    for name, value in params.items():
        args += ["--param", f"{name}={json.dumps(value, ensure_ascii=False)}"]
    return args


def check_params(params: dict) -> dict[str, Scalar]:
    """`relate pull --param` binds JSON scalars only, so a list or a map is refused here, with its name."""
    for name, value in params.items():
        if not _PLAIN.fullmatch(str(name)):
            raise ValueError(f"pull param name {name!r} is not a plain identifier")
        if value is not None and not isinstance(value, str | int | float | bool):
            raise ValueError(
                f"pull param {name!r} is a {type(value).__name__}; relate pull --param binds JSON scalars only "
                "(string, number, boolean or null)"
            )
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"pull param {name!r} is {value}, which JSON cannot carry")
    return dict(params)


def split_statements(text: str) -> list[str]:
    """Split a `;`-separated statement list, leaving `;` inside strings, backticks and comments alone."""
    out: list[str] = []
    buf: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "'\"`":
            j = i + 1
            while j < n:
                if text[j] == "\\" and ch != "`":
                    j += 2
                    continue
                if text[j] == ch:
                    if ch == "`" and text[j + 1 : j + 2] == "`":
                        j += 2
                        continue
                    break
                j += 1
            buf.append(text[i : j + 1])
            i = j + 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif ch == ";":
            out.append("".join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    out.append("".join(buf).strip())
    return [s for s in out if s]


def check_iso(name: str, value: str) -> str:
    """`value` when it is ISO-8601; else a ValueError that names `pull.<name>`."""
    try:
        datetime.fromisoformat(value)
    except ValueError as e:
        raise ValueError(f"pull.{name} must be ISO-8601, got {value!r}") from e
    return value


class CypherPull(Protocol):
    """What `cypher_statements` reads from a pull spec. The recipe's `PullSpec` has these."""

    mode: str
    query: str | None
    params: dict


def cypher_statements(spec: CypherPull) -> PullStatements:
    """Cypher mode: the recipe's query as written, and its parameters, which must be JSON scalars."""
    if spec.mode != "cypher" or not spec.query:
        raise ValueError("cypher_statements needs a cypher pull with a query")
    statements = split_statements(spec.query)
    if not statements:
        raise ValueError("the pull query has no statement in it")
    return PullStatements(tuple(statements), check_params(spec.params), raw=spec.query)
