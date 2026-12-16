"""G2: a probabilistic forecast of the next H days of the bill-paying account.

The quantity forecast is the H-day margin

    M_H(r) = min over h in [0, H) of (balance after day d+h's debits) - floor,

under route r for tonight's split (r = share of the split let through). Future splits inside the
window are assumed to run at their full static share, which is the cautious assumption.
Balances are "unconstrained": a debit larger than the balance drives it negative instead of being
declined, so M_H < 0 means the forecast expects a declined payment.

Everything used is known at 02:00 on day d: balances and flows up to day d-1, the recurring
schedule, and the invoices that are issued and still unpaid.

Inflows:
  * card settlements: same-weekday mean of the last four weeks, times a block bootstrap of the
    last eight weeks' ratios (actual / fitted), in 7-day blocks to keep weekly dependence;
  * invoice payments: each open invoice pays at a time drawn from its customer's Kaplan-Meier
    time-to-pay curve, conditioned on its current age and shrunk toward the pooled curve.
Outflows:
  * scheduled debits (payroll, rent, vendors) at their expected amounts on their due days;
  * card spend: a 7-day block bootstrap of the last eight weeks.
The baseline B0 uses the same inputs with every random part replaced by its mean.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .sim import engine as _engine
from .sim.world import Business

H = 14
LOOKBACK = 56
ROUTES = np.array([1.0, 0.5, 0.0])  # let through, defer half, defer all


@dataclass
class History:
    """Per-day flows of one business, split by kind. Built once from the simulator's records."""
    card_dep: np.ndarray        # cents settled per day
    card_spend: np.ndarray      # cents of card debits per day
    scheduled: list[list[tuple[str, int]]]  # per day: (series, cents) actually debited
    daily_out: float            # typical daily spending, cents (the unit for margins)


def history(b: Business) -> History:
    n = len(b.deposits)
    card_dep = np.zeros(n)
    for d, items in enumerate(b.deposit_sources):
        card_dep[d] = sum(a for a, cat, _ in items if cat == "card_settlement")
    card_spend = np.zeros(n)
    sched: list[list[tuple[str, int]]] = [[] for _ in range(n)]
    for x in b.debits:
        if x.category == "card":
            card_spend[x.day] += x.amount
        else:
            sched[x.day].append((x.series, x.amount))
    # The unit for margins: mean daily spending over year one only, so nothing after the first
    # scored decision leaks into the scale.
    year_one = sum(x.amount for x in b.debits if x.day < 365)
    return History(card_dep, card_spend, sched, year_one / 365)


