"""Run the guard over one simulated business for a grid of thresholds and score every decision."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .conformal import DelayedQuantileTracker
from .forecast import H, history, realized, simulate
from .learned import features, route_shifts
from .router import DecisionLog, Precomputed, make_policy
from .sim import engine as _engine
from .sim.engine import Run, copy_state, debits_by_day, run, static_rule
from .sim.world import DAYS, Business

START = 365            # year two: decisions are scored here
STOP = DAYS - H        # leave room for the 14-day outcome window
FAULT_RATE = 0.02      # assumed share of nights with a data fault in the feed
G1_RECALL = 0.977      # assumed: the fault suite's overall recall when this stand in was written; duplicate
                       # imports alone are now caught every time (reports/fault_suite.json, f02), so this is conservative


def precompute(b: Business, seed: int, n_paths: int = 200, alpha: float = 0.1, eta: float = 0.1,
               learned=None, collect: list | None = None) -> Precomputed:
    """Forecasts for every firing night on the reference (plain rule) path, with the tracker's
    offset. `learned`: a LearnedForecaster whose prediction replaces the simulated quantile.
    `collect`: if given, (features, realised margin) pairs are appended for training."""
    hist = history(b)
    ref = run(b, static_rule())
    rng = np.random.default_rng(seed)
    qt = DelayedQuantileTracker(alpha, eta, delay=H)
    samples, base_op, offset, split = {}, {}, {}, {}
    for d in range(START - 120, STOP):  # the tracker warms up on the last 120 days of year one
        if b.deposits[d - 1] <= 0:
            continue
        op0 = float(ref.operating_close[d - 1, 0])
        before, after = simulate(b, hist, d, op0, 0.0, n_paths, rng, parts=True)
        s = np.minimum(before, after)
        y = realized(b, hist, d, op0, 0.0)[0]
        if learned is not None or collect is not None:
            x = features(b, hist, d, op0, s[0])
            if collect is not None:
                collect.append((x, y, d))
            if learned is not None:
                s = learned.bound_samples(x, route_shifts(b, hist, d))
        if d >= START:
            samples[d], base_op[d], offset[d] = s, op0, qt.q
            if learned is not None and not _engine.DRAW_SPARES_HELD:
                raise ValueError("the draw-aware guard needs the simulated forecast's before/after parts")
            if learned is None and np.isfinite(after).any():
                split[d] = (before, after)
        qt.step(int(y < qt.bound(s[0])))
    return Precomputed(samples, base_op, offset, alpha, hist.daily_out, split)


def data_faults(b: Business, seed: int, recall: float = G1_RECALL) -> tuple[dict, dict, dict]:
    """Nights with a duplicated deposit import. Returns (caught, missed_shift, all_shift)."""
    rng = np.random.default_rng(seed)
    caught, missed, every = {}, {}, {}
    for d in range(START, STOP):
        if rng.random() < FAULT_RATE:
            dup = float(b.deposits[d - 1])
            every[d] = dup
            if rng.random() < recall:
                caught[d] = True
            else:
                missed[d] = dup
    return caught, missed, every


def replay_harm(b: Business, r: Run, days: list[int], actions: dict[int, tuple[np.ndarray, np.ndarray]],
                moved: np.ndarray, debits: list[list] | None = None) -> np.ndarray:
    """Exact one-step harm label, per decision night and variant. Returns (len(days), K) bool.

    Night d (on which variant j moved moved[i, j] > 0 cents) is harmful if a scheduled debit is
    declined on some day of [d, d + H) in the actual run, and, with t the first such day, the
    counterfactual run has no declined scheduled debit on day t. The counterfactual starts from the
    actual state at the start of day d (r.snaps[d]), moves nothing that night, and repeats every
    later policy output (let fraction and requested sweep, from `actions`; the plain rule on days
    without one); the engine applies its own caps, borrow-backs and draws. docs/proofs.md section 3.
    """
    debits = debits if debits is not None else debits_by_day(b)
    K = moved.shape[1]
    harm = np.zeros((len(days), K), dtype=bool)
    for i, d in enumerate(days):
        need = moved[i] > 0
        if not need.any():
            continue
        window = r.declines[d:d + H] > 0                          # (<=H, K)
        first = np.where(window.any(axis=0), window.argmax(axis=0), -1)
        need &= first >= 0
        if not need.any():
            continue
        t = d + first

        def policy(day, gross, state, d=d):
            if day == d:
                return np.zeros(K), np.zeros(K)
            return actions.get(day, (np.ones(K), np.zeros(K)))

        cf = run(b, policy, k=K, init=copy_state(r.snaps[d]), start=d, stop=int(t[need].max()) + 1, debits=debits)
        cols = np.flatnonzero(need)
        harm[i, cols] = cf.declines[t[cols], cols] == 0
    return harm


@dataclass
class Scored:
    loss: np.ndarray          # (K,) harmful transfers / nights the guard moved money on its own
    let_share: np.ndarray     # (K,) mean share of the split let through
    ask_rate: np.ndarray      # (K,) share of decisions that asked the owner
    owed_days: np.ndarray     # (K,) mean catch-up owed, in days of spending
    declines: np.ndarray      # (K,) declined scheduled debits in the scored period
    n: int
    days: np.ndarray | None = None       # (n,) decision nights
    harm: np.ndarray | None = None       # (n, K) harm label per night and variant
    moved: np.ndarray | None = None      # (n, K) whether the guard moved money that night


def score(b: Business, pre: Precomputed, lambdas: np.ndarray, gate: str = "on", seed: int = 0,
          sweep: bool = True, switch_day: int | None = None, fallback: np.ndarray | None = None) -> Scored:
    """gate: 'on' (G1 catches faults at its measured recall), 'off' (the guard trusts bad data),
    'clean' (no data faults at all)."""
    caught, missed, every = data_faults(b, seed)
    if gate == "on":
        closed, shift = caught, missed
    elif gate == "off":
        closed, shift = {}, every
    else:
        closed, shift = {}, {}
    log = DecisionLog()
    K = len(lambdas)
    pol = make_policy(pre, lambdas, gate_closed=closed, observed_shift=shift, sweep=sweep, log=log,
                      switch_day=switch_day, fallback=fallback)
    debits = debits_by_day(b)
    r = run(b, pol, k=K, snap=set(pre.samples), debits=debits)
    moved = np.array([np.nan_to_num(r.let_fraction[d]) * r.gross_split[d] + r.sweeps[d] for d in log.days])
    actions = {d: (f, s) for d, f, s in zip(log.days, log.route, log.sweep)}
    harms = replay_harm(b, r, log.days, actions, moved, debits)
    lets, asks = np.array(log.route), np.array(log.asked)
    moved_any = moved > 0
    acts = moved_any.sum(axis=0)
    loss = np.where(acts > 0, (harms & moved_any).sum(axis=0) / np.maximum(acts, 1), 0.0)
    period = slice(START, STOP)
    return Scored(loss, lets.mean(axis=0), asks.mean(axis=0),
                  r.owed[period].mean(axis=0) / pre.daily_out, r.declines[period].sum(axis=0), len(harms),
                  np.array(log.days), harms, moved_any)


def score_static(b: Business) -> tuple[float, int]:
    """Harm rate and declines of the plain static rule (no guard), on the same definition."""
    days = [d for d in range(START, STOP) if b.deposits[d - 1] > 0]
    debits = debits_by_day(b)
    r = run(b, static_rule(), snap=set(days), debits=debits)
    moved = np.array([[np.nan_to_num(r.let_fraction[d, 0]) * r.gross_split[d]] for d in days])  # as in score
    h = replay_harm(b, r, days, {}, moved, debits)[:, 0]
    acts = moved[:, 0] > 0
    return float((h & acts).sum() / acts.sum()) if acts.any() else 0.0, int(r.declines[START:STOP].sum())
