"""Certify the guard's threshold with Learn-then-Test and test it on held-out businesses.

Pools (all simulated, seeded):
  calibration  600 family-A businesses   -> Learn-then-Test picks lambda_hat
  test        2000 family-A businesses   -> same population, fresh draw (sized before running so the
                                            95% upper bound can fall below 0.5% if harm is rare)
  shift        300 family-B businesses   -> heavier tails, a revenue shock, lumpier vendors
For every business and every lambda on the grid the guard runs a simulated year; each decision is
scored by its exact one-step harm label (policysim.replay_harm, docs/proofs.md section 3), computed by
replaying the rule engine with that night's move undone. tests/test_harm.py checks it two ways.
Writes reports/certify.npz (per-business results), reports/certify.json and reports/certify.md.
"""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from cashgate.ltt import hb_upper_bound, learn_then_test, max_certifiable_risk
from cashgate.policysim import precompute, score, score_static
from cashgate.router import LAMBDAS
from cashgate.sim.world import make_business

POOLS = {"calibration": ("A", 5100, 600), "test": ("A", 5200, 2000), "shift": ("B", 5300, 300)}
SEEN_BEFORE = 400  # test businesses 0..399 were looked at before the pool was enlarged to 2,000
ALPHAS = (0.005, 0.01, 0.02)
DELTA = 0.1


_LEARNED = None


def learned_model():
    global _LEARNED
    if _LEARNED is None:
        from cashgate.learned import LearnedForecaster
        _LEARNED = LearnedForecaster.load()
    return _LEARNED


def one(args):
    family, seed, i, learned = args
    b = make_business(np.random.default_rng([seed, i]), i, family)
    pre = precompute(b, seed * 10_000 + i, learned=learned_model() if learned else None)
    on = score(b, pre, LAMBDAS, "on", seed=seed * 10_000 + i)  # fault nights differ across pools
    off = score(b, pre, LAMBDAS, "off", seed=seed * 10_000 + i)
    sh, sd = score_static(b)
    return {"loss": on.loss, "let": on.let_share, "ask": on.ask_rate, "owed": on.owed_days,
            "decl": on.declines, "loss_off": off.loss, "decl_off": off.declines,
            "static_harm": sh, "static_decl": sd, "buffer": b.buffer_days, "n": on.n}


def simulate_pool(name: str, learned: bool) -> dict[str, np.ndarray]:
    family, seed, n = POOLS[name]
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as ex:
        rows = list(ex.map(one, [(family, seed, i, learned) for i in range(n)], chunksize=4))
    return {k: np.array([r[k] for r in rows]) for k in rows[0]}


def ucb(x: np.ndarray, delta: float = 0.05) -> float:
    """95% Hoeffding-Bentkus upper confidence bound on the mean of per-business losses in [0,1]."""
    return hb_upper_bound(float(x.mean()), len(x), delta)


