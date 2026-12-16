"""Paired comparison of the two forecasters on the same businesses, each at its own certified
threshold for the main harm limit. Differences are learned minus simulation, per business, with
percentile bootstrap intervals over businesses (4,000 resamples).

The criterion was fixed before the learned model was certified (more of each split on time or
fewer nights asked, with harm still within the limit). The test used to judge it, these paired
intervals, was chosen after the point estimates were seen. Two endpoints are judged, so each uses
a 97.5% interval (Bonferroni). Harm "within the limit" means the learned forecaster's held out
harm rate is at most alpha, as stated in advance. Intervals are conditional on the one
calibration draw behind each certified threshold. Writes reports/learned_vs_sim.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ALPHA = 0.005


def lam_index(report: str) -> int:
    c = json.loads(Path(f"reports/{report}.json").read_text())
    lam = next(r["lambda_hat"] for r in c["results"] if r["alpha"] == ALPHA)
    return c["lambdas_days_of_spend"].index(lam)


def main() -> int:
    a, b = np.load("reports/certify.npz"), np.load("reports/certify_learned.npz")
    ja, jb = lam_index("certify"), lam_index("certify_learned")
    rng = np.random.default_rng(0)
    out = {"alpha": ALPHA, "resamples": 4000}
    for pool in ("test", "shift"):
        out[pool] = {}
        for key in ("ask", "let", "decl", "loss"):
            d = b[f"{pool}/{key}"][:, jb] - a[f"{pool}/{key}"][:, ja]
            idx = rng.integers(0, len(d), (4000, len(d)))
            means = d[idx].mean(axis=1)
            lo, hi = np.quantile(means, [0.025, 0.975])
            lo2, hi2 = np.quantile(means, [0.0125, 0.9875])
            out[pool][key] = {"mean_diff": float(d.mean()), "ci95": [float(lo), float(hi)],
                              "ci975": [float(lo2), float(hi2)], "excludes_zero_975": bool(lo2 > 0 or hi2 < 0)}
        out[pool]["asks_per_business_year_diff"] = out[pool]["ask"]["mean_diff"] * float(np.mean(a[f"{pool}/n"]))
    t = out["test"]
    learned = json.loads(Path("reports/certify_learned.json").read_text())
    harm = next(r for r in learned["results"] if r["alpha"] == ALPHA)["test"]["harm_rate"]
    out["learned_test_harm_rate"] = harm
    out["test_chosen_after_point_estimates"] = True
    out["criterion_met"] = bool(harm <= ALPHA and (t["ask"]["ci975"][1] < 0 or t["let"]["ci975"][0] > 0))
    Path("reports/learned_vs_sim.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
