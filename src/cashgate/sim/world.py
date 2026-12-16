"""Seeded synthetic small businesses: the exogenous money flows the guard cannot change.

Calibration anchors (all labelled as assumptions in the report):
  * Cash buffer days: JPMorgan Chase Institute, "Cash is King" (2016; 2015 data, Chase customers):
    median 27 days, quartiles 13 and 62; restaurants median 16.
  * Late invoices: QuickBooks 2026 late-payments report (vendor survey): 59% of businesses say at
    least some invoices are 30+ days overdue. We give 59% of invoicing businesses a late-paying tail.
Everything else (revenue scale, expense mix, split shares) is a stated modelling choice.

Two generator families exist so the guard can be calibrated on one and tested on the other:
  family "A": smooth seasonality, light-tailed noise, stable regime.
  family "B": heavier tails, a mid-period revenue shock, more invoice-heavy, lumpier vendors.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

DAYS = 730  # two years: year one is history, year two is where decisions are scored


@dataclass
class Debit:
    day: int
    amount: int          # cents, positive number = money going out
    category: str        # payroll | rent | vendor | card
    counterparty: str
    series: str | None   # recurring series id, None for one-offs


@dataclass
class Business:
    business_id: str
    family: str
    industry: str
    buffer_days: float
    split_share: float                      # share of each deposit the rule moves out of operating
    split_targets: dict[str, float]         # role -> share of the split
    deposits: np.ndarray                    # cents per day landing in operating
    deposit_sources: list[list[tuple[int, str, str]]]  # per day: (cents, category, counterparty)
    debits: list[Debit]
    opening_operating: int                  # cents
    floor: int                              # owner's minimum operating balance, cents
    recurring: list[dict] = field(default_factory=list)
    invoices: list[tuple[str, int, int, int]] = field(default_factory=list)  # (customer, issued, paid, cents)


def _weekday(day: int) -> int:
    return day % 7  # day 0 is a Monday


def make_business(rng: np.random.Generator, idx: int, family: str = "A") -> Business:
    restaurant = rng.random() < 0.25
    industry = "restaurant" if restaurant else rng.choice(["services", "retail", "trades", "ecommerce"])
    median_buffer = 16.0 if restaurant else 27.0
    buffer_days = float(np.clip(median_buffer * np.exp(rng.normal(0, 1.0)), 3, 120))

    monthly_rev = float(np.exp(rng.normal(np.log(40_000), 0.7))) * 100  # cents
    daily_rev = monthly_rev / 30.4
    invoice_share = float(rng.uniform(0.0, 0.7 if family == "A" else 0.9))
    if restaurant:
        invoice_share *= 0.15
    split_share = float(rng.uniform(0.25, 0.45))
    # Operating keeps (1 - split_share) of inflow; expenses run slightly under that on average.
    expense_ratio = float(rng.uniform(0.90, 0.99)) * (1 - split_share)
    monthly_exp = monthly_rev * expense_ratio

    # ---- inflows -------------------------------------------------------------------------------
    t = np.arange(DAYS)
    weekly = np.array([1.0, 1.0, 1.05, 1.1, 1.3, 1.2 if restaurant else 0.4, 0.9 if restaurant else 0.2])
    season = 1 + 0.15 * np.sin(2 * np.pi * (t - rng.integers(0, 365)) / 365)
    if family == "A":
        noise = np.exp(rng.normal(0, 0.25, DAYS))
    else:
        noise = np.exp(np.clip(rng.standard_t(3, DAYS), -8, 8) * 0.22)
        shock_day = int(rng.integers(400, 600))
        season = season * np.where(t >= shock_day, rng.uniform(0.6, 0.9), 1.0)
    card_rev = daily_rev * (1 - invoice_share) * weekly[t % 7] / weekly.mean() * season * noise
    deposits = np.zeros(DAYS)
    sources: list[list[tuple[int, str, str]]] = [[] for _ in range(DAYS)]
    invoices: list[tuple[str, int, int, int]] = []
    for d in range(DAYS):  # card processor settles T+2 on business days
        settle = d + 2
        while settle < DAYS and _weekday(settle) >= 5:
            settle += 1
        if settle < DAYS and card_rev[d] >= 100:
            amt = int(card_rev[d])
            deposits[settle] += amt
            sources[settle].append((amt, "card_settlement", "card_processor"))

    if invoice_share > 0:
        n_customers = int(rng.integers(3, 15))
        late_tail = rng.random() < 0.59  # QuickBooks 2026: 59% have some invoices 30+ days overdue
        weights = rng.dirichlet(np.ones(n_customers) * (0.5 if family == "B" else 1.5))
        cust_delay = rng.lognormal(np.log(30), 0.25, n_customers)  # net-30 style terms
        if late_tail:
            cust_delay[rng.random(n_customers) < 0.3] *= rng.uniform(1.5, 3.0)
        weekly_invoiced = daily_rev * invoice_share * 7
        for d in range(0, DAYS, 7):
            for c in range(n_customers):
                amt = weekly_invoiced * weights[c] * season[d] * float(np.exp(rng.normal(0, 0.3)))
                pay = d + int(cust_delay[c] * float(np.exp(rng.normal(0, 0.2))))
                while pay < DAYS and _weekday(pay) >= 5:
                    pay += 1
                if amt >= 100:
                    invoices.append((f"customer_{c:02d}", d, pay, int(amt)))
                if pay < DAYS and amt >= 100:
                    deposits[pay] += int(amt)
                    sources[pay].append((int(amt), "invoice_payment", f"customer_{c:02d}"))

    # ---- outflows ------------------------------------------------------------------------------
    debits: list[Debit] = []
    recurring: list[dict] = []
    payroll = monthly_exp * 0.40 * 12 / 26
    first_friday = 4
    recurring.append({"series": "payroll", "counterparty": "payroll_provider", "cadence": 14,
                      "first_day": first_friday, "expected": int(payroll), "tol": 0.10})
    for d in range(first_friday, DAYS, 14):
        debits.append(Debit(d, int(payroll * rng.uniform(0.97, 1.03)), "payroll", "payroll_provider", "payroll"))
    rent = monthly_exp * 0.12
    recurring.append({"series": "rent", "counterparty": "landlord", "cadence": 30,
                      "first_day": 0, "expected": int(rent), "tol": 0.0})
    for d in range(0, DAYS, 30):
        debits.append(Debit(d, int(rent), "rent", "landlord", "rent"))
    n_vendors = int(rng.integers(3, 7))
    vendor_mass = rng.dirichlet(np.ones(n_vendors)) * monthly_exp * 0.30
    for v in range(n_vendors):
        day0 = int(rng.integers(0, 28))
        sid = f"vendor_{v:02d}"
        tol = float(np.exp(3 * (0.08 if family == "A" else 0.25)) - 1)  # a detector sets ~3 sd
        recurring.append({"series": sid, "counterparty": sid, "cadence": 30, "first_day": day0,
                          "expected": int(vendor_mass[v]), "tol": tol})
        for d in range(day0, DAYS, 30):
            amt = vendor_mass[v] * float(np.exp(rng.normal(0, 0.08 if family == "A" else 0.25)))
            debits.append(Debit(d, int(amt), "vendor", sid, sid))
    card_daily = monthly_exp * 0.18 / 30.4
    for d in range(DAYS):
        if rng.random() < 0.8:
            amt = card_daily / 0.8 * float(np.exp(rng.normal(0, 0.5)))
            debits.append(Debit(d, int(amt), "card", f"merchant_{int(rng.integers(0, 40)):02d}", None))
    debits.sort(key=lambda x: x.day)

    daily_out = monthly_exp / 30.4
    opening = int(buffer_days * daily_out)
    floor = int(daily_out * 3)  # owner wants roughly three days of spending kept in operating
    return Business(
        business_id=f"{family}{idx:04d}",
        family=family,
        industry=str(industry),
        buffer_days=buffer_days,
        split_share=split_share,
        split_targets={"tax": 0.30, "profit": 0.10, "owner_pay": 0.60},
        deposits=deposits.astype(np.int64),
        deposit_sources=sources,
        debits=debits,
        opening_operating=opening,
        floor=floor,
        recurring=recurring,
        invoices=invoices,
    )


def make_world(seed: int, n: int, family: str = "A") -> list[Business]:
    rng = np.random.default_rng(seed)
    return [make_business(rng, i, family) for i in range(n)]
