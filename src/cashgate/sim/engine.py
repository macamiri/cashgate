"""The cash engine: replays a business's exogenous flows through a split rule and a guard.

Order of events each day d (scheduled auto-transfers run at about 2 a.m. ET per
https://relayfi.com/hc/en-us/articles/13208655552532/):
  1. 02:00  the split rule fires on deposits that landed on day d-1. The guard chooses how much of
            the split to let through; the rest stays in operating and is owed as a catch-up.
            The guard may also sweep part of the owed catch-up.
  2. day    scheduled debits try to clear in a fixed order (payroll, rent, vendor, card).
            Accounts cannot go negative (https://relayfi.com/hc/en-us/articles/10348581136020), so a debit
            larger than the balance is DECLINED.
            A declined payroll/rent/vendor debit is retried the next day, after the owner
            "borrows back" from profit, then tax, to cover it.
  3. 15th   on day 15 of each 30-day month the owner draws operating above its opening buffer.
            By default the draw leaves money the guard holds (owed to the targets) in operating;
            DRAW_SPARES_HELD = False draws it too (scripts/sensitivity.py reports both).
  4. day    deposits land in operating.

The engine is vectorised over K policy variants (e.g. a grid of thresholds) so every variant sees
identical exogenous flows. All money is integer cents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

import numpy as np

from .world import DAYS, Business

ORDER = {"payroll": 0, "rent": 1, "vendor": 2, "card": 3}
SCHEDULED = ("payroll", "rent", "vendor")
# The owner draw spares money the guard holds. This assumes the guard also gates the owner's draw rule;
# a plain maximum-balance rule would sweep held money too. Flipped by scripts/sensitivity.py.
DRAW_SPARES_HELD = True


class Policy(Protocol):
    def __call__(self, day: int, gross_split: int, state: "State") -> tuple[np.ndarray, np.ndarray]:
        """Return (let_fraction[K], catch_up_sweep_cents[K])."""


@dataclass
class State:
    business: Business
    k: int
    operating: np.ndarray
    tax: np.ndarray
    profit: np.ndarray
    owner_pay: np.ndarray
    owed: np.ndarray                  # deferred split still owed to the targets
    retry: list[list]                 # per variant: debits carried to tomorrow


@dataclass
class Run:
    operating_close: np.ndarray        # (DAYS, K)
    declines: np.ndarray               # (DAYS, K) count of declined scheduled debits that day
    card_declines: np.ndarray          # (DAYS, K)
    borrow_back: np.ndarray            # (DAYS, K) cents moved back from profit/tax
    let_fraction: np.ndarray           # (DAYS, K) nan when the rule did not fire
    gross_split: np.ndarray            # (DAYS,)
    owed: np.ndarray                   # (DAYS, K)
    sweeps: np.ndarray                 # (DAYS, K)
    ledger: list[dict] = field(default_factory=list)  # filled only when record=True (K must be 1)
    snaps: dict[int, "State"] = field(default_factory=dict)  # state at the start of each day in `snap`


def copy_state(st: State) -> State:
    return State(st.business, st.k, st.operating.copy(), st.tax.copy(), st.profit.copy(), st.owner_pay.copy(),
                 st.owed.copy(), [list(r) for r in st.retry])


def static_rule(k: int = 1) -> Policy:
    def policy(day, gross, state):
        return np.ones(k), np.zeros(k)
    return policy


def debits_by_day(b: Business) -> list[list]:
    out: list[list] = [[] for _ in range(DAYS)]
    for x in b.debits:
        out[x.day].append(x)
    for day in out:
        day.sort(key=lambda x: ORDER[x.category])
    return out


def run(b: Business, policy: Policy, k: int = 1, record: bool = False,
        forced: dict[int, np.ndarray] | None = None, start: int = 0, stop: int = DAYS,
        init: State | None = None, debits: list[list] | None = None, snap: set[int] | None = None) -> Run:
    """Simulate days [start, stop). `forced` overrides the let-fraction on given days (replays).
    `snap`: days whose starting state (before the 02:00 split) is copied into Run.snaps, so a
    counterfactual can be replayed from that night (policysim.replay_harm)."""
    if record and k != 1:
        raise ValueError("record=True needs k == 1")
    debits = debits if debits is not None else debits_by_day(b)
    if init is None:
        z = lambda v=0: np.full(k, v, dtype=np.int64)  # noqa: E731
        st = State(b, k, z(b.opening_operating), z(), z(), z(), z(), [[] for _ in range(k)])
    else:
        st = init
    T = DAYS
    op_close = np.zeros((T, k), dtype=np.int64)
    declines = np.zeros((T, k), dtype=np.int64)
    card_dec = np.zeros((T, k), dtype=np.int64)
    borrow = np.zeros((T, k), dtype=np.int64)
    let_frac = np.full((T, k), np.nan)
    gross_arr = np.zeros(T, dtype=np.int64)
    owed_arr = np.zeros((T, k), dtype=np.int64)
    sweeps = np.zeros((T, k), dtype=np.int64)
    ledger: list[dict] = []
    snaps: dict[int, State] = {}
    tg = b.split_targets

    def post(day, account, amount, category, counterparty, ref, status="posted"):
        if record:
            ledger.append({"day": day, "account": account, "amount": int(amount),
                           "category": category, "counterparty": counterparty, "ref": ref, "status": status})

    for d in range(start, stop):
        if snap is not None and d in snap:
            snaps[d] = copy_state(st)
        # 1. 02:00 rule firing
        gross = int(round(b.split_share * b.deposits[d - 1])) if d > 0 else 0
        gross_arr[d] = gross
        if gross > 0:
            frac, sweep = policy(d, gross, st)
            if forced is not None and d in forced:
                frac = forced[d]
            frac = np.clip(frac, 0, 1)
            let = np.minimum((gross * frac).astype(np.int64), st.operating)
            sweep = np.minimum(np.minimum(sweep.astype(np.int64), st.owed), st.operating - let)
            sweep = np.maximum(sweep, 0)
            st.owed += gross - let - sweep
            moved = let + sweep
            st.operating -= moved
            for role, share in tg.items():
                part = (moved * share).astype(np.int64)
                getattr(st, role)[:] += part
                if record and part[0] > 0:
                    post(d, "operating", -part[0], "split_transfer", role, f"split-{d}-{role}")
                    post(d, role, part[0], "split_transfer", "operating", f"split-{d}-{role}")
            # rounding remainder stays in operating
            st.operating += moved - sum((moved * s).astype(np.int64) for s in tg.values())
            let_frac[d] = np.where(gross > 0, let / gross, np.nan)
            sweeps[d] = sweep
        # 2. debits: yesterday's declined retries first, then today's schedule
        for j in range(k):
            todays = st.retry[j] + debits[d]
            st.retry[j] = []
            for x in todays:
                if x.amount <= st.operating[j]:
                    st.operating[j] -= x.amount
                    if record:
                        post(d, "operating", -x.amount, x.category, x.counterparty, f"{x.series or 'card'}-{x.day}-{x.amount}")
                elif x.category == "card":
                    card_dec[d, j] += 1
                else:
                    declines[d, j] += 1
                    if record:  # the bank feed shows the declined attempt; it never posts
                        post(d, "operating", -x.amount, x.category, x.counterparty,
                             f"{x.series}-{x.day}-{x.amount}-declined-{d}", status="declined")
                    # owner borrows back from profit, then tax, so the retry tomorrow can clear
                    need = x.amount - st.operating[j]
                    for role in ("profit", "tax"):
                        take = min(need, int(getattr(st, role)[j]))
                        if take > 0:
                            getattr(st, role)[j] -= take
                            st.operating[j] += take
                            borrow[d, j] += take
                            need -= take
                            if record:
                                post(d, role, -take, "borrow_back", "operating", f"bb-{d}-{role}")
                                post(d, "operating", take, "borrow_back", role, f"bb-{d}-{role}")
                    st.retry[j].append(x)
        # 3. owner draw on the 15th of each 30-day month: operating above its buffer cap goes to
        #    the owner (a "maximum balance" rule, per the auto-transfer article above, does the same). Exogenous to the guard.
        if d % 30 == 15:
            draw = np.maximum(st.operating - (st.owed if DRAW_SPARES_HELD else 0) - b.opening_operating, 0)
            st.operating -= draw
            if record and draw[0] > 0:
                post(d, "operating", -draw[0], "owner_draw", "owner", f"draw-{d}")
        # 4. deposits land
        st.operating += int(b.deposits[d])
        if record:
            for amt, cat, cp in b.deposit_sources[d]:
                post(d, "operating", amt, cat, cp, f"dep-{d}-{cp}-{amt}")
        op_close[d] = st.operating
        owed_arr[d] = st.owed
    return Run(op_close, declines, card_dec, borrow, let_frac, gross_arr, owed_arr, sweeps, ledger, snaps)
