"""Two checks on the headline result, each certified and scored exactly like scripts/certify.py.

  point_forecast   the B0 point forecast (known commitments plus recent averages, no simulated paths,
                   no tracker) behind the same gates. Asks how much of the result needs the
                   probabilistic forecast at all.
  draw_takes_held  the 15th-of-month owner draw also takes money the guard holds
                   (engine.DRAW_SPARES_HELD = False). The default spares it, which assumes the guard
                   gates the owner's draw rule too. In this arm the guard knows the draw takes held
                   money: money held before a draw counts only until the draw (router.make_policy).

Same pools, seeds, fault nights, threshold grid, alpha and delta as certify.py. The guard that allows for the draw was
designed after the old guard certified nothing on the same calibration pool, so the draw arm is also
certified on a fresh calibration pool (seed 5400) as a confirmation. The plain rule's declines are the same
in both engines; its harm label is not, so the draw arm also scores the plain rule under its own engine.
Writes reports/sensitivity.npz (cache, gitignored), .json and .md.
"""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from cashgate.forecast import history, simulate
from cashgate.ltt import hb_upper_bound, learn_then_test, max_certifiable_risk
from cashgate.policysim import START, STOP, precompute, score, score_static
from cashgate.router import LAMBDAS, Precomputed
from cashgate.sim import engine
from cashgate.sim.engine import run, static_rule
from cashgate.sim.world import make_business

POOLS = {"calibration": ("A", 5100, 600), "test": ("A", 5200, 2000), "shift": ("B", 5300, 300),
         "confirm": ("A", 5400, 600)}  # fresh calibration pool, draw arm only
ARM_POOLS = {"point_forecast": ("calibration", "test", "shift"), "draw_takes_held": ("calibration", "test", "shift", "confirm")}
ALPHA, DELTA = 0.005, 0.1
ARMS = ("point_forecast", "draw_takes_held")


def point_precompute(b, seed: int) -> Precomputed:
    """B0 on the plain rule's path: one deterministic margin per night, zero tracker offset."""
    hist = history(b)
    ref = run(b, static_rule())
    rng = np.random.default_rng(seed)
    samples, base_op = {}, {}
    for d in range(START, STOP):
        if b.deposits[d - 1] <= 0:
            continue
        op0 = float(ref.operating_close[d - 1, 0])
        samples[d], base_op[d] = simulate(b, hist, d, op0, 0.0, 1, rng, baseline=True), op0
    return Precomputed(samples, base_op, {d: 0.0 for d in samples}, 0.1, hist.daily_out)


def one(args):
    arm, family, seed, i = args
    engine.DRAW_SPARES_HELD = arm != "draw_takes_held"
    b = make_business(np.random.default_rng([seed, i]), i, family)
    s = seed * 10_000 + i
    pre = point_precompute(b, s) if arm == "point_forecast" else precompute(b, s)
    on = score(b, pre, LAMBDAS, "on", seed=s)  # same fault nights as certify.py
    return {"loss": on.loss, "let": on.let_share, "ask": on.ask_rate, "decl": on.declines}


def plain_one(args):
    """The plain rule's harm under the owner draw arm's engine (declines do not depend on the switch)."""
    family, seed, i = args
    engine.DRAW_SPARES_HELD = False
    harm, decl = score_static(make_business(np.random.default_rng([seed, i]), i, family))
    return {"loss": harm, "decl": decl}


def simulate_pool(arm: str, name: str) -> dict[str, np.ndarray]:
    family, seed, n = POOLS[name]
    fn = plain_one if arm == "plain_draw" else one
    args = [(family, seed, i) for i in range(n)] if arm == "plain_draw" else [(arm, family, seed, i) for i in range(n)]
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as ex:
        rows = list(ex.map(fn, args, chunksize=4))
    return {k: np.array([r[k] for r in rows]) for k in rows[0]}


