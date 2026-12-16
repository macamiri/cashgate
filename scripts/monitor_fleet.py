"""Does the online monitor catch a breach under shift, and does falling back restore the limit?

The monitor sees one label per business: its share of harmful moves over one 30-day period,
assigned by the business's index before any data. Labels of different businesses are independent,
so the betting test keeps its false-alarm level even though harm clusters inside a business
(docs/proofs.md section 4). In production the assignment restarts every year with a fresh test at
level 6 delta / (pi^2 y^2) in year y, so the levels sum to delta; the scored year here is year 1.

Pass 1: every business in a fleet runs the guard at the threshold certified for the shipped limit
        (alpha = 0.5%). Each business's label is revealed H days after its period ends.
Pass 2: if the monitor fired on day T, rerun the fleet from day T + 1 with a fallback threshold one
        day of spending more cautious.
Power: days to alarm at larger fleets, resampling per-business period labels from the shifted fleet,
       rescaled to k times alpha.
Writes reports/monitor.json and reports/monitor.md.
"""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from cashgate.forecast import H
from cashgate.monitor import HarmMonitor
from cashgate.policysim import START, STOP, precompute, score
from cashgate.sim.world import make_business

ALPHA, DELTA = 0.005, 0.05
DELTA_YEAR1 = 6 * DELTA / np.pi ** 2   # year 1 of the yearly restart
PERIOD = 30
N_PERIODS = (STOP - START) // PERIOD
FALLBACK_STEP = 1.0  # days of spending added to the threshold after an alarm
FLEETS = {"test_A": ("A", 5200, 400), "shift_B": ("B", 5300, 300)}
FLEET_SIZES = (1_000, 10_000, 100_000)   # businesses on the guard, for the power table
RATES = (1.0, 1.5, 2.0, 3.0)


def lambdas_from_certify() -> tuple[float, float]:
    c = json.loads(Path("reports/certify.json").read_text())
    lam = {r["alpha"]: r["lambda_hat"] for r in c["results"]}
    return lam[ALPHA], lam[ALPHA] + FALLBACK_STEP


def one(args):
    family, seed, i, lam, fb, switch = args
    b = make_business(np.random.default_rng([seed, i]), i, family)
    pre = precompute(b, seed * 10_000 + i)
    sc = score(b, pre, np.array([lam]), "on", seed=seed * 10_000 + i, switch_day=switch,  # same fault nights as certify.py
               fallback=None if switch is None else np.array([fb]))
    firing_year_one = int((b.deposits[:START] > 0).sum())  # known before the scored year starts
    return sc.days, sc.harm[:, 0], sc.moved[:, 0], int(sc.declines[0]), firing_year_one


def run_fleet(family, seed, n, lam, fb, switch):
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as ex:
        return list(ex.map(one, [(family, seed, i, lam, fb, switch) for i in range(n)], chunksize=4))


def period_label(days, harm, moved, p: int) -> float:
    """A business's harm share over period p (0 when it moved no money then, as in the certified loss)."""
    lo = START + p * PERIOD
    m = moved & (days >= lo) & (days < lo + PERIOD)
    return float((harm & m).sum() / m.sum()) if m.sum() else 0.0


def cohort_labels(rows) -> list[tuple[int, int, float]]:
    """(reveal day, business, label) for each business's assigned period, in reveal order."""
    out = []
    for b, (days, harm, moved, *_rest) in enumerate(rows):
        p = b % N_PERIODS
        out.append((START + (p + 1) * PERIOD - 1 + H, b, period_label(days, harm, moved, p)))
    return sorted(out)


def replay_monitor(rows) -> tuple[int | None, float]:
    """Feed the cohort labels in reveal order. Returns (alarm day or None, mean label)."""
    labels = cohort_labels(rows)
    mon = HarmMonitor(ALPHA, DELTA_YEAR1)
    alarm = None
    for day in sorted({r for r, _, _ in labels}):
        if mon.update(np.array([x for r, _, x in labels if r == day])) and alarm is None:
            alarm = day
    return alarm, float(np.mean([x for *_, x in labels]))


def every_period_label(rows) -> np.ndarray:
    """All businesses in all periods: only to describe the label distribution for the power table."""
    return np.array([period_label(days, harm, moved, p) for days, harm, moved, *_ in rows for p in range(N_PERIODS)])


def per_business(rows) -> float:
    """The quantity the certificate controls: mean over businesses of harmful moves / moves."""
    return float(np.mean([(h & m).sum() / m.sum() if m.sum() else 0.0 for _, h, m, *_ in rows]))


