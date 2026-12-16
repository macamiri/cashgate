"""Turn a recorded engine run into the bank-side ledger a guard would actually see.

The ledger is the bank's record of events. Card debits post the day after they are
authorised, the last day's card debits are still pending, the accounting sync lags two days, and
daily balances are computed from posted transactions only.
"""

from __future__ import annotations

import datetime as dt
from importlib import resources

import duckdb
import numpy as np

from .engine import run, static_rule
from .world import Business

DAY0 = dt.date(2025, 1, 6)  # a Monday
WINDOW_DAYS = 120
ROLES = ("operating", "tax", "profit", "owner_pay")


def day_to_date(day: int) -> dt.date:
    return DAY0 + dt.timedelta(days=day)


def schema_sql() -> str:
    return resources.files("cashgate").joinpath("schema.sql").read_text()


def build_ledger(b: Business, as_of_day: int, con: duckdb.DuckDBPyConnection | None = None) -> duckdb.DuckDBPyConnection:
    """Load one business's bank-side ledger, as seen at 06:00 on `as_of_day`, into DuckDB."""
    r = run(b, static_rule(), record=True, stop=as_of_day + 1)
    con = con or duckdb.connect()
    con.execute(schema_sql())
    as_of = dt.datetime.combine(day_to_date(as_of_day), dt.time(6, 0))
    w0 = as_of_day - WINDOW_DAYS + 1
    acct = {role: f"{b.business_id}-{role}" for role in ROLES}

    rows = []
    for i, e in enumerate(r.ledger):
        auth = e["day"]
        if e["category"] == "card":
            posted = auth + 1
        else:
            posted = auth
        if auth < w0:
            continue
        declined = e.get("status") == "declined"
        pending = posted > as_of_day - 1 and not declined  # today's activity has not posted at 06:00
        if e["category"] != "card" and auth == as_of_day:
            continue  # today's non-card activity has not happened yet at 06:00
        rows.append({
            "txn_id": f"t{i:07d}",
            "account_id": acct[e["account"]],
            "auth_date": day_to_date(auth),
            "posted_date": None if (pending or declined) else day_to_date(posted),
            "amount_cents": e["amount"],
            "status": "declined" if declined else "pending" if pending else "posted",
            "category": e["category"],
            "counterparty": e["counterparty"],
            "source_feed": "bank",
            "import_batch_id": f"bank-{day_to_date(posted):%Y%m%d}",
            "external_ref": f"{b.business_id}-{e['ref']}-{i}",
        })
    cols = list(rows[0].keys())
    data = {c: np.array([row[c] for row in rows], dtype=object) for c in cols}
    data["amount_cents"] = data["amount_cents"].astype(np.int64)
    con.execute("INSERT INTO transactions SELECT txn_id, account_id, auth_date::DATE, posted_date::DATE, "
                "amount_cents, status, category, counterparty, source_feed, import_batch_id, external_ref FROM data")

    # Daily balances from posted activity. Opening balance on the window's first day comes from the
    # full pre-window history, so continuity can be checked inside the window.
    pre = {role: 0 for role in ROLES}
    pre["operating"] = b.opening_operating
    for e in r.ledger:
        posted = e["day"] + (1 if e["category"] == "card" else 0)
        if posted < w0 and e.get("status", "posted") == "posted":
            pre[e["account"]] += e["amount"]
    con.execute("""
        INSERT INTO daily_balances
        WITH days AS (SELECT unnest(generate_series(?::DATE, ?::DATE, INTERVAL 1 DAY))::DATE AS d),
        acc AS (SELECT * FROM (VALUES {}) v(account_id, pre_cents)),
        flows AS (SELECT account_id, posted_date AS d, SUM(amount_cents) AS amt
                  FROM transactions WHERE status = 'posted' GROUP BY ALL),
        grid AS (SELECT a.account_id, a.pre_cents, days.d, COALESCE(f.amt, 0) AS amt
                 FROM acc a CROSS JOIN days LEFT JOIN flows f ON f.account_id = a.account_id AND f.d = days.d)
        SELECT account_id, d,
               pre_cents + SUM(amt) OVER w - amt AS opening_cents,
               pre_cents + SUM(amt) OVER w AS closing_cents
        FROM grid WINDOW w AS (PARTITION BY account_id ORDER BY d ROWS UNBOUNDED PRECEDING)
    """.format(", ".join(f"('{acct[k]}', {v})" for k, v in pre.items())),
        [day_to_date(w0), day_to_date(as_of_day - 1)])

    con.execute("INSERT INTO meta VALUES (?, ?, ?)", [b.business_id, as_of, day_to_date(w0)])
    con.executemany("INSERT INTO accounts VALUES (?, ?, ?)",
                    [[acct[k], k, b.floor if k == "operating" else 0] for k in ROLES])
    con.executemany(
        "INSERT INTO recurring_series VALUES (?, ?, ?, ?, ?, ?, ?)",
        [[s["series"], acct["operating"], s["counterparty"], s["cadence"], day_to_date(s["first_day"]),
          s["expected"], max(s["tol"], 0.0)] for s in b.recurring])
    con.executemany("INSERT INTO feeds VALUES (?, ?, ?)", [
        ["bank", as_of - dt.timedelta(hours=2), 26],
        ["accounting_sync", as_of - dt.timedelta(hours=30), 50],
    ])
    con.execute("""
        INSERT INTO acct_sync
        SELECT external_ref, account_id, posted_date, amount_cents FROM transactions
        WHERE status = 'posted' AND account_id = ? AND posted_date <= ?::DATE
    """, [acct["operating"], day_to_date(as_of_day - 2)])
    return con