def _block_bootstrap(series: np.ndarray, n_paths: int, horizon: int, rng: np.random.Generator) -> np.ndarray:
    """Resample `horizon` days as consecutive 7-day blocks from `series` (keeps weekly shape)."""
    weeks = len(series) // 7
    blocks = series[-weeks * 7:].reshape(weeks, 7)
    pick = rng.integers(0, weeks, size=(n_paths, -(-horizon // 7)))
    return blocks[pick].reshape(n_paths, -1)[:, :horizon]


def _ttp_samples(b: Business, d: int, n_paths: int, rng: np.random.Generator,
                 shrink: float = 5.0) -> np.ndarray:
    """Simulated invoice cash per future day, shape (n_paths, H).

    Kaplan-Meier on age-at-payment per customer, with open invoices as censored observations.
    A customer's curve is a mixture of its own KM and the pooled KM, weight n / (n + shrink).
    """
    out = np.zeros((n_paths, H))
    seen = [(c, iss, pay, amt) for c, iss, pay, amt in b.invoices if iss <= d - 1]
    if not seen:
        return out
    max_age = 200
    ages = np.arange(max_age + 1)

    def km(rows):
        # rows: (age, observed) ; returns survival S(a) = P(T > a) on the age grid
        if not rows:
            return None
        t = np.minimum(np.array([a for a, _ in rows]), max_age)
        e = np.array([o for _, o in rows], dtype=bool)
        at_risk = len(t) - np.searchsorted(np.sort(t), ages, side="left")
        deaths = np.bincount(t[e], minlength=max_age + 1)[: max_age + 1]
        factor = np.where(at_risk > 0, 1 - deaths / np.maximum(at_risk, 1), 1.0)
        return np.cumprod(factor)

    obs = {}
    for c, iss, pay, amt in seen:
        paid = pay <= d - 1
        obs.setdefault(c, []).append((min(pay, d - 1) - iss, paid))
    pooled = km([r for rows in obs.values() for r in rows])
    for c, iss, pay, amt in seen:
        if pay <= d - 1:
            continue  # already paid
        own = km(obs[c])
        w = len(obs[c]) / (len(obs[c]) + shrink)
        surv = w * own + (1 - w) * pooled
        age = d - 1 - iss
        # P(pay at age a | T > age) for a = age+1 .. age+H
        s0 = max(surv[min(age, max_age)], 1e-9)
        fut = surv[np.minimum(np.arange(age + 1, age + H + 1), max_age)]
        prev = np.concatenate([[surv[min(age, max_age)]], fut[:-1]])
        p_day = np.clip((prev - fut) / s0, 0, 1)
        p_never = max(0.0, 1 - p_day.sum())
        probs = np.concatenate([p_day, [p_never]])
        probs /= probs.sum()
        k = rng.choice(H + 1, size=n_paths, p=probs)
        hit = k < H
        out[np.flatnonzero(hit), k[hit]] += amt
    return out


def detect_schedule(hist: History, d: int, lookback: int = 180) -> np.ndarray:
    """Expected scheduled debits per day over the window, detected from past debits only.

    For each payee seen at least twice in the lookback: cadence = median gap between payments,
    amount = median of the last six payments, next due = last payment + cadence.
    """
    seen: dict[str, list[tuple[int, int]]] = {}
    for day in range(max(0, d - lookback), d):
        for series, amt in hist.scheduled[day]:
            seen.setdefault(series, []).append((day, amt))
    out = np.zeros(H)
    for rows in seen.values():
        if len(rows) < 2:
            continue
        days = np.array([r[0] for r in rows])
        cadence = int(round(float(np.median(np.diff(days)))))
        if cadence <= 0:
            continue
        amount = float(np.median([r[1] for r in rows[-6:]]))
        nxt = days[-1] + cadence
        while nxt < d:
            nxt += cadence
        while nxt < d + H:
            out[nxt - d] += amount
            nxt += cadence
    return out


def margin_paths(op0: float, owed0: float, prev_deposit: float, dep: np.ndarray, out: np.ndarray,
                 b: Business, d: int, routes: np.ndarray = ROUTES, parts: bool = False):
    """Unconstrained H-day margin for every (route, path). dep/out: (P, H) cents. Returns (R, P).

    parts=True returns (before, after): the lowest margin up to and including the owner draw day,
    and the lowest margin after it (+inf when no draw falls in the window). The margin is their
    minimum. The guard needs them apart when the draw also takes held money (router.make_policy)."""
    s = b.split_share
    P = dep.shape[0]
    before = np.empty((len(routes), P))
    after = np.full((len(routes), P), np.inf)
    for i, r in enumerate(routes):
        bal = np.full(P, float(op0))
        owed = owed0 + s * prev_deposit * (1 - r)
        bal = bal - s * prev_deposit * r
        low = np.full(P, np.inf)
        drawn = False
        for h in range(H):
            if h > 0:
                bal = bal - s * dep[:, h - 1]          # tomorrow's 02:00 split runs at full share
            bal = bal - out[:, h]
            low = np.minimum(low, bal)
            if (d + h) % 30 == 15:                      # owner draw sweeps everything above the cap
                bal = np.minimum(bal, (owed if _engine.DRAW_SPARES_HELD else 0) + b.opening_operating)
                before[i], low, drawn = low - b.floor, np.full(P, np.inf), True
            bal = bal + dep[:, h]
        if drawn:
            after[i] = low - b.floor
        else:
            before[i] = low - b.floor
    return (before, after) if parts else np.minimum(before, after)


def simulate(b: Business, hist: History, d: int, op0: float, owed0: float, n_paths: int,
             rng: np.random.Generator, baseline: bool = False, parts: bool = False):
    """Margin samples (R, P) in units of typical daily spending (parts: see margin_paths)."""
    lo = max(0, d - LOOKBACK)
    cd, cs = hist.card_dep[lo:d], hist.card_spend[lo:d]
    # card deposits: same-weekday mean of last 4 weeks, times bootstrapped ratios
    fitted = np.array([hist.card_dep[max(0, d + h - 28):d][((d + h) - np.arange(max(0, d + h - 28), d)) % 7 == 0].mean()
                       if d > 7 else 0.0 for h in range(H)])
    if baseline:
        dep = np.tile(fitted, (1, 1))
        inv = _ttp_samples(b, d, 200, rng).mean(axis=0, keepdims=True)
        dep = dep + inv
        out = detect_schedule(hist, d)[None, :] + cs.mean()
    else:
        past_fit = np.array([cd[max(0, i - 28):i][(i - np.arange(max(0, i - 28), i)) % 7 == 0].mean()
                             if i >= 7 else np.nan for i in range(len(cd))])
        ratio = np.where(past_fit > 0, cd / np.where(past_fit > 0, past_fit, 1), 1.0)
        ratio = np.nan_to_num(ratio[-49:], nan=1.0)
        dep = fitted[None, :] * _block_bootstrap(ratio, n_paths, H, rng)
        dep = dep + _ttp_samples(b, d, n_paths, rng)
        out = detect_schedule(hist, d)[None, :] + _block_bootstrap(cs[-49:], n_paths, H, rng)
    prev_dep = float(b.deposits[d - 1])
    if parts:
        before, after = margin_paths(op0, owed0, prev_dep, dep, out, b, d, parts=True)
        return before / hist.daily_out, after / hist.daily_out
    return margin_paths(op0, owed0, prev_dep, dep, out, b, d) / hist.daily_out


def realized(b: Business, hist: History, d: int, op0: float, owed0: float) -> np.ndarray:
    """The margin that actually happened under each route (R,), by deterministic replay."""
    dep = b.deposits[d:d + H].astype(float)[None, :]
    out = np.zeros((1, H))
    for h in range(H):
        out[0, h] = hist.card_spend[d + h] + sum(a for _, a in hist.scheduled[d + h])
    return margin_paths(op0, owed0, float(b.deposits[d - 1]), dep, out, b, d)[:, 0] / hist.daily_out
