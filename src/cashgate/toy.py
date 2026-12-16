"""A toy world with a known true risk curve, used to validate Learn-then-Test.

Each business has a true 14-day margin m (minimum balance minus floor) per rule firing and a
forecast m_hat = m + noise. The router lets the allocation through when m_hat >= lambda.
A decision is harmful when it lets through and the true margin is negative (a full deferral
would have kept the cash). Because the world is known, the true risk at every lambda can be
computed to high precision, so we can check that the certified lambda really keeps risk <= alpha.
"""

from __future__ import annotations

import numpy as np

DECISIONS_PER_BUSINESS = 26  # biweekly rule firings over one year


def sample_businesses(rng: np.random.Generator, n: int) -> dict[str, np.ndarray]:
    # Business-level heterogeneity: typical margin (in units of a typical bill) and forecast noise.
    mu = rng.normal(1.5, 1.0, size=n)
    margin_sd = rng.lognormal(np.log(0.8), 0.3, size=n)
    noise_sd = rng.lognormal(np.log(0.5), 0.4, size=n)
    shape = (n, DECISIONS_PER_BUSINESS)
    m = mu[:, None] + margin_sd[:, None] * rng.standard_normal(shape)
    m_hat = m + noise_sd[:, None] * rng.standard_normal(shape)
    return {"m": m, "m_hat": m_hat}


def business_losses(world: dict[str, np.ndarray], lambdas: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-business mean loss and mean let-through share, for every lambda.

    Returns (losses, let_share), each shaped (n_businesses, n_lambdas).
    """
    m, m_hat = world["m"], world["m_hat"]
    let = m_hat[:, :, None] >= lambdas[None, None, :]
    harm = let & (m[:, :, None] < 0)
    return harm.mean(axis=1), let.mean(axis=1)


def true_risk_curve(lambdas: np.ndarray, seed: int = 12345, n: int = 200_000) -> tuple[np.ndarray, np.ndarray]:
    """Population risk and let-through share per lambda, by large Monte Carlo (chunked)."""
    rng = np.random.default_rng(seed)
    risk = np.zeros(len(lambdas))
    share = np.zeros(len(lambdas))
    chunk = 20_000
    for _ in range(n // chunk):
        loss, let = business_losses(sample_businesses(rng, chunk), lambdas)
        risk += loss.sum(axis=0)
        share += let.sum(axis=0)
    return risk / n, share / n
