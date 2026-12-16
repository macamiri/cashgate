"""A learned forecaster across businesses, behind the same gates.

The per-business simulation (forecast.simulate) sees one business's own history. This model is
trained once on many businesses and predicts the tau-quantile of the 14-day margin under the let
through route directly, using the simulation's own quantiles as inputs (stacking) plus features of
the business and the night. It is meant to help most where a business's history is thin.

Only the let through route is modelled. The other routes are exact shifts of it: holding back c
cents raises the operating balance and the amount owed by c, the owner draw depends only on their
difference, so every balance in the window, and the margin, rises by c (router.py, proofs section 3).

The guarantees do not depend on this model. The quantile tracker corrects whatever bound it is
given, and Learn-then-Test certifies whatever policy the bound produces. A better model can only
change the cost of safety: how much goes through on time and how often the owner is asked.
Trained on its own pool of businesses (seed 5000), never on the calibration, test or shift pools.
"""

from __future__ import annotations

import os

# The nightly batch runs one business per process. One OpenMP thread each keeps the model from
# oversubscribing the machine (measured: a fit with default threads stalled under load).
os.environ.setdefault("OMP_NUM_THREADS", "1")

from pathlib import Path

import numpy as np

from .forecast import H, LOOKBACK, History, detect_schedule
from .sim.world import Business

TAU = 0.1
QS = (0.05, 0.1, 0.25, 0.5)
ROWS_PATH = Path("reports/train_rows.npz")   # plain arrays only; loaded with allow_pickle=False
SEED, N_TRAIN = 5000, 400
PARAMS = dict(loss="quantile", quantile=TAU, max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
              min_samples_leaf=50, l2_regularization=1.0, random_state=0)
FEATURES = ["margin_now", "split_tonight", "bills_14", "bills_7", "open_invoices", "old_invoices",
            "card_in_14", "card_out_14", "card_in_cv", "days_to_draw", "weekday", "restaurant",
            "buffer_days", "split_share", "invoice_share_56"] + [f"sim_q{int(q * 100):02d}" for q in QS]


def features(b: Business, hist: History, d: int, op0: float, sim_route1: np.ndarray) -> np.ndarray:
    """Everything here is known at 02:00 on day d. Money is in days of typical spending."""
    u = hist.daily_out
    lo = max(0, d - LOOKBACK)
    sched = detect_schedule(hist, d)
    open_inv = [(iss, amt) for _, iss, pay, amt in b.invoices if iss <= d - 1 < pay]
    cd = hist.card_dep[lo:d]
    fitted = [hist.card_dep[max(0, d + h - 28):d][((d + h) - np.arange(max(0, d + h - 28), d)) % 7 == 0].mean()
              if d > 7 else 0.0 for h in range(H)]
    inv_56 = sum(a for _, iss, pay, a in b.invoices if lo <= pay < d)
    dep_56 = float(b.deposits[lo:d].sum()) or 1.0
    return np.array([
        (op0 - b.floor) / u,
        b.split_share * float(b.deposits[d - 1]) / u,
        sched.sum() / u,
        sched[:7].sum() / u,
        sum(a for _, a in open_inv) / u,
        sum(a for iss, a in open_inv if d - 1 - iss > 30) / u,
        float(np.sum(fitted)) / u,
        float(hist.card_spend[lo:d].mean()) * H / u,
        float(cd.std() / cd.mean()) if cd.mean() > 0 else 0.0,
        float((15 - d % 30) % 30),
        float(d % 7),
        float(b.industry == "restaurant"),
        b.buffer_days,
        b.split_share,
        inv_56 / dep_56,
        *np.quantile(sim_route1, QS),
    ])


def route_shifts(b: Business, hist: History, d: int) -> np.ndarray:
    """Exact margin change of each route relative to letting the split through, in days of spending."""
    gross = b.split_share * float(b.deposits[d - 1])
    return np.array([0.0, 0.5, 1.0]) * gross / hist.daily_out


class LearnedForecaster:
    def __init__(self, model):
        self.model = model

    def bound_samples(self, x: np.ndarray, shifts: np.ndarray) -> np.ndarray:
        """(3, 1) array: the predicted tau-quantile of the margin per route. The router takes the
        tau-quantile of this degenerate sample, which is the prediction itself."""
        q = float(self.model.predict(x[None, :])[0])
        return (q + shifts)[:, None]

    @staticmethod
    def load(path: Path = ROWS_PATH) -> "LearnedForecaster":
        """Refit from the cached training rows. The fit is deterministic (fixed seed and split), so
        every process gets the same model, and no serialized model object is ever loaded."""
        xtr, ytr, _, _, _ = training_split(path)
        return LearnedForecaster(fit(xtr, ytr))


def training_split(path: Path = ROWS_PATH):
    """80% of training businesses fit the model; 20%, chosen by business, are held out."""
    z = np.load(path, allow_pickle=False)
    held = set(np.random.default_rng(SEED).choice(N_TRAIN, size=N_TRAIN // 5, replace=False).tolist())
    tr = [i for i in range(N_TRAIN) if i not in held]
    te = [i for i in range(N_TRAIN) if i in held]
    xtr = np.vstack([z[f"x{i}"] for i in tr])
    ytr = np.concatenate([z[f"y{i}"] for i in tr])
    return xtr, ytr, [z[f"x{i}"] for i in te], [z[f"y{i}"] for i in te], te


def fit(x: np.ndarray, y: np.ndarray):
    from sklearn.ensemble import HistGradientBoostingRegressor
    return HistGradientBoostingRegressor(**PARAMS).fit(x, y)
