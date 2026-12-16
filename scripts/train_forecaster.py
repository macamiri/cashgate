"""Build the learned forecaster's training rows and check it on businesses held out from training.

Every firing night of every training business (seed 5000, family A, 400 businesses) gives one row:
features known at 02:00 and the realised 14-day margin under the let through route. 80% of
businesses fit the model, 20% (by business, never by night) are held out to compare it with the
simulation's raw 10% quantile. Settings are fixed in advance and not tuned on any pool used later.
The rows are cached as plain arrays in reports/train_rows.npz; every process refits the model from
them deterministically (cashgate.learned), so no serialized model is ever stored or loaded.
Writes reports/learned_forecaster.json.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")  # one thread per process; oversubscription stalls the fit

import json  # noqa: E402
import sys  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402

import numpy as np  # noqa: E402

from cashgate.learned import FEATURES, N_TRAIN, PARAMS, ROWS_PATH, SEED, TAU, fit, training_split  # noqa: E402
from cashgate.policysim import precompute  # noqa: E402
from cashgate.sim.world import make_business  # noqa: E402

FAMILY = "A"


def rows_for(i: int):
    b = make_business(np.random.default_rng([SEED, i]), i, FAMILY)
    got: list = []
    precompute(b, SEED * 10_000 + i, collect=got)
    return i, np.array([g[0] for g in got]), np.array([g[1] for g in got])


def pinball(y, q, tau=TAU) -> float:
    e = y - q
    return float(np.mean(np.maximum(tau * e, (tau - 1) * e)))


def main() -> int:
    if not ROWS_PATH.exists():
        with ProcessPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 2) - 2))) as ex:
            data = list(ex.map(rows_for, range(N_TRAIN), chunksize=4))
        ROWS_PATH.parent.mkdir(exist_ok=True)
        np.savez_compressed(ROWS_PATH, **{f"x{i}": x for i, x, _ in data}, **{f"y{i}": y for i, _, y in data})
    xtr, ytr, xte_list, yte_list, _ = training_split()
    model = fit(xtr, ytr)
    xte, yte = np.vstack(xte_list), np.concatenate(yte_list)
    q_learned = model.predict(xte)
    q_sim = xte[:, FEATURES.index("sim_q10")]
    starts = np.cumsum([0] + [len(y) for y in yte_list])[:-1]

    def per_business(q):
        return [float(np.mean(y < q[s:s + len(y)])) for s, y in zip(starts, yte_list)]

    def summary(q):
        return {"miss_rate": float(np.mean(yte < q)), "pinball": pinball(yte, q),
                "miss_rate_p10_p90_across_businesses": np.quantile(per_business(q), [0.1, 0.9]).tolist(),
                "median_gap_to_median_margin": float(np.median(xte[:, FEATURES.index("sim_q50")] - q))}

    out = {"seed": SEED, "businesses": N_TRAIN, "held_out_businesses": len(yte_list), "train_rows": int(len(ytr)),
           "held_out_rows": int(len(yte)), "tau": TAU, "params": PARAMS, "features": FEATURES,
           "held_out": {"learned": summary(q_learned), "simulation_q10": summary(q_sim)}}
    with open("reports/learned_forecaster.json", "w") as f:
        f.write(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["held_out"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