def main() -> int:
    cache = Path("reports/sensitivity.npz")
    wanted = {**ARM_POOLS, "plain_draw": ("test", "shift")}
    z = np.load(cache) if cache.exists() else None
    pools, fresh = {}, False
    for a, names in wanted.items():
        pools[a] = {}
        for p in names:
            got = {k.split("/")[2]: z[k] for k in z.files if k.startswith(f"{a}/{p}/")} if z is not None else {}
            if not got:
                got, fresh = simulate_pool(a, p), True
            pools[a][p] = got
    if fresh:
        np.savez_compressed(cache, **{f"{a}/{p}/{k}": v for a, d in pools.items() for p, e in d.items() for k, v in e.items()})
    static = json.loads(Path("reports/certify.json").read_text())
    shipped = next(r for r in static["results"] if r["alpha"] == ALPHA)
    out = {"alpha": ALPHA, "delta": DELTA, "arms": {}}
    for a in ARMS:
        cal = pools[a]["calibration"]
        res = learn_then_test(cal["loss"], LAMBDAS, ALPHA, DELTA, cost=-cal["let"].mean(axis=0))
        risk = cal["loss"].mean(axis=0)
        entry = {"lambda_hat": res.lambda_hat, "min_calibration_risk": float(risk.min()),
                 "max_certifiable_risk": max_certifiable_risk(len(cal["loss"]), ALPHA, DELTA)}

        def metrics(j):
            return {p: {"harm_rate": float(pools[a][p]["loss"][:, j].mean()),
                        "harm_rate_ucb95": hb_upper_bound(float(pools[a][p]["loss"][:, j].mean()), len(pools[a][p]["loss"]), 0.05),
                        "declines_per_business_year": float(pools[a][p]["decl"][:, j].mean()),
                        "share_businesses_with_a_decline": float((pools[a][p]["decl"][:, j] > 0).mean()),
                        "let_through_share": float(pools[a][p]["let"][:, j].mean()),
                        "ask_rate": float(pools[a][p]["ask"][:, j].mean())} for p in ("test", "shift")}
        if res.lambda_hat is not None:
            j = int(np.flatnonzero(LAMBDAS == res.lambda_hat)[0])
            entry["calibration_risk_at_lambda_hat"] = float(cal["loss"][:, j].mean())
            entry.update(metrics(j))
        # the same arm at the shipped guard's threshold, certified or not, for a like for like comparison
        entry["at_shipped_lambda"] = {"lambda": shipped["lambda_hat"],
                                      **metrics(int(np.flatnonzero(LAMBDAS == shipped["lambda_hat"])[0]))}
        if "confirm" in pools[a]:
            con = pools[a]["confirm"]
            rc = learn_then_test(con["loss"], LAMBDAS, ALPHA, DELTA, cost=-con["let"].mean(axis=0))
            entry["confirmation"] = {"pool": "family A, seed 5400, 600 businesses", "lambda_hat": rc.lambda_hat,
                                     "min_calibration_risk": float(con["loss"].mean(axis=0).min())}
            if rc.lambda_hat is not None:
                jc = int(np.flatnonzero(LAMBDAS == rc.lambda_hat)[0])
                entry["confirmation"]["calibration_risk_at_lambda_hat"] = float(con["loss"][:, jc].mean())
                entry["confirmation"].update(metrics(jc))
        if a == "draw_takes_held":
            entry["plain_rule"] = {p: {"harm_rate": float(pools["plain_draw"][p]["loss"].mean()),
                                       "declines_per_business_year": float(pools["plain_draw"][p]["decl"].mean())} for p in ("test", "shift")}
        out["arms"][a] = entry
    Path("reports/sensitivity.json").write_text(json.dumps(out, indent=2) + "\n")

    label = {"shipped": "shipped guard", "point_forecast": "point forecast, same gates",
             "draw_takes_held": "owner draw takes held money"}
    lines = []
    for p, title in (("test", "Held-out businesses (family A)"), ("shift", "Shifted population (family B)")):
        lines += ["", f"**{title}**, alpha {ALPHA}", "",
                  "| | plain rule | " + " | ".join(label[k] for k in ("shipped", *ARMS)) + " |", "|---|---|---|---|---|"]
        cells = {"shipped": {**shipped[p], "lambda_hat": shipped["lambda_hat"]}}
        for a in ARMS:
            e = out["arms"][a]
            cells[a] = {**e[p], "lambda_hat": e["lambda_hat"]} if e["lambda_hat"] is not None else None
        st = static[f"static_{p}"]

        def row(name, plain, f):
            return f"| {name} | {plain} | " + " | ".join(f(cells[k]) if cells[k] else "nothing certified" for k in ("shipped", *ARMS)) + " |"
        lines += [row("threshold (days of spending)", "n/a", lambda c: f"{c['lambda_hat']}"),
                  row("harm rate (95% upper bound)", f"{st['harm_rate']:.2%}", lambda c: f"{c['harm_rate']:.2%} ({c['harm_rate_ucb95']:.2%})"),
                  row("declines per business-year", f"{st['declines_per_business_year']:.2f}", lambda c: f"{c['declines_per_business_year']:.2f}"),
                  row("businesses with any decline", f"{st['share_businesses_with_a_decline']:.0%}", lambda c: f"{c['share_businesses_with_a_decline']:.1%}"),
                  row("share of split let through", "100%", lambda c: f"{c['let_through_share']:.1%}"),
                  row("nights the owner is asked", "0%", lambda c: f"{c['ask_rate']:.1%}")]
    for a in ARMS:
        e = out["arms"][a]
        sl = e["at_shipped_lambda"]
        lines += ["", f"{label[a]}: lowest calibration harm rate {e['min_calibration_risk']:.2%}, against {e['max_certifiable_risk']:.3%} needed to certify with "
                  f"{len(pools[a]['calibration']['loss'])} businesses. At the shipped threshold ({sl['lambda']}): declines per business-year "
                  f"{sl['test']['declines_per_business_year']:.2f} held out, {sl['shift']['declines_per_business_year']:.2f} shifted; harm rate "
                  f"{sl['test']['harm_rate']:.2%} held out; share let through {sl['test']['let_through_share']:.1%}; asked {sl['test']['ask_rate']:.1%}."]
    d = out["arms"]["draw_takes_held"]
    c = d["confirmation"]
    lines += ["", "In the owner draw arm the guard counts money held before a draw only until the draw.",
              "", f"Owner draw arm, plain rule under the same engine: harm rate {d['plain_rule']['test']['harm_rate']:.2%} held out, "
              f"{d['plain_rule']['shift']['harm_rate']:.2%} shifted (declines unchanged: {d['plain_rule']['test']['declines_per_business_year']:.2f}, "
              f"{d['plain_rule']['shift']['declines_per_business_year']:.2f}). The plain rule column above uses the default engine.",
              "", f"Owner draw arm, confirmation on a fresh calibration pool ({c['pool']}): "
              + (f"threshold {c['lambda_hat']}; held out harm rate {c['test']['harm_rate']:.2%} (95% upper bound {c['test']['harm_rate_ucb95']:.2%}), "
                 f"declines {c['test']['declines_per_business_year']:.2f}, share let through {c['test']['let_through_share']:.1%}, asked {c['test']['ask_rate']:.1%}."
                 if c["lambda_hat"] is not None else f"nothing certified (lowest calibration harm rate {c['min_calibration_risk']:.2%}).")]
    Path("reports/sensitivity.md").write_text("\n".join(lines[1:]) + "\n")
    print("\n".join(lines[1:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
