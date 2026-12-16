"""Fault and benign-change injectors. Each is a plain SQL file, so the browser demo runs the same ones.

Every injection runs inside a transaction that is rolled back afterwards, so one ledger can be
tested against every fault without rebuilding it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import resources

import duckdb

from .gate import GateResult, run_gate

ALWAYS_PASS = "SELECT NULL AS check_id, NULL AS account_id, NULL AS ref_date, NULL AS detail WHERE FALSE"


@dataclass(frozen=True)
class Injector:
    name: str
    sql: str
    targets: tuple[str, ...]  # check-name prefixes expected to fire, e.g. ("c1",)


def _load(folder: str) -> list[Injector]:
    root = resources.files("cashgate").joinpath(folder)
    tail = root.joinpath("_apply.sql").read_text() if root.joinpath("_apply.sql").is_file() else ""
    out = []
    for p in sorted(root.iterdir()):
        if not p.name.endswith(".sql") or p.name.startswith("_"):
            continue
        sql = p.read_text()
        m = re.search(r"target:\s*(C\d)", sql)
        targets = (m.group(1).lower(),) if m else ()
        if "_new" in sql and tail:
            sql = sql + "\n" + tail
        out.append(Injector(p.name.removesuffix(".sql"), sql, targets))
    return out


def faults() -> list[Injector]:
    return _load("faults")


def benign() -> list[Injector]:
    return _load("benign")


def always_pass_checks(checks: dict[str, str]) -> dict[str, str]:
    """The planted broken gate: same check names, none of them can ever fire."""
    return {name: ALWAYS_PASS for name in checks}


def inject_and_check(con: duckdb.DuckDBPyConnection, inj: Injector, k: int, seed: int,
                     checks: dict[str, str] | None = None) -> GateResult:
    sql = inj.sql.replace("{k}", str(k)).replace("{seed}", str(seed))
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(sql)
        return run_gate(con, checks)
    finally:
        con.execute("ROLLBACK")
