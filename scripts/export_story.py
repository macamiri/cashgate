"""Export one demo business's scored year for the site: the plain rule against the guard.

Writes site/data/<id>/story.json with
  daily      per day of the scored year: operating balance, declines, borrow-backs and the amount
             owed, under both rules (dollars)
  nights     per firing night: the guard's route, whether it asked, the tracker offset, the lower
             bound per route, and 19 forecast quantiles per route (days of spending)
  summary    totals for the year
The threshold is lambda_hat at the main harm limit, read from reports/certify.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from cashgate.policysim import START, STOP, data_faults, precompute
from cashgate.router import DecisionLog, make_policy
from cashgate.sim.engine import debits_by_day, run, static_rule
from cashgate.sim.world import make_world

from export_site import AS_OF, DEMO_FAMILY, DEMO_SEED, pick_business  # noqa: F401

ALPHA_MAIN = 0.005
QS = np.linspace(0.05, 0.95, 19)


def dollars(x) -> list:
    return [round(float(v) / 100, 2) for v in x]


def main() -> int:
    cert = json.loads(Path("reports/certify.json").read_text())
    lam = next(r["lambda_hat"] for r in cert["results"] if r["alpha"] == ALPHA_MAIN)
    b, _ = pick_business()
    pre = precompute(b, seed=DEMO_SEED * 10_000)
    closed, missed, _ = data_faults(b, seed=0)
    log = DecisionLog()
    guard = run(b, make_policy(pre, np.array([lam]), gate_closed=closed, observed_shift=missed, log=log), k=1)
    plain = run(b, static_rule())
    by_day = debits_by_day(b)

    days = range(START, STOP)
    daily = {
        "day": list(days),
        "plain_operating": dollars(plain.operating_close[START:STOP, 0]),
        "guard_operating": dollars(guard.operating_close[START:STOP, 0]),
        "plain_declines": plain.declines[START:STOP, 0].tolist(),
        "guard_declines": guard.declines[START:STOP, 0].tolist(),
        "plain_borrow": dollars(plain.borrow_back[START:STOP, 0]),
        "guard_borrow": dollars(guard.borrow_back[START:STOP, 0]),
        "guard_owed": dollars(guard.owed[START:STOP, 0]),
        "deposits": dollars(b.deposits[START:STOP]),
        "split": dollars(guard.gross_split[START:STOP]),
        "plain_let": [1.0] * (STOP - START),
        "guard_let": [None if np.isnan(v) else round(float(v), 3) for v in guard.let_fraction[START:STOP, 0]],
        "guard_sweep": dollars(guard.sweeps[START:STOP, 0]),
        "bills": [[{"what": x.category, "amount": round(x.amount / 100, 2)} for x in by_day[d] if x.category != "card"]
                  for d in range(START, STOP)],
    }
    nights = []
    for d, frac, asked in zip(log.days, log.route, log.asked):
        row = {"day": d, "let": float(frac[0]), "asked": bool(asked[0]), "g1_closed": d in closed,
               "split": round(float(guard.gross_split[d]) / 100, 2),
               "sweep": round(float(guard.sweeps[d, 0]) / 100, 2)}
        if d in pre.samples and d not in closed:
            s, q = pre.samples[d], pre.offset[d]
            shift = (float(guard.operating_close[d - 1, 0]) - pre.base_op[d]) / pre.daily_out
            row["offset"] = round(q, 3)
            row["shift"] = round(shift, 3)
            row["bound"] = [round(float(np.quantile(s[r], pre.alpha, method="inverted_cdf")) - q + shift, 3)
                            for r in range(3)]
            row["quantiles"] = [[round(float(v) + shift, 2) for v in np.quantile(s[r], QS)] for r in range(3)]
        nights.append(row)

    summary = {
        "business_id": b.business_id, "industry": b.industry, "buffer_days": round(b.buffer_days, 1),
        "split_share": round(b.split_share, 3), "floor": round(b.floor / 100, 2),
        "daily_spend": round(pre.daily_out / 100, 2), "lambda_hat": lam, "alpha": ALPHA_MAIN,
        "tracker_alpha": pre.alpha, "start_day": START, "stop_day": STOP,
        "plain": {"declines": int(plain.declines[START:STOP, 0].sum()),
                  "borrow_back": round(float(plain.borrow_back[START:STOP, 0].sum()) / 100, 2)},
        "guard": {"declines": int(guard.declines[START:STOP, 0].sum()),
                  "borrow_back": round(float(guard.borrow_back[START:STOP, 0].sum()) / 100, 2),
                  "let_share": round(float(np.mean([n["let"] for n in nights])), 3),
                  "asks": int(sum(n["asked"] for n in nights)),
                  "g1_pauses": int(sum(n["g1_closed"] for n in nights)),
                  "owed_mean": round(float(guard.owed[START:STOP, 0].mean()) / 100, 2),
                  "owed_end": round(float(guard.owed[STOP - 1, 0]) / 100, 2)},
        "nights": len(nights),
    }
    out = Path("site/data") / b.business_id / "story.json"
    out.write_text(json.dumps({"summary": summary, "daily": daily, "nights": nights,
                               "quantile_levels": QS.round(2).tolist()}, separators=(",", ":")) + "\n")
    export_fleet(cert)
    print(json.dumps(summary, indent=1))
    return 0


def export_fleet(cert: dict) -> None:
    """The population results the site charts: risk and let-through against the threshold."""
    faults = json.loads(Path("reports/fault_suite.json").read_text())
    cal = json.loads(Path("reports/calibration.json").read_text())
    mon = json.loads(Path("reports/monitor.json").read_text())
    fleet = {"lambdas": cert["lambdas_days_of_spend"], "pools": cert["pools"], "delta": cert["delta"],
             "curves": {p: cert["curves"][p] for p in ("calibration", "test", "shift")},
             "results": cert["results"], "static_test": cert["static_test"], "static_shift": cert["static_shift"],
             "faults": {k: faults[k] for k in ("businesses_used", "overall_recall", "gate_recall_excl_c8", "canary_always_pass_recall",
                                               "false_alarm_rate", "by_fault", "blind_spot_probes")},
             "calibration": cal["miss_rate"], "parity": json.loads(Path("reports/parity.json").read_text()), "monitor": {k: mon[k] for k in ("alpha", "delta_year1", "period_days", "power")},
             "sensitivity": json.loads(Path("reports/sensitivity.json").read_text())["arms"]}
    Path("site/data/fleet.json").write_text(json.dumps(fleet, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    sys.exit(main())
