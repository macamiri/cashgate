"""Set the C8 threshold by split conformal on clean ledgers that no other experiment uses.

For each clean ledger i (family A, seed 303), S_i is the largest C8 score over its invoice
payments (minus infinity when no payment is scored). With n exchangeable ledgers, choosing
    T = the ceil((n + 1)(1 - eps))-th smallest S_i
gives P(S_new > T) <= eps for a new clean ledger from the same population: at most eps of clean
ledgers trip C8 (Vovk et al. 2005; Angelopoulos and Bates 2021, the split conformal quantile).
Checks that the literal in c8_payer_profile.sql equals T (rounded up to 2 decimals); with --write
it updates the literal. Writes reports/c8_calibration.json.
"""

from __future__ import annotations

import json
import math
import re
import sys
from importlib import resources
from pathlib import Path

import numpy as np

from cashgate.sim.ledger import build_ledger
from cashgate.sim.world import make_world

EPS, SEED, N = 0.02, 303, 200
SQL = Path(str(resources.files("cashgate").joinpath("checks/c8_payer_profile.sql")))
LITERAL = re.compile(r"WHERE score > ([0-9.]+)  -- threshold")


def max_score(con, sql: str) -> float:
    body = LITERAL.sub("WHERE score > -1e9  -- threshold", sql)
    rows = con.execute(f"SELECT max(CAST(regexp_extract(detail, 'score (-?[0-9.]+)', 1) AS DOUBLE)) FROM ({body})").fetchone()
    return -math.inf if rows[0] is None else float(rows[0])


def main() -> int:
    sql = SQL.read_text()
    rng = np.random.default_rng(SEED)
    scores = []
    for b in make_world(SEED, N, "A"):
        scores.append(max_score(build_ledger(b, int(rng.integers(500, 700))), sql))
    s = np.sort(np.array(scores))
    k = math.ceil((N + 1) * (1 - EPS))
    t = math.inf if k > N else float(s[k - 1])
    t_lit = math.ceil(t * 100) / 100
    current = float(LITERAL.search(sql).group(1))
    out = {"eps": EPS, "seed": SEED, "ledgers": N, "ledgers_with_scored_payments": int(np.isfinite(s).sum()),
           "rank": k, "threshold": t, "threshold_literal": t_lit, "literal_in_sql": current,
           "in_sample_trip_rate": float(np.mean(np.array(scores) > t_lit))}
    Path("reports/c8_calibration.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=1))
    if "--write" in sys.argv:
        SQL.write_text(LITERAL.sub(f"WHERE score > {t_lit:.2f}  -- threshold", sql))
        print("updated", SQL)
        return 0
    return 0 if abs(current - t_lit) < 1e-9 else 1


if __name__ == "__main__":
    sys.exit(main())
