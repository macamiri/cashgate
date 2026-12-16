"""Adaptive conformal inference with delayed feedback, and the drift monitor built on it.

Gibbs and Candes (2021, arXiv:2106.00170) update the working miscoverage level after every
outcome: alpha_{t+1} = alpha_t + gamma (alpha - err_t)  (their eq. 2). Here the outcome of
decision t (did the realised 14-day margin fall below the forecast's lower bound?) is only known
H days later, which their paper leaves open (Section 7). We use the simplest delayed rule: at
decision t the update uses err_{t-D}, with D = H decisions, so the outcome is always known.

Proposition (delayed ACI). Suppose L_t(a) = -inf for a <= 0 and L_t(a) = +inf for a >= 1, so
err_t = 0 whenever alpha_t <= 0 and err_t = 1 whenever alpha_t >= 1, and alpha_1 is in [0, 1].
Then for every outcome sequence and every T >= 1,

    | (1/T) sum_{s=1..T} err_s - alpha |  <=  ( max(alpha_1, 1 - alpha_1) + (D + 1) gamma ) / (gamma T).

With D = 0 this is their Proposition 4.1. Proof: docs/proofs.md, and tests/test_conformal.py
checks it against adversarial sequences.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def lower_bound(samples: np.ndarray, a: float) -> float:
    """The a-quantile of the simulated margins, with the ACI conventions at the edges."""
    if a <= 0:
        return -np.inf
    if a >= 1:
        return np.inf
    return float(np.quantile(samples, a, method="inverted_cdf"))


@dataclass
class DelayedACI:
    alpha: float = 0.1
    gamma: float = 0.05
    delay: int = 14
    alpha_t: float = field(init=False)
    errs: list[int] = field(default_factory=list)
    trace: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.alpha_t = self.alpha

    def bound(self, samples: np.ndarray) -> float:
        return lower_bound(samples, self.alpha_t)

    def step(self, err: int) -> None:
        """Record decision t's miss indicator; apply the update that uses err_{t-D}."""
        self.trace.append(self.alpha_t)
        self.errs.append(int(err))
        t = len(self.errs)
        if t > self.delay:
            self.alpha_t += self.gamma * (self.alpha - self.errs[t - 1 - self.delay])

    def bound_on_gap(self, T: int, alpha_1: float | None = None) -> float:
        a1 = self.alpha if alpha_1 is None else alpha_1
        return (max(a1, 1 - a1) + (self.delay + 1) * self.gamma) / (self.gamma * T)


def run_aci(samples_seq: list[np.ndarray], outcomes: np.ndarray, alpha: float, gamma: float,
            delay: int) -> tuple[np.ndarray, np.ndarray, DelayedACI]:
    """Replay a sequence of (samples, outcome). Returns (bounds, errs, state)."""
    aci = DelayedACI(alpha, gamma, delay)
    bounds, errs = [], []
    for s, y in zip(samples_seq, outcomes):
        lb = aci.bound(s)
        e = int(y < lb)
        bounds.append(lb)
        errs.append(e)
        aci.step(e)
    return np.array(bounds), np.array(errs), aci


def monitor_alarm(alpha_trace: np.ndarray, threshold: float, warmup: int) -> int | None:
    """Index of the first decision after warm-up where alpha_t falls below the threshold.

    A falling alpha_t means the forecast kept missing and ACI had to widen its interval.
    The threshold is set on data with no drift so false alarms stay under a chosen rate.
    """
    hit = np.flatnonzero(alpha_trace[warmup:] < threshold)
    return int(hit[0]) + warmup if len(hit) else None


@dataclass
class DelayedQuantileTracker:
    """Additive version (Angelopoulos, Candes, Tibshirani 2023, arXiv:2307.16895, eq. 7).

    The bound is L_t = Q_alpha(samples) - q_t. The score s_t = Q_alpha(samples_t) - y_t, and a
    miss is err_t = 1{s_t > q_t}. The offset moves q_{t+1} = q_t + eta (err_{t-D} - alpha).
    The bound never becomes infinite, so the guard always has a finite margin to compare.

    Proposition (delayed quantile tracking). If every score lies in [-b, b] and q_1 = 0, then for
    every score sequence and every T >= 1,

        | (1/T) sum_{s=1..T} err_s - alpha |  <=  ( b + (D + 1) eta ) / (eta T).

    With D = 0 this is their Proposition 1. Proof: docs/proofs.md section 1b.
    """
    alpha: float = 0.1
    eta: float = 0.1
    delay: int = 14
    q: float = field(default=0.0, init=False)  # q_1 = 0, as the proposition assumes
    errs: list[int] = field(default_factory=list)
    trace: list[float] = field(default_factory=list)

    def bound(self, samples: np.ndarray) -> float:
        return float(np.quantile(samples, self.alpha, method="inverted_cdf")) - self.q

    def step(self, err: int) -> None:
        self.trace.append(self.q)
        self.errs.append(int(err))
        t = len(self.errs)
        if t > self.delay:
            self.q += self.eta * (self.errs[t - 1 - self.delay] - self.alpha)

    def bound_on_gap(self, T: int, b: float) -> float:
        return (b + (self.delay + 1) * self.eta) / (self.eta * T)


def run_tracker(samples_seq: list[np.ndarray], outcomes: np.ndarray, alpha: float, eta: float,
                delay: int) -> tuple[np.ndarray, np.ndarray, DelayedQuantileTracker]:
    qt = DelayedQuantileTracker(alpha, eta, delay)
    bounds, errs = [], []
    for s, y in zip(samples_seq, outcomes):
        lb = qt.bound(s)
        e = int(y < lb)
        bounds.append(lb)
        errs.append(e)
        qt.step(e)
    return np.array(bounds), np.array(errs), qt
