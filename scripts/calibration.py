"""Forecast calibration backtest: B0 vs B1, raw quantiles vs delayed ACI, and the drift monitor.

For each simulated business, decisions are the rule firings in year two. At each decision the
forecast produces margin samples; the realised margin comes from deterministic replay.
Writes reports/calibration.json and reports/calibration.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from cashgate.conformal import lower_bound, monitor_alarm, run_aci, run_tracker
from cashgate.forecast import H, history, realized, simulate
from cashgate.sim.engine import run, static_rule
from cashgate.sim.world import make_world

ALPHA = 0.10
GAMMAS = (0.01, 0.05)
ETA = 0.1  # the quantile tracker the guard uses (policysim.precompute)
N_PATHS = 200
N_BUSINESSES = 80
START, STOP = 380, 730 - H


def backtest_business(b, seed: int) -> dict:
    hist = history(b)
    r = run(b, static_rule())
    rng = np.random.default_rng(seed)
    samples, base_lb, y = [], [], []
    for d in range(START, STOP):
        if b.deposits[d - 1] <= 0:
            continue  # the rule does not fire
        op0, owed0 = float(r.operating_close[d - 1, 0]), 0.0
        s = simulate(b, hist, d, op0, owed0, N_PATHS, rng)[0]          # route: let through
        s0 = simulate(b, hist, d, op0, owed0, 1, rng, baseline=True)[0, 0]
        samples.append(s)
        base_lb.append(s0)
        y.append(realized(b, hist, d, op0, owed0)[0])
    y = np.array(y)
    out = {"n": len(y), "family": b.family}
    out["raw_B1_miss"] = float(np.mean([yy < lower_bound(s, ALPHA) for s, yy in zip(samples, y)]))
    out["B0_point_miss"] = float(np.mean(y < np.array(base_lb)))  # B0 has no spread: point forecast
    for g in GAMMAS:
        _, errs, aci = run_aci(samples, y, ALPHA, g, delay=H)
        out[f"aci_{g}_miss"] = float(errs.mean())
        out[f"aci_{g}_trace"] = aci.trace
    _, errs, _ = run_tracker(samples, y, ALPHA, ETA, delay=H)
    out["tracker_miss"] = float(errs.mean())
    # interval sharpness: median distance from median forecast to the lower bound, in days of spend
    out["median_width_days"] = float(np.median([np.median(s) - lower_bound(s, ALPHA) for s in samples]))
    return out


def main() -> int:
    res = {"A": [], "B": []}
    for fam, seed in (("A", 31), ("B", 32)):
        for i, b in enumerate(make_world(seed, N_BUSINESSES, fam)):
            res[fam].append(backtest_business(b, seed * 1000 + i))
    g = 0.05
    # Drift monitor: choose the alpha_t threshold on family A so at most 5% of business-years alarm.
    warm = 30
    mins_a = np.array([min(x[f"aci_{g}_trace"][warm:]) for x in res["A"]])
    threshold = float(np.quantile(mins_a, 0.05))
    alarms_a = np.mean([monitor_alarm(np.array(x[f"aci_{g}_trace"]), threshold, warm) is not None for x in res["A"]])
    alarms_b = np.mean([monitor_alarm(np.array(x[f"aci_{g}_trace"]), threshold, warm) is not None for x in res["B"]])

    def agg(fam, key):
        v = np.array([x[key] for x in res[fam]])
        return {"mean": float(v.mean()), "p10": float(np.quantile(v, 0.1)), "p90": float(np.quantile(v, 0.9))}

    summary = {
        "alpha": ALPHA, "tracker_eta": ETA, "horizon_days": H, "paths": N_PATHS, "businesses_per_family": N_BUSINESSES,
        "decisions": {f: int(sum(x["n"] for x in res[f])) for f in res},
        "miss_rate": {f: {k: agg(f, k) for k in ["B0_point_miss", "raw_B1_miss", "tracker_miss"] + [f"aci_{gg}_miss" for gg in GAMMAS]} for f in res},
        "median_width_days": {f: agg(f, "median_width_days") for f in res},
        "drift_monitor": {"gamma": g, "threshold_alpha_t": threshold,
                          "false_alarm_rate_A_business_years": float(alarms_a),
                          "alarm_rate_B_business_years": float(alarms_b)},
        "aci_bound_at_T": {str(gg): (max(ALPHA, 1 - ALPHA) + (H + 1) * gg) / (gg * np.mean([x["n"] for x in res["A"]]))
                           for gg in GAMMAS},
    }
    Path("reports").mkdir(exist_ok=True)
    Path("reports/calibration.json").write_text(json.dumps(summary, indent=2) + "\n")
    lines = [f"Target miss rate {ALPHA:.0%}; H = {H} days; {N_BUSINESSES} businesses per family.", "",
             "| method | family A miss (mean, p10-p90 across businesses) | family B miss |", "|---|---|---|"]
    for k, label in [("B0_point_miss", "B0 point forecast"), ("raw_B1_miss", "B1 raw 10% quantile"),
                     ("tracker_miss", f"B1 + delayed quantile tracker, eta {ETA} (used by the guard)")] + \
                    [(f"aci_{gg}_miss", f"B1 + delayed ACI, gamma {gg}") for gg in GAMMAS]:
        a, bb = summary["miss_rate"]["A"][k], summary["miss_rate"]["B"][k]
        lines.append(f"| {label} | {a['mean']:.1%} ({a['p10']:.1%} to {a['p90']:.1%}) | {bb['mean']:.1%} ({bb['p10']:.1%} to {bb['p90']:.1%}) |")
    dm = summary["drift_monitor"]
    lines += ["", f"Drift monitor (alpha_t < {dm['threshold_alpha_t']:.3f} after {warm} decisions): "
              f"alarms in {dm['false_alarm_rate_A_business_years']:.0%} of family A business-years (threshold set on these same business-years, so in sample; the guard does not use this monitor), "
              f"{dm['alarm_rate_B_business_years']:.0%} of family B."]
    Path("reports/calibration.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
