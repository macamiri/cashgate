"""The guard: decide, at each split, how much to let through, using all three gates.

Routes, in order of preference: let the whole split through, let half through, defer it all.
A route is allowed when its conformal lower bound on the 14-day margin (in days of spending)
is at least lambda. If none is allowed, the guard defers everything and asks the owner.
If G1 failed that night, the guard pauses the split and asks the owner without forecasting.
Deferred money is owed to the targets; the guard sweeps the catch-up when the bound allows.

Speed-up used by the simulation: deferring an amount c raises both the operating balance and the
amount owed by c, so the owner draw is unchanged and every simulated margin shifts by c. One set
of forecast paths per night therefore serves every threshold, each variant adding its own shift.
The shift is exact while (operating - reference operating) equals the amount owed; declines,
borrow-backs and rounding can break that, so the decision rule is an approximation. The harm labels do not use this
shortcut; they come from replaying each variant's own run (policysim.replay_harm).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .forecast import H
from .sim import engine as _engine

LAMBDAS = np.round(np.arange(6.0, -30.0001, -0.5), 2)  # days of spending, most cautious first


@dataclass
class Precomputed:
    """Forecast samples per firing day, from the reference (static-rule) path."""
    samples: dict[int, np.ndarray]   # day -> (3 routes, P) margins in days of spending
    base_op: dict[int, float]        # day -> operating balance at 02:00 on the reference path
    offset: dict[int, float]         # day -> quantile-tracker offset q_t (identical across variants)
    alpha: float
    daily_out: float
    split: dict[int, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    # day -> (lowest margin up to the owner draw, lowest after it), each (3 routes, P), on nights
    # with a draw in the window; used only when the draw also takes held money


@dataclass
class DecisionLog:
    route: list = field(default_factory=list)    # per firing day: (K,) let fraction
    asked: list = field(default_factory=list)    # per firing day: (K,) bool
    sweep: list = field(default_factory=list)    # per firing day: (K,) catch-up sweep requested, cents
    days: list = field(default_factory=list)


def draw_bound(before: np.ndarray, after: np.ndarray, c: np.ndarray, alpha: float) -> np.ndarray:
    """The alpha quantile, over simulated paths, of the lower bound min(before + c, after + min(c, 0)) on the
    margin when c (per shift value) is added to operating and the owner draw can take held money.
    before/after: each path's lowest margins up to and including the draw day and after it."""
    c = np.asarray(c, dtype=float)
    v = np.minimum(before[None, :] + c[:, None], after[None, :] + np.minimum(c, 0)[:, None])
    return np.quantile(v, alpha, axis=1, method="inverted_cdf")


def make_policy(pre: Precomputed, lambdas: np.ndarray, gate_closed: dict[int, bool] | None = None,
                observed_shift: dict[int, float] | None = None, sweep: bool = True,
                log: DecisionLog | None = None, switch_day: int | None = None,
                fallback: np.ndarray | None = None):
    """Build an engine policy for K = len(lambdas) variants.

    gate_closed: days on which G1 failed (the guard pauses and asks).
    switch_day / fallback: from this day on, use the fallback thresholds (the online monitor fired).
    observed_shift: days on which bad data inflated the balance the guard saw (cents); used for
        the ablation where G1 is switched off and the guard trusts corrupted data.
    """
    K = len(lambdas)
    gate_closed = gate_closed or {}
    observed_shift = observed_shift or {}

    base_lambdas = lambdas

    def policy(day, gross, state):
        lambdas = fallback if (switch_day is not None and day >= switch_day) else base_lambdas
        frac = np.zeros(K)
        swp = np.zeros(K)
        asked = np.zeros(K, dtype=bool)
        if day not in pre.samples:
            return np.ones(K), swp            # outside the scored year the plain rule runs
        if gate_closed.get(day, False):
            asked[:] = True                   # G1 failed: pause the split and ask the owner
            if log is not None:
                log.route.append(frac.copy()); log.asked.append(asked); log.sweep.append(swp.copy()); log.days.append(day)
            return frac, swp
        s = pre.samples[day]
        q = pre.offset[day]
        lb = np.array([float(np.quantile(s[r], pre.alpha, method="inverted_cdf")) - q for r in range(3)])
        shift = (state.operating - pre.base_op[day] + observed_shift.get(day, 0.0)) / pre.daily_out
        drawn_away = not _engine.DRAW_SPARES_HELD and day in pre.split
        if drawn_away:
            # The draw also takes held money, so a positive shift c survives only until the draw:
            # afterwards the balance is min(reference + c, cap), at least the reference when c >= 0
            # and at least reference + c when c < 0 (a draw can take held money while the amount
            # owed stays, so later sweeps can leave operating below the reference path). So the
            # margin is at least min(before + c, after + min(c, 0)) on every path.
            before, after = pre.split[day]

            def bound(r, c):
                return draw_bound(before[r], after[r], c, pre.alpha) - q
            lbk = np.array([bound(r, shift) for r in range(3)])
        else:
            lbk = lb[:, None] + shift[None, :]
        for r, f in enumerate((1.0, 0.5, 0.0)):
            ok = (lbk[r] >= lambdas) & (frac == 0) & ~asked
            if f > 0:
                frac[ok] = f
            else:
                asked |= ~ok & (frac == 0)
                # route "defer all" passes: frac stays 0, nothing asked
        if sweep:
            # Sweep as much of the owed catch-up as keeps the bound at or above lambda. A sweep of
            # x cents lowers every simulated margin by exactly x (same shift argument).
            room = (lb[0] + shift - lambdas) * pre.daily_out
            swp = np.where(frac == 1.0, np.clip(room, 0, state.owed), 0.0)
            if drawn_away:
                # Sweep only if the bound still holds after the full sweep; otherwise sweep nothing.
                # Safe but conservative: a smaller sweep might still have passed.
                keep = bound(0, shift - swp / pre.daily_out) >= lambdas
                swp = np.where(keep, swp, 0.0)
        if log is not None:
            log.route.append(frac.copy()); log.asked.append(asked.copy()); log.sweep.append(np.asarray(swp, dtype=float).copy())
            log.days.append(day)
        return frac, swp

    return policy

