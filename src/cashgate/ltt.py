"""Learn-then-Test risk control (Angelopoulos, Bates, Candes, Jordan, Lei 2021, arXiv:2110.01052).

The unit of exchangeability is the business. Each business contributes
one number in [0, 1]: the mean of its per-decision losses. For every candidate
threshold lambda we test the null "risk(lambda) > alpha" with a Hoeffding-Bentkus
p-value, walking from the most conservative lambda toward the most permissive and
stopping at the first null we cannot reject (fixed-sequence testing). Every lambda
rejected before that point is certified: with probability at least 1 - delta over
the draw of calibration businesses, all of them have risk at most alpha.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats


def _h1(a: float, b: float) -> float:
    """Bernoulli KL divergence kl(a || b) for 0 <= a < b < 1."""
    if a <= 0:
        return -np.log1p(-b)
    return a * np.log(a / b) + (1 - a) * np.log((1 - a) / (1 - b))


def hb_pvalue(risk_hat: float, n: int, alpha: float) -> float:
    """Hoeffding-Bentkus p-value for H0: risk > alpha, losses bounded in [0, 1]."""
    if risk_hat >= alpha:
        return 1.0
    hoeffding = np.exp(-n * _h1(risk_hat, alpha))
    bentkus = np.e * stats.binom.cdf(np.ceil(n * risk_hat), n, alpha)
    return float(min(1.0, hoeffding, bentkus))


@dataclass(frozen=True)
class LTTResult:
    lambdas: np.ndarray          # grid, ordered most conservative first
    risk_hat: np.ndarray         # empirical risk per lambda
    pvalues: np.ndarray
    certified: np.ndarray        # bool mask over the grid
    lambda_hat: float | None     # chosen lambda (cheapest certified), None if nothing certified
    alpha: float
    delta: float
    n: int


def learn_then_test(
    business_losses: np.ndarray,
    lambdas: np.ndarray,
    alpha: float,
    delta: float,
    cost: np.ndarray | None = None,
) -> LTTResult:
    """Certify thresholds and pick the cheapest certified one.

    business_losses: shape (n_businesses, n_lambdas); entry = mean loss of that
        business under that lambda, in [0, 1].
    lambdas: shape (n_lambdas,), ordered from MOST conservative to LEAST.
    cost: optional shape (n_lambdas,) cost of safety per lambda (lower is better).
        Defaults to preferring the least conservative certified lambda.
    """
    losses = np.asarray(business_losses, dtype=float)
    if losses.ndim != 2 or losses.shape[1] != len(lambdas):
        raise ValueError("business_losses must be (n_businesses, n_lambdas)")
    if losses.min() < 0 or losses.max() > 1:
        raise ValueError("losses must lie in [0, 1]")
    n = losses.shape[0]
    risk_hat = losses.mean(axis=0)
    pvalues = np.array([hb_pvalue(r, n, alpha) for r in risk_hat])

    certified = np.zeros(len(lambdas), dtype=bool)
    for j, p in enumerate(pvalues):  # fixed-sequence: stop at first non-rejection
        if p > delta:
            break
        certified[j] = True

    lambda_hat = None
    if certified.any():
        idx = np.flatnonzero(certified)
        if cost is None:
            lambda_hat = float(lambdas[idx[-1]])
        else:
            lambda_hat = float(lambdas[idx[np.argmin(np.asarray(cost)[idx])]])
    return LTTResult(np.asarray(lambdas), risk_hat, pvalues, certified, lambda_hat, alpha, delta, n)


def max_certifiable_risk(n: int, alpha: float, delta: float) -> float:
    """Largest empirical risk that still certifies, over continuous values (per-business losses are
    fractions, so the mean need not be a multiple of 1/n). Returns -1 if even zero risk fails."""
    if hb_pvalue(0.0, n, alpha) > delta:
        return -1.0
    lo, hi = 0.0, alpha
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if hb_pvalue(mid, n, alpha) <= delta else (lo, mid)
    return lo


def hb_upper_bound(risk_hat: float, n: int, delta: float) -> float:
    """Upper confidence bound on a [0,1]-bounded mean: the smallest R whose Hoeffding-Bentkus
    p-value for H0: risk > R is at most delta (Bates et al. 2021, eq. (7), by inversion)."""
    lo, hi = risk_hat, 1.0
    if hb_pvalue(risk_hat, n, 1.0 - 1e-12) > delta:
        return 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if hb_pvalue(risk_hat, n, mid) <= delta:
            hi = mid
        else:
            lo = mid
    return hi