def power(pool: np.ndarray, rng: np.random.Generator, reps: int = 200) -> dict:
    """Days to alarm when N businesses are on the guard, each giving one label a year, in the same
    N_PERIODS periods and reveal days as the fleet run."""
    if pool.mean() <= 0:
        raise SystemExit("the shifted fleet had no harm, so its labels cannot be rescaled for the power table")
    res = {}
    for n in FLEET_SIZES:
        res[str(n)] = {}
        for k in RATES:
            scaled = np.minimum(pool * (k * ALPHA / pool.mean()), 1.0)
            hits = []
            for _ in range(reps):
                mon, day = HarmMonitor(ALPHA, DELTA_YEAR1), None
                for p in range(N_PERIODS):
                    if mon.update(rng.choice(scaled, size=n // N_PERIODS)):
                        day = (p + 1) * PERIOD - 1 + H   # days from the start of the year, as in cohort_labels
                        break
                hits.append(day)
            fired = [h for h in hits if h is not None]
            res[str(n)][str(k)] = {"true_mean": float(scaled.mean()), "share_fired_within_a_year": len(fired) / reps,
                                   "median_days_to_alarm": float(np.median(fired)) if fired else None}
    return res


def main() -> int:
    lam, fb = lambdas_from_certify()
    out = {"alpha": ALPHA, "delta": DELTA, "delta_year1": DELTA_YEAR1, "period_days": PERIOD, "n_periods": N_PERIODS,
           "lambda": lam, "fallback_lambda": fb}
    lines = [f"Monitor: alpha {ALPHA}, false-alarm level {DELTA} overall ({DELTA_YEAR1:.4f} in year 1); one label per business "
             f"(its harm share over one of {N_PERIODS} periods of {PERIOD} days); guard lambda {lam}, fallback {fb} (days of spending).", "",
             "| fleet | businesses | monitor fired | mean period label | harm rate per business, no fallback | with fallback | declines per business-year, no fallback | with fallback |",
             "|---|---|---|---|---|---|---|---|"]
    pool = None
    for name, (fam, seed, n) in FLEETS.items():
        rows = run_fleet(fam, seed, n, lam, fb, None)
        alarm, mean_label = replay_monitor(rows)
        decl = float(np.mean([r[3] for r in rows]))
        entry = {"businesses": n, "alarm_day": alarm, "alarm_day_into_year": None if alarm is None else alarm - START,
                 "mean_label": mean_label, "per_business_harm_rate": per_business(rows), "declines_per_business_year": decl}
        if alarm is not None:
            rows2 = run_fleet(fam, seed, n, lam, fb, alarm + 1)
            entry.update({"per_business_harm_rate_with_fallback": per_business(rows2),
                          "declines_per_business_year_with_fallback": float(np.mean([r[3] for r in rows2]))})
        if name == "shift_B":
            pool = every_period_label(rows)
            entry["every_period_mean_label"] = float(pool.mean())
        out[name] = entry
        f = lambda k, fmt: format(entry[k], fmt) if k in entry else "n/a"  # noqa: E731
        day = "no alarm" if alarm is None else f"day {alarm - START}"
        lines.append(f"| {name} | {n} | {day} | {mean_label:.2%} | {entry['per_business_harm_rate']:.2%} | "
                     f"{f('per_business_harm_rate_with_fallback', '.2%')} | {decl:.2f} | {f('declines_per_business_year_with_fallback', '.2f')} |")
    out["power"] = power(pool, np.random.default_rng(9))
    lines += ["", "Detection at larger fleets (labels resampled from the shifted fleet's per-business period labels, "
              "rescaled to a mean period label of k x alpha, capped at 1 per label so the realised mean is shown; one label per business per year "
              "in the same periods; share fired within a year, median days to alarm). The rate is in the monitor's unit, the mean period label, "
              "not the yearly per-business harm rate:", "",
              "| mean period label | " + " | ".join(f"{n:,} businesses" for n in FLEET_SIZES) + " |", "|---|" + "---|" * len(FLEET_SIZES)]
    for k in RATES:
        cells = []
        for n in FLEET_SIZES:
            v = out["power"][str(n)][str(k)]
            md = "" if v["median_days_to_alarm"] is None else f", {v['median_days_to_alarm']:.0f} days"
            cells.append(f"{v['share_fired_within_a_year']:.1%}{md}")
        tm = out["power"][str(FLEET_SIZES[0])][str(k)]["true_mean"]
        lines.append(f"| {k:g} x alpha ({tm:.2%}) | " + " | ".join(cells) + " |")
    Path("reports/monitor.json").write_text(json.dumps(out, indent=2) + "\n")
    Path("reports/monitor.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
