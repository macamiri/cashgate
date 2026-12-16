import numpy as np

from cashgate.monitor import HarmMonitor


def test_false_alarm_rate_under_null_is_at_most_delta():
    rng = np.random.default_rng(0)
    alarms = 0
    for _ in range(400):
        m = HarmMonitor(alpha=0.01, delta=0.05)
        for _ in range(300):  # 300 days of 40 revealed transfers at exactly the limit
            if m.update(rng.random(40) < 0.01):
                alarms += 1
                break
    assert alarms / 400 <= 0.05 + 0.02


def test_detects_a_rate_twice_the_limit():
    rng = np.random.default_rng(1)
    caught = 0
    for _ in range(100):
        m = HarmMonitor(alpha=0.01, delta=0.05)
        for _ in range(300):
            if m.update(rng.random(40) < 0.02):
                caught += 1
                break
    assert caught >= 90


def clustered_fleet(rng, n_business=200, nights=60, alpha=0.01, cluster=14):
    """Each business starts harm events at rate alpha / cluster per night; each event marks `cluster`
    consecutive nights harmful (one later decline behind many nights). After a burn-in the marginal
    rate is 1 - (1 - alpha/cluster)**cluster, just under alpha, but labels cluster."""
    x = np.zeros((n_business, nights + cluster), dtype=bool)
    starts = rng.random((n_business, nights + cluster)) < alpha / cluster
    for k in range(cluster):
        x[:, k:] |= starts[:, : nights + cluster - k]
    return x[:, cluster:]


def test_clustered_labels_break_the_per_transfer_test_but_not_one_label_per_business():
    # Positive control for the problem and negative control for the fix: same data, two feeds.
    rng = np.random.default_rng(4)
    per_night = per_business = 0
    reps = 300
    for _ in range(reps):
        x = clustered_fleet(rng)
        m1, m2 = HarmMonitor(0.01, 0.05), HarmMonitor(0.01, 0.05)
        per_night += any([m1.update(x[:, t]) for t in range(x.shape[1])])
        # one label per business (its harm share), revealed in 11 batches as in scripts/monitor_fleet.py
        share = x.mean(axis=1)
        per_business += any([m2.update(share[p::11]) for p in range(11)])
    assert per_night / reps > 0.05 + 0.02         # the per-transfer test over-alarms under clustering
    assert per_business / reps <= 0.05 + 0.02     # one label per business keeps the level


def test_weighted_monitor_keeps_false_alarm_rate_under_null():
    # Heterogeneous weights fixed in advance; every outcome at exactly the limit.
    rng = np.random.default_rng(2)
    alarms = 0
    for _ in range(400):
        m = HarmMonitor(alpha=0.01, delta=0.05, w_max=4.0)
        for _ in range(300):
            w = rng.uniform(0.2, 4.0, 40)
            if m.update(rng.random(40) < 0.01, w):
                alarms += 1
                break
    assert alarms / 400 <= 0.05 + 0.02


def test_weighted_monitor_sees_harm_concentrated_in_small_businesses():
    # Small businesses (few transfers, weight high) run at 4x the limit, large ones at 0.5x.
    # Pooled per transfer this sits near the limit; per business it is well above it.
    rng = np.random.default_rng(3)
    pooled = weighted = 0
    for _ in range(60):
        mp, mw = HarmMonitor(0.01, 0.05), HarmMonitor(0.01, 0.05, w_max=4.0)
        fp = fw = False
        for _ in range(365):
            small, large = rng.random(8) < 0.04, rng.random(64) < 0.005
            x = np.concatenate([small, large])
            w = np.concatenate([np.full(8, 4.0), np.full(64, 0.5)])
            fp = fp or mp.update(x)
            fw = fw or mw.update(x, w)
        pooled += fp
        weighted += fw
    assert weighted >= 50 and weighted > pooled
