"""G3 online: a fleet-level test that the guard's harm rate stays at or below alpha.

Outcomes x_i lie in [0, 1]. For the null "given every earlier outcome, each outcome has mean at
most alpha", the product
    M_t = prod_i (1 + l * (x_i - alpha)),  0 <= l < 1/alpha,
is a nonnegative supermartingale, and so is any average of such products over a fixed grid of l.
By Ville's inequality, P(sup_t M_t >= 1/delta) <= delta, so checking the alarm every day, forever,
keeps the false-alarm probability at most delta (Waudby-Smith and Ramdas 2024, JRSS-B,
"Estimating means of bounded random variables by betting", arXiv:2010.09686v7: the capital process
of section 4, eq. (23); Proposition 2 for the martingale case; the supermartingale case is the direct
computation in docs/proofs.md section 4; grid averaging, their Appendix B.6; Ville 1939).

The null needs outcomes that do not carry information about each other beyond their means. Harm
labels of one business's nights cluster (several nights point to the same later decline), so
scripts/monitor_fleet.py feeds one outcome per business: its harm share over one 30-day period
assigned before any data. Different businesses are independent, so the null holds whenever every
period's mean per-business harm share is at most alpha.

Weights. Each outcome may carry a weight w_i in [0, w_max] fixed before the outcome is seen; the
product stays a nonnegative supermartingale provided l * w_max * alpha < 1. The fleet monitor uses
w = 1.
"""

from __future__ import annotations

import numpy as np


class HarmMonitor:
    def __init__(self, alpha: float, delta: float = 0.05, grid: int = 20, w_max: float = 1.0):
        self.alpha = alpha
        self.w_max = w_max
        self.threshold = 1.0 / delta
        # bets spread on a log scale up to just below 1 / (alpha * w_max), so every factor stays positive
        self.bets = np.geomspace(0.5 / w_max, 0.95 / (alpha * w_max), grid)
        self.log_wealth = np.zeros(grid)
        self.n = 0
        self.harms = 0.0

    def update(self, outcomes: np.ndarray, weights: np.ndarray | None = None) -> bool:
        """Add a batch of revealed outcomes in [0, 1] (optional predictable weights in [0, w_max]);
        return True once the alarm has fired."""
        x = np.asarray(outcomes, dtype=float)
        if len(x):
            w = np.ones_like(x) if weights is None else np.asarray(weights, dtype=float)
            if np.any(w < 0) or np.any(w > self.w_max):
                raise ValueError("weights must lie in [0, w_max]")
            self.log_wealth += np.log1p(np.outer(self.bets, w * (x - self.alpha))).sum(axis=1)
            self.n += len(x)
            self.harms += float(x.sum())
        return self.alarm

    @property
    def wealth(self) -> float:
        m = self.log_wealth.max()
        return float(np.exp(m) * np.mean(np.exp(self.log_wealth - m)))

    @property
    def alarm(self) -> bool:
        return self.wealth >= self.threshold
