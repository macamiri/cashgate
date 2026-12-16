import numpy as np
import pytest

from cashgate.conformal import DelayedACI, lower_bound, run_aci


def _adversary(T, delay, gamma, alpha, mode, seed):
    """Drive ACI with an adversarial score: the outcome is chosen to miss or hit on purpose."""
    rng = np.random.default_rng(seed)
    aci = DelayedACI(alpha, gamma, delay)
    errs = []
    for t in range(T + delay):
        a = aci.alpha_t
        if a <= 0:
            e = 0
        elif a >= 1:
            e = 1
        elif mode == "always_miss":
            e = 1
        elif mode == "never_miss":
            e = 0
        elif mode == "flip":
            e = int((t // (delay + 1)) % 2 == 0)
        else:
            e = int(rng.random() < 0.5)
        errs.append(e)
        aci.step(e)
    return np.array(errs[:T]), aci


@pytest.mark.parametrize("mode", ["always_miss", "never_miss", "flip", "random"])
@pytest.mark.parametrize("delay", [0, 1, 14])
@pytest.mark.parametrize("gamma", [0.01, 0.05, 0.2])
def test_delayed_aci_long_run_bound_holds_for_adversarial_sequences(mode, delay, gamma):
    alpha, T = 0.1, 400
    errs, aci = _adversary(T, delay, gamma, alpha, mode, seed=1)
    gap = abs(errs.mean() - alpha)
    assert gap <= aci.bound_on_gap(T) + 1e-12


@pytest.mark.parametrize("delay", [0, 14])
def test_alpha_t_stays_in_the_lemma_interval(delay):
    alpha, gamma = 0.1, 0.05
    for mode in ["always_miss", "never_miss", "flip"]:
        _, aci = _adversary(500, delay, gamma, alpha, mode, seed=2)
        tr = np.array(aci.trace)
        assert tr.max() <= 1 + (delay + 1) * gamma * alpha + 1e-12
        assert tr.min() >= -(delay + 1) * gamma * (1 - alpha) - 1e-12


def test_delay_zero_matches_gibbs_candes_bound():
    assert DelayedACI(0.1, 0.05, 0).bound_on_gap(100) == pytest.approx((0.9 + 0.05) / (0.05 * 100))


def test_coverage_on_exchangeable_data_is_near_target():
    # Calibrated forecaster, i.i.d. outcomes: long-run miss rate should sit near alpha.
    rng = np.random.default_rng(3)
    samples = [rng.standard_normal(400) for _ in range(3000)]
    y = rng.standard_normal(3000)
    _, errs, _ = run_aci(samples, y, alpha=0.1, gamma=0.02, delay=14)
    assert abs(errs.mean() - 0.1) < 0.02


def test_lower_bound_edges():
    s = np.arange(10.0)
    assert lower_bound(s, 0.0) == -np.inf and lower_bound(s, 1.0) == np.inf


from cashgate.conformal import DelayedQuantileTracker, run_tracker  # noqa: E402


@pytest.mark.parametrize("delay", [0, 1, 14])
@pytest.mark.parametrize("eta", [0.02, 0.1, 0.5])
@pytest.mark.parametrize("mode", ["max_miss", "no_miss", "random", "flip"])
def test_delayed_quantile_tracker_bound_for_bounded_adversarial_scores(delay, eta, mode):
    rng = np.random.default_rng(4)
    alpha, T, b = 0.1, 400, 3.0
    qt = DelayedQuantileTracker(alpha, eta, delay)
    errs = []
    for t in range(T + delay):
        if mode == "max_miss":
            s = b
        elif mode == "no_miss":
            s = -b
        elif mode == "flip":
            s = b if (t // (delay + 1)) % 2 == 0 else -b
        else:
            s = rng.uniform(-b, b)
        e = int(s > qt.q)
        errs.append(e)
        qt.step(e)
    gap = abs(np.mean(errs[:T]) - alpha)
    assert gap <= qt.bound_on_gap(T, b) + 1e-12
    tr = np.array(qt.trace)
    assert tr.max() <= b + (delay + 1) * eta * (1 - alpha) + 1e-12
    assert tr.min() >= -b - (delay + 1) * eta * alpha - 1e-12


def test_tracker_bound_is_always_finite_and_tracks_target():
    rng = np.random.default_rng(5)
    # A forecaster whose spread is far too narrow: raw 10% quantile misses most of the time.
    samples = [rng.normal(0, 0.1, 200) for _ in range(4000)]
    y = rng.standard_normal(4000)
    bounds, errs, _ = run_tracker(samples, y, alpha=0.1, eta=0.05, delay=14)
    assert np.isfinite(bounds).all()
    assert abs(errs[1000:].mean() - 0.1) < 0.02
