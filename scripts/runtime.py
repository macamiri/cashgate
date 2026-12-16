"""Measure what a nightly batch costs per business, on this machine, single process.

G1: build one ledger and run every check (median of 20 businesses). Forecast: one business-night
of the 200-path simulation, and the learned forecaster's feature build plus prediction (median over
the nights of 5 businesses). Writes reports/runtime.json.
"""

from __future__ import annotations

import json
import platform
import sys
import time
from pathlib import Path

import numpy as np

from cashgate.forecast import history, simulate
from cashgate.gate import run_gate
from cashgate.learned import LearnedForecaster, features, route_shifts
from cashgate.policysim import START
from cashgate.sim.engine import run, static_rule
from cashgate.sim.ledger import build_ledger
from cashgate.sim.world import make_world


def ms(f) -> float:
    t = time.perf_counter()
    f()
    return 1000 * (time.perf_counter() - t)


def main() -> int:
    g1 = []
    for b in make_world(77, 20, "A"):
        con = build_ledger(b, 600)
        g1.append(ms(lambda: run_gate(con)))
    model = LearnedForecaster.load()
    sim, learned = [], []
    rng = np.random.default_rng(0)
    for b in make_world(78, 5, "A"):
        hist, ref = history(b), run(b, static_rule())
        for d in range(START, START + 60):
            if b.deposits[d - 1] <= 0:
                continue
            op0 = float(ref.operating_close[d - 1, 0])
            box = {}
            sim.append(ms(lambda: box.setdefault("s", simulate(b, hist, d, op0, 0.0, 200, rng))))
            learned.append(ms(lambda: model.bound_samples(features(b, hist, d, op0, box["s"][0]), route_shifts(b, hist, d))))
    out = {"machine": f"{platform.machine()} {platform.system()}", "python": platform.python_version(),
           "g1_all_checks_ms_median": float(np.median(g1)), "forecast_sim_ms_median": float(np.median(sim)),
           "learned_ms_median": float(np.median(learned)), "businesses_g1": 20, "nights_forecast": len(sim)}
    per_biz_s = (out["g1_all_checks_ms_median"] + out["forecast_sim_ms_median"] + out["learned_ms_median"]) / 1000
    out["core_hours_per_night_for_150k_businesses"] = per_biz_s * 150_000 / 3600
    Path("reports/runtime.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
