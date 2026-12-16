import numpy as np
import pytest

from cashgate.ltt import hb_pvalue, learn_then_test, max_certifiable_risk
from cashgate.toy import business_losses, sample_businesses, true_risk_curve


def test_feasibility_bound_matches_hand_calculation():
    # n=600, alpha=0.02, delta=0.1: integer counts certify up to 5/600 (p=0.053 at 5, >0.1 at 6).
    # Per-business losses are fractions, so the bound is the continuous crossing point, a bit above 5/600.
    assert hb_pvalue(5 / 600, 600, 0.02) < 0.1 < hb_pvalue(6 / 600, 600, 0.02)
    m = max_certifiable_risk(600, 0.02, 0.1)
    assert 5 / 600 <= m < 6 / 600
    assert hb_pvalue(m, 600, 0.02) <= 0.1 < hb_pvalue(m + 1e-6, 600, 0.02)


def test_pvalue_is_one_at_or_above_alpha():
    assert hb_pvalue(0.02, 600, 0.02) == 1.0
    assert hb_pvalue(0.5, 600, 0.02) == 1.0


def test_fixed_sequence_stops_at_first_failure():
    # Risk dips again after a failing lambda; fixed-sequence must not certify past the failure.
    losses = np.zeros((600, 4))
    losses[:30, 1] = 1.0  # 5% risk at the second lambda
    res = learn_then_test(losses, np.array([3.0, 2.0, 1.0, 0.0]), alpha=0.02, delta=0.1)
    assert res.certified.tolist() == [True, False, False, False]
    assert res.lambda_hat == 3.0


def test_nothing_certified_returns_none():
    res = learn_then_test(np.ones((50, 3)), np.array([2.0, 1.0, 0.0]), alpha=0.02, delta=0.1)
    assert res.lambda_hat is None


def test_guarantee_holds_and_naive_rule_breaks_on_toy_world():
    """The validity evidence: over repeated calibration draws, LTT's chosen lambda exceeds alpha
    in at most delta of draws, while the naive empirical rule exceeds it far more often."""
    lambdas = np.round(np.linspace(4.0, -1.0, 101), 3)  # same grid as scripts/ltt_toy.py
    true_risk, _ = true_risk_curve(lambdas, n=60_000)
    rng = np.random.default_rng(0)
    alpha, delta, repeats = 0.02, 0.1, 150
    ltt_bad = naive_bad = 0
    for _ in range(repeats):
        loss, _ = business_losses(sample_businesses(rng, 600), lambdas)
        res = learn_then_test(loss, lambdas, alpha, delta)
        assert res.lambda_hat is not None
        ltt_bad += true_risk[lambdas == res.lambda_hat][0] > alpha
        ok = np.flatnonzero(loss.mean(axis=0) <= alpha)
        naive_bad += true_risk[ok[-1]] > alpha
    assert ltt_bad / repeats <= delta
    assert naive_bad / repeats > delta
