"""Dry run of Learn-then-Test on the toy world.

Answers two questions before anything else is built:
  1. Does a non-trivial certified lambda exist, with a let-through share above zero?
  2. Is the guarantee real? Across many independent calibration draws, the share of draws
     whose chosen lambda has true risk above alpha must be at most delta.
Writes reports/ltt_toy.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from cashgate.ltt import learn_then_test, max_certifiable_risk
from cashgate.toy import business_losses, sample_businesses, true_risk_curve

N_CAL = 600
DELTA = 0.1
REPEATS = 1000
LAMBDAS = np.round(np.linspace(4.0, -1.0, 101), 3)  # most conservative first


def run(alpha: float, seed: int = 7) -> dict:
    true_risk, true_share = true_risk_curve(LAMBDAS)
    oracle = LAMBDAS[np.flatnonzero(true_risk <= alpha)[-1]]  # most permissive lambda with true risk <= alpha
    rng = np.random.default_rng(seed)
    chosen, violated, shares, none_certified = [], 0, [], 0
    naive_violated = 0
    for _ in range(REPEATS):
        loss, _ = business_losses(sample_businesses(rng, N_CAL), LAMBDAS)
        # Negative control: the naive rule "most permissive lambda whose empirical risk is <= alpha"
        # has no finite-sample guarantee. The harness must show it breaking.
        naive_ok = np.flatnonzero(loss.mean(axis=0) <= alpha)
        if len(naive_ok):
            naive_violated += int(true_risk[naive_ok[-1]] > alpha)
        res = learn_then_test(loss, LAMBDAS, alpha=alpha, delta=DELTA)
        if res.lambda_hat is None:
            none_certified += 1
            continue
        j = int(np.flatnonzero(LAMBDAS == res.lambda_hat)[0])
        chosen.append(res.lambda_hat)
        shares.append(true_share[j])
        violated += int(true_risk[j] > alpha)
    return {
        "alpha": alpha,
        "delta": DELTA,
        "n_calibration_businesses": N_CAL,
        "repeats": REPEATS,
        "max_certifiable_empirical_risk": max_certifiable_risk(N_CAL, alpha, DELTA),
        "oracle_lambda": float(oracle),
        "oracle_let_through_share": float(true_share[LAMBDAS == oracle][0]),
        "draws_with_nothing_certified": none_certified,
        "median_lambda_hat": float(np.median(chosen)) if chosen else None,
        "median_let_through_share": float(np.median(shares)) if shares else None,
        "violation_rate": violated / REPEATS,
        "violation_rate_ok": violated / REPEATS <= DELTA,
        "naive_control_violation_rate": naive_violated / REPEATS,
        "naive_control_breaks": naive_violated / REPEATS > DELTA,
    }


def main() -> int:
    out = {"results": [run(a) for a in (0.02, 0.05)]}
    Path("reports").mkdir(exist_ok=True)
    Path("reports/ltt_toy.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    ok = all(
        r["violation_rate_ok"] and r["median_let_through_share"] and r["naive_control_breaks"]
        for r in out["results"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
