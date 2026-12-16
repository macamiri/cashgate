"""Export the demo business and the SQL to site/ so the browser runs the same checks.

Writes:
  site/data/<id>/<table>.parquet       the ledger the gate reads
  site/data/<id>/expected.json         receipts computed here in Python, for every fault at k=3
  site/sql/checks/*.sql, site/sql/faults/*.sql, site/sql/digest.sql
  site/data/manifest.json
The browser recomputes each receipt and shows whether it matches the Python one.
"""

from __future__ import annotations

import json
import shutil
import sys
from importlib import resources
from pathlib import Path

import numpy as np

from cashgate.faults import faults, inject_and_check
from cashgate.gate import TABLES, digest_sql, run_gate
from cashgate.sim.ledger import build_ledger
from cashgate.sim.world import make_world

SITE = Path("site")
DEMO_SEED, DEMO_FAMILY, AS_OF = 41, "A", 600


def pick_business():
    """A thin-buffer business whose clean ledger passes G1 (where the guard matters most)."""
    for b in make_world(DEMO_SEED, 40, DEMO_FAMILY):
        if b.buffer_days < 10:
            con = build_ledger(b, AS_OF)
            if run_gate(con).passed:
                return b, con
    raise SystemExit("no demo business found")


def main() -> int:
    b, con = pick_business()
    out = SITE / "data" / b.business_id
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for t in TABLES:
        con.execute(f"COPY (SELECT * FROM {t} ORDER BY ALL) TO '{out / (t + '.parquet')}' (FORMAT parquet)")  # sorted: same bytes every run
    expected = {"clean": run_gate(con).receipt}
    for inj in faults():
        expected[inj.name] = inject_and_check(con, inj, k=3, seed=1).receipt
    (out / "expected.json").write_text(json.dumps(expected, indent=1, sort_keys=True) + "\n")

    sql = SITE / "sql"
    if sql.exists():
        shutil.rmtree(sql)
    for folder in ("checks", "faults"):
        (sql / folder).mkdir(parents=True)
        for p in resources.files("cashgate").joinpath(folder).iterdir():
            if p.name.endswith(".sql"):
                (sql / folder / p.name).write_text(p.read_text())
    (sql / "digest.sql").write_text(digest_sql() + "\n")
    manifest = {"businesses": [{"id": b.business_id, "buffer_days": round(b.buffer_days, 1),
                                "industry": b.industry, "tables": list(TABLES)}],
                "checks": sorted(p.name for p in (sql / "checks").iterdir()),
                "faults": sorted(p.name for p in (sql / "faults").iterdir())}
    (SITE / "data" / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"exported {b.business_id} (buffer {b.buffer_days:.1f} days, {b.industry}) to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
