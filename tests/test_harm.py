"""The harm label is the exact one-step counterfactual, checked two independent ways.

1. Replaying from a night's snapshot with nothing changed reproduces the actual run exactly, so the
   snapshot and the replayed actions carry the whole state.
2. The label from policysim.replay_harm equals a full-year replay from day 0 with every policy
   output held at its recorded value except that night, which moves nothing. Run in both engines
   (the owner draw spares or takes held money) and with several thresholds at once. This uses the
   same engine and definition, so it checks that the snapshot carries the whole state; it is not
   an independent model of harm.
Negative control: on this sample the label must be harmful on some nights and harmless on others,
so a label stuck at either value fails.
"""

import numpy as np
import pytest

from cashgate.forecast import H
from cashgate.sim import engine
from cashgate.policysim import precompute, replay_harm
from cashgate.router import DecisionLog, make_policy
from cashgate.sim.engine import copy_state, debits_by_day, run
from cashgate.sim.world import make_world


def thin_buffers(n=12):
    return [b for b in make_world(41, n, "A") if b.buffer_days <= 12]  # thin buffers are where declines happen


def logged_run(b, lambdas):
    pre = precompute(b, seed=1, n_paths=100)
    log = DecisionLog()
    r = run(b, make_policy(pre, lambdas, log=log), k=len(lambdas), snap=set(pre.samples))
    actions = {d: (f, s) for d, f, s in zip(log.days, log.route, log.sweep)}
    moved = np.array([np.nan_to_num(r.let_fraction[d]) * r.gross_split[d] + r.sweeps[d] for d in log.days])
    return r, log, actions, moved


def test_replay_without_change_reproduces_the_run():
    b = thin_buffers()[0]
    lambdas = np.array([2.0, -5.0, -15.0])
    r, log, actions, _ = logged_run(b, lambdas)
    K = len(lambdas)

    def same(day, gross, state):
        return actions.get(day, (np.ones(K), np.zeros(K)))

    for d in log.days[::40]:
        stop = min(d + 60, len(b.deposits))
        again = run(b, same, k=K, init=copy_state(r.snaps[d]), start=d, stop=stop)
        assert (again.operating_close[d:stop] == r.operating_close[d:stop]).all()
        assert (again.declines[d:stop] == r.declines[d:stop]).all()
        assert (again.owed[d:stop] == r.owed[d:stop]).all()


@pytest.mark.parametrize("spares_held,lambdas", [(True, [-15.0]), (False, [-15.0, -5.0, 2.0])])
def test_label_equals_full_replay_from_day_zero(spares_held, lambdas):
    # Both engines (the owner draw arm sets DRAW_SPARES_HELD = False) and several thresholds at once.
    lam = np.array(lambdas)
    K = len(lam)
    checked = harmful = 0
    try:
        engine.DRAW_SPARES_HELD = spares_held
        for b in thin_buffers():
            r, log, actions, moved = logged_run(b, lam)
            labels = replay_harm(b, r, log.days, actions, moved, debits_by_day(b))
            for i, d in enumerate(log.days):
                for col in range(K):
                    window = np.flatnonzero(r.declines[d:d + H, col] > 0)
                    if moved[i, col] <= 0 or not len(window):
                        assert not labels[i, col]
                        continue
                    t = d + window[0]

                    def skip(day, gross, state, d=d, col=col):
                        if day == d:  # every column replays from day 0; only this night differs, in column col
                            f, s = actions[d]
                            f, s = f.copy(), s.copy()
                            f[col], s[col] = 0.0, 0.0
                            return f, s
                        return actions.get(day, (np.ones(K), np.zeros(K)))

                    truth = run(b, skip, k=K, stop=t + 1).declines[t, col] == 0
                    assert labels[i, col] == truth
                    checked += 1
                    harmful += truth
    finally:
        engine.DRAW_SPARES_HELD = True
    assert checked >= 10
    assert 0 < harmful < checked
