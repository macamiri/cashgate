"""The owner draw switch used by scripts/sensitivity.py must change the run, in the engine and the forecast.

Negative control: if DRAW_SPARES_HELD were ignored, a policy that holds every split would end with the
same operating balance either way, and these tests would fail.
"""

import numpy as np

from cashgate.forecast import H, margin_paths
from cashgate.router import draw_bound
from cashgate.sim import engine
from cashgate.sim.engine import run
from cashgate.sim.world import make_world


def hold_all(day, gross, state):
    return np.zeros(1), np.zeros(1)


def test_draw_takes_held_money_only_when_switched_off():
    b = make_world(41, n=1)[0]
    try:
        engine.DRAW_SPARES_HELD = True
        spared = run(b, hold_all)
        engine.DRAW_SPARES_HELD = False
        taken = run(b, hold_all)
    finally:
        engine.DRAW_SPARES_HELD = True
    assert (spared.owed[-1] == taken.owed[-1]).all()            # the owed amount is a decision, not a draw
    assert taken.operating_close[-1, 0] < spared.operating_close[-1, 0]  # held money left with the draw


def test_forecast_follows_the_switch():
    b = make_world(41, n=1)[0]
    d = next(d for d in range(380, 700) if (d + 1) % 30 == 15)  # the draw falls on day 1 of the window
    owed = 2_000_00.0
    op0 = b.opening_operating + owed + 1_000_00.0
    dep = np.zeros((1, H))
    out = np.zeros((1, H))
    out[0, 2] = b.opening_operating                              # a large bill the day after the draw
    try:
        engine.DRAW_SPARES_HELD = True
        a = margin_paths(op0, owed, 0.0, dep, out, b, d)
        engine.DRAW_SPARES_HELD = False
        c = margin_paths(op0, owed, 0.0, dep, out, b, d)
    finally:
        engine.DRAW_SPARES_HELD = True
    assert (c < a).all()                                         # held money left with the draw


def test_draw_split_margins_recombine_and_bound_held_money():
    b = make_world(41, n=1)[0]
    rng = np.random.default_rng(3)
    d = next(d for d in range(380, 700) if (d + 5) % 30 == 15)   # the draw falls inside the window
    dep = rng.uniform(0, 3_000_00, (50, H))
    out = rng.uniform(0, 3_000_00, (50, H))
    op0 = b.opening_operating + 1_500_00.0
    whole = margin_paths(op0, 0.0, 2_000_00.0, dep, out, b, d)
    before, after = margin_paths(op0, 0.0, 2_000_00.0, dep, out, b, d, parts=True)
    assert np.array_equal(np.minimum(before, after), whole)
    assert np.isfinite(after).all()
    _, none = margin_paths(op0, 0.0, 2_000_00.0, dep, out, b, d - 10, parts=True)
    assert np.isinf(none).all()                                  # no draw in that window
    try:
        engine.DRAW_SPARES_HELD = False
        b0, a0 = margin_paths(op0, 0.0, 2_000_00.0, dep, out, b, d, parts=True)
        for c in (1_00.0, 2_000_00.0, 50_000_00.0):              # c cents held on earlier nights
            held = margin_paths(op0 + c, c, 2_000_00.0, dep, out, b, d)
            assert (held >= np.minimum(b0 + c, a0) - 1e-6).all()  # the bound the guard uses
            assert (held < b0 + c).any() or (a0 <= b0).all()      # and the draw really takes some of it
        for c in (-1_00.0, -50_000_00.0, -500_000_00.0):         # operating below the reference path
            low = margin_paths(op0 + c, 0.0, 2_000_00.0, dep, out, b, d)
            assert (low >= np.minimum(b0 + c, a0 + c) - 1e-6).all()  # the bound for c < 0
            assert (low < np.minimum(b0 + c, a0)).any()           # the c >= 0 form would overstate it
        # The router's draw_bound, in days of spending and through the quantile, never exceeds the
        # alpha-quantile of the true held margins.
        day = 3_000_00.0
        for c in (-500_000_00.0, -1_00.0, 1_00.0, 2_000_00.0, 50_000_00.0):
            held = margin_paths(op0 + c, max(c, 0.0), 2_000_00.0, dep, out, b, d) / day
            for r in range(len(held)):                            # each route's row of paths
                q_true = np.quantile(held[r], 0.1, method="inverted_cdf")
                q_guard = draw_bound(b0[r] / day, a0[r] / day, np.array([c / day]), 0.1)[0]
                assert q_guard <= q_true + 1e-9
    finally:
        engine.DRAW_SPARES_HELD = True