def main() -> int:
    learned = "--learned" in sys.argv  # the cross-business model instead of the per-business simulation
    tag = "certify_learned" if learned else "certify"
    Path("reports").mkdir(exist_ok=True)
    cache = Path(f"reports/{tag}.npz")
    if cache.exists():
        z = np.load(cache)
        pools = {p: {k.split("/", 1)[1]: z[k] for k in z.files if k.startswith(p + "/")} for p in POOLS}
    else:
        pools = {p: simulate_pool(p, learned) for p in POOLS}
        np.savez_compressed(cache, **{f"{p}/{k}": v for p, d in pools.items() for k, v in d.items()})

    cal = pools["calibration"]
    out = {"lambdas_days_of_spend": LAMBDAS.tolist(), "delta": DELTA, "pools": {p: int(len(d["n"])) for p, d in pools.items()},
           "results": []}
    lines = ["| | static rule | " + " | ".join(f"guard, alpha {a}" for a in ALPHAS) + " |", "|---|---|" + "---|" * len(ALPHAS)]
    cols = {}
    for alpha in ALPHAS:
        # cost of safety: prefer the certified lambda that lets the most through on calibration
        res = learn_then_test(cal["loss"], LAMBDAS, alpha, DELTA, cost=-cal["let"].mean(axis=0))
        j = int(np.flatnonzero(LAMBDAS == res.lambda_hat)[0]) if res.lambda_hat is not None else None
        entry = {"alpha": alpha, "lambda_hat": res.lambda_hat,
                 "max_certifiable_empirical_risk": max_certifiable_risk(len(cal["n"]), alpha, DELTA),
                 "calibration_risk_at_lambda_hat": float(cal["loss"][:, j].mean()) if j is not None else None}
        for p in ("test", "shift"):
            d = pools[p]
            entry[p] = {
                "harm_rate": float(d["loss"][:, j].mean()), "harm_rate_ucb95": ucb(d["loss"][:, j]),
                "within_alpha": bool(d["loss"][:, j].mean() <= alpha),
                "declines_per_business_year": float(d["decl"][:, j].mean()),
                "share_businesses_with_a_decline": float((d["decl"][:, j] > 0).mean()),
                "let_through_share": float(d["let"][:, j].mean()),
                "ask_rate": float(d["ask"][:, j].mean()),
                "owed_days_mean": float(d["owed"][:, j].mean()),
                "g1_off_harm_rate": float(d["loss_off"][:, j].mean()),
                "g1_off_declines_per_business_year": float(d["decl_off"][:, j].mean()),
            }
            if p == "test":
                # two looks at the test pool: Bonferroni over both, and the businesses never looked at before
                fresh = d["loss"][SEEN_BEFORE:, j]
                entry[p].update({"harm_rate_ucb975": ucb(d["loss"][:, j], 0.025),
                                 "unseen": {"businesses": int(len(fresh)), "harm_rate": float(fresh.mean()),
                                            "harm_rate_ucb95": ucb(fresh)}})
        out["results"].append(entry)
        cols[alpha] = entry
    for p in ("test", "shift"):
        d = pools[p]
        out[f"static_{p}"] = {"harm_rate": float(d["static_harm"].mean()),
                              "declines_per_business_year": float(d["static_decl"].mean()),
                              "share_businesses_with_a_decline": float((d["static_decl"] > 0).mean())}
    out["curves"] = {p: {"risk": pools[p]["loss"].mean(axis=0).tolist(), "let": pools[p]["let"].mean(axis=0).tolist(),
                         "ask": pools[p]["ask"].mean(axis=0).tolist(), "declines": pools[p]["decl"].mean(axis=0).tolist()}
                     for p in POOLS}
    out["forecaster"] = "learned" if learned else "simulation"
    Path(f"reports/{tag}.json").write_text(json.dumps(out, indent=2) + "\n")

    def row(label, fn_static, fn_guard):
        return f"| {label} | {fn_static} | " + " | ".join(fn_guard(cols[a]) for a in ALPHAS) + " |"
    for p, title in (("test", "Held-out businesses, same population (family A)"), ("shift", "Shifted population (family B)")):
        s = out[f"static_{p}"]
        lines += ["", f"**{title}**", "", "| | static rule | " + " | ".join(f"guard, alpha {a}" for a in ALPHAS) + " |", "|---|---|" + "---|" * len(ALPHAS),
                  row("lambda_hat (days of spending)", "n/a", lambda e: f"{e['lambda_hat']}"),
                  row("harm rate, average over businesses", f"{s['harm_rate']:.2%}", lambda e: f"{e[p]['harm_rate']:.2%} (UCB {e[p]['harm_rate_ucb95']:.2%})"),
                  row("declined scheduled payments per business-year", f"{s['declines_per_business_year']:.2f}", lambda e: f"{e[p]['declines_per_business_year']:.2f}"),
                  row("businesses with any decline", f"{s['share_businesses_with_a_decline']:.0%}", lambda e: f"{e[p]['share_businesses_with_a_decline']:.0%}"),
                  row("share of split let through", "100%", lambda e: f"{e[p]['let_through_share']:.0%}"),
                  row("nights the owner is asked", "0%", lambda e: f"{e[p]['ask_rate']:.1%}"),
                  row("catch-up owed (days of spending, mean)", "0", lambda e: f"{e[p]['owed_days_mean']:.1f}"),
                  row("G1 switched off: declines per business-year", "n/a", lambda e: f"{e[p]['g1_off_declines_per_business_year']:.2f}")]
    m = cols[ALPHAS[0]]["test"]
    if "unseen" in m:
        lines += ["", f"Held out, alpha {ALPHAS[0]}: the first {SEEN_BEFORE} test businesses were looked at before the pool was enlarged. "
                  f"Counting both looks, the 97.5% upper bound on all {out['pools']['test']} is {m['harm_rate_ucb975']:.2%}; on the "
                  f"{m['unseen']['businesses']} never looked at before, harm {m['unseen']['harm_rate']:.3%} (95% upper bound {m['unseen']['harm_rate_ucb95']:.2%})."]
    lines = lines[2:]
    Path(f"reports/{tag}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
