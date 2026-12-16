-- shared tail: post the rows in _new consistently (transactions, balances, accounting sync).
INSERT INTO transactions SELECT * FROM _new;
INSERT INTO acct_sync SELECT external_ref, account_id, posted_date, amount_cents FROM _new
  WHERE posted_date <= CAST((SELECT as_of FROM meta) AS DATE) - 2;
UPDATE daily_balances SET
  closing_cents = closing_cents + (SELECT COALESCE(SUM(amount_cents), 0) FROM _new n WHERE n.account_id = daily_balances.account_id AND n.posted_date <= daily_balances.d),
  opening_cents = opening_cents + (SELECT COALESCE(SUM(amount_cents), 0) FROM _new n WHERE n.account_id = daily_balances.account_id AND n.posted_date < daily_balances.d);
