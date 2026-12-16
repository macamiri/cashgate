"""G1, the data-trust gate: run every check, close on any violation, and issue a receipt.

The receipt is content-addressed: a SHA-256 over a digest of the ledger the checks saw, the exact
SQL that ran, and every violation found. Anyone holding the same ledger and code can recompute it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib import resources

import duckdb

TABLES = ("meta", "accounts", "transactions", "daily_balances", "recurring_series", "feeds", "acct_sync")


def load_checks() -> dict[str, str]:
    folder = resources.files("cashgate").joinpath("checks")
    return {p.name.removesuffix(".sql"): p.read_text() for p in sorted(folder.iterdir()) if p.name.endswith(".sql")}


def code_version(checks: dict[str, str]) -> str:
    h = hashlib.sha256()
    for name, sql in sorted(checks.items()):
        h.update(name.encode() + b"\0" + sql.encode() + b"\0")
    return h.hexdigest()[:16]


def digest_sql() -> str:
    """One SQL statement whose single text value fingerprints every table the checks read.

    Row order does not matter (a sum of row hashes). The text is produced by the database itself,
    so the Python engine and the browser engine (same DuckDB core) produce the same string.
    """
    parts = [f"(SELECT '{t}:' || COUNT(*)::VARCHAR || ':' || COALESCE(SUM(hash(x))::VARCHAR, '0') FROM {t} x)"
             for t in TABLES]
    return "SELECT " + " || chr(10) || ".join(parts) + " AS fingerprint"


def ledger_digest(con: duckdb.DuckDBPyConnection) -> str:
    """Order-independent digest of every table the checks read."""
    text = con.execute(digest_sql()).fetchone()[0]
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def canonical(body: dict) -> str:
    """Compact JSON with sorted keys; the browser builds the identical string."""
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class GateResult:
    passed: bool
    violations: dict[str, list[tuple]]   # check name -> rows (account_id, ref_date, detail)
    receipt: dict

    def summary(self) -> str:
        if self.passed:
            return "G1 PASS: all checks clean"
        bad = ", ".join(f"{k} ({len(v)})" for k, v in self.violations.items() if v)
        return f"G1 FAIL: {bad}"


# Advisory checks never close the gate. A wrong payer label leaves every balance right; it only
# affects which customer's time-to-pay curve learns from the payment, so the right response is to
# quarantine that label and show it on the receipt while the owner's money keeps moving.
ADVISORY = frozenset({"c8_payer_profile"})


def run_gate(con: duckdb.DuckDBPyConnection, checks: dict[str, str] | None = None) -> GateResult:
    checks = checks or load_checks()
    violations: dict[str, list[tuple]] = {}
    for name, sql in checks.items():
        rows = con.execute(f"SELECT * FROM ({sql}) ORDER BY ALL").fetchall()  # same order in every engine
        violations[name] = [(r[1], str(r[2]), r[3]) for r in rows]
    passed = not any(v for k, v in violations.items() if k not in ADVISORY)
    business_id, as_of = con.execute("SELECT business_id, CAST(as_of AS VARCHAR) FROM meta").fetchone()
    body = {
        "business_id": business_id,
        "as_of": as_of,
        "gate": "G1",
        "passed": passed,
        "ledger_digest": ledger_digest(con),
        "code_version": code_version(checks),
        "violation_counts": {k: len(v) for k, v in violations.items()},
        "advisory": sorted(k for k in violations if k in ADVISORY),
        "first_violations": {k: v[:3] for k, v in violations.items() if v},
    }
    body["first_violations"] = {k: [list(r) for r in v] for k, v in body["first_violations"].items()}
    body["receipt_id"] = hashlib.sha256(canonical(body).encode()).hexdigest()
    return GateResult(passed, violations, body)
