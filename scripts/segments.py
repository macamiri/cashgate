"""Segment thresholds: certify one lambda per segment instead of one for everyone.

Segments: restaurant or not, times cash buffer below or above the calibration median (4 in all).
Each segment runs Learn-then-Test at the same harm limit alpha with delta / 4, so by Bonferroni
the chance that any segment's certificate is wrong is at most delta. A segment that certifies
nothing falls back to the global lambda_hat. Reads reports/certify.npz; writes
reports/segments.json and reports/segments.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from cashgate.ltt import hb_pvalue, learn_then_test, max_certifiable_risk
from cashgate.router import LAMBDAS
from cashgate.sim.world import make_business

ALPHA = 0.005
EXPLORATORY_ALPHA = 0.02  # not pre-registered; shows the mechanism where segments are big enough
POOLS = {"calibration": ("A", 5100), "test": ("A", 5200), "shift": ("B", 5300)}


def load() -> dict:
    z = np.load("reports/certify.npz")
    pools = {p: {k.split("/", 1)[1]: z[k] for k in z.files if k.startswith(p + "/")} for p in POOLS}
    for p, (fam, seed) in POOLS.items():
        n = len(pools[p]["n"])
        pools[p]["restaurant"] = np.array([make_business(np.random.default_rng([seed, i]), i, fam).industry == "restaurant"
                                           for i in range(n)])
    return pools


def min_n(alpha: float, delta: float) -> int:
    """Smallest number of businesses at which a threshold with zero observed harm can certify."""
    n = 1
    while hb_pvalue(0.0, n, alpha) > delta:
        n += 1
    return n


def analyse(alpha: float, pools: dict, cert: dict) -> tuple[dict, list[str]]:
    ALPHA = alpha  # noqa: N806
    delta = cert["delta"]
    lam_global = next(r["lambda_hat"] for r in cert["results"] if r["alpha"] == ALPHA)
    cal = pools["calibration"]
    cut = float(np.median(cal["buffer"]))

    def segment(d):
        return d["restaurant"].astype(int) * 2 + (d["buffer"] >= cut).astype(int)

    names = {0: "other, thin buffer", 1: "other, thick buffer", 2: "restaurant, thin buffer", 3: "restaurant, thick buffer"}
    seg_cal = segment(cal)
    lam_seg, seg_rows = {}, []
    for s in range(4):
        m = seg_cal == s
        res = learn_then_test(cal["loss"][m], LAMBDAS, ALPHA, delta / 4, cost=-cal["let"][m].mean(axis=0))
        lam_seg[s] = res.lambda_hat if res.lambda_hat is not None else lam_global
        seg_rows.append({"segment": names[s], "n_calibration": int(m.sum()),
                         "max_certifiable_risk": max_certifiable_risk(int(m.sum()), ALPHA, delta / 4),
                         "lambda_hat": res.lambda_hat, "used": lam_seg[s], "fallback": res.lambda_hat is None})

    out = {"alpha": ALPHA, "delta": delta, "buffer_cut_days": cut, "global_lambda_hat": lam_global, "segments": seg_rows}
    jg = int(np.flatnonzero(LAMBDAS == lam_global)[0])
    for p in ("test", "shift"):
        d = pools[p]
        sg = segment(d)
        js = np.array([int(np.flatnonzero(LAMBDAS == lam_seg[s])[0]) for s in sg])
        idx = np.arange(len(sg))

        def summarize(j, mask=None):
            mask = np.ones(len(sg), bool) if mask is None else mask
            jj = j[mask] if np.ndim(j) else j
            ii = idx[mask]
            return {"n": int(mask.sum()),
                    "harm_rate": float(d["loss"][ii, jj].mean()),
                    "let_through_share": float(d["let"][ii, jj].mean()),
                    "ask_rate": float(d["ask"][ii, jj].mean()),
                    "declines_per_business_year": float(d["decl"][ii, jj].mean())}
        out[p] = {"global": summarize(jg), "segmented": summarize(js),
                  "by_segment": {names[s]: {"global": summarize(jg, sg == s), "segmented": summarize(js, sg == s)}
                                 for s in range(4)}}

    lines = [f"Segment thresholds at alpha {ALPHA:.1%}, delta {delta} split four ways; buffer cut {cut:.1f} days "
             f"(calibration median); global lambda_hat {lam_global}.", "",
             "| segment | calibration businesses | largest certifiable risk | lambda_hat |", "|---|---|---|---|"]
    for r in seg_rows:
        feas_txt = "infeasible" if r["max_certifiable_risk"] < 0 else f"{r['max_certifiable_risk']:.3%}"
        lines.append(f"| {r['segment']} | {r['n_calibration']} | {feas_txt} | "
                     f"{r['used']}{' (fallback)' if r['fallback'] else ''} |")
    for p in ("test", "shift"):
        g, s = out[p]["global"], out[p]["segmented"]
        lines += ["", f"**{p}**", "", "| | global threshold | segment thresholds |", "|---|---|---|",
                  f"| harm rate, average over businesses | {g['harm_rate']:.2%} | {s['harm_rate']:.2%} |",
                  f"| share of each split sent on time | {g['let_through_share']:.1%} | {s['let_through_share']:.1%} |",
                  f"| nights the owner is asked | {g['ask_rate']:.1%} | {s['ask_rate']:.1%} |",
                  f"| declined scheduled payments per business year | {g['declines_per_business_year']:.2f} | {s['declines_per_business_year']:.2f} |"]
    return out, lines


def main() -> int:
    cert = json.loads(Path("reports/certify.json").read_text())
    pools = load()
    pre, lines = analyse(ALPHA, pools, cert)
    expl, lines2 = analyse(EXPLORATORY_ALPHA, pools, cert)
    d = cert["delta"]
    feas = {f"{a}": {"min_n_delta": min_n(a, d), "min_n_delta_over_4": min_n(a, d / 4)} for a in (0.005, 0.01, 0.02)}
    big = {str(n): max_certifiable_risk(n, ALPHA, d) for n in (600, 5_000, 50_000)}
    # Illustration: if a provider saw this same calibration harm curve over n businesses, which
    # threshold would certify (fixed sequence, most cautious first), and what would it send on time?
    lam = cert["lambdas_days_of_spend"]
    risk, let_test = cert["curves"]["calibration"]["risk"], cert["curves"]["test"]["let"]
    scale = {}
    for n in (600, 5_000, 50_000):
        j = -1
        for k in range(len(lam)):
            if hb_pvalue(risk[k], n, ALPHA) > d:
                break
            j = k
        scale[str(n)] = {"lambda": lam[j] if j >= 0 else None, "test_let_through": let_test[j] if j >= 0 else None}
    out = {"preregistered": pre, "exploratory": expl, "min_businesses_to_certify": feas,
           "max_certifiable_risk_at_alpha_by_n": big, "same_curve_more_businesses": scale}
    Path("reports/segments.json").write_text(json.dumps(out, indent=2) + "\n")
    lines = ["## Pre-registered (alpha 0.5%)", ""] + lines + ["", "## Exploratory (alpha 2%, not pre-registered)", ""] + lines2
    lines += ["", "## How many businesses before anything can certify (zero observed harm)", "",
              "| harm limit | one threshold, delta | four segments, delta / 4 each |", "|---|---|---|"]
    lines += [f"| {float(a):.1%} | {v['min_n_delta']} | {v['min_n_delta_over_4']} |" for a, v in feas.items()]
    lines += ["", f"Largest calibration harm rate that still certifies at {ALPHA:.1%}: "
              + ", ".join(f"{int(n):,} businesses {r:.3%}" for n, r in big.items()) + "."]
    Path("reports/segments.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
