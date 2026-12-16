-- target: C3. k recurring debits never arrived, and balances are consistent with that (only completeness can see it).
CREATE OR REPLACE TEMP TABLE _gone AS
  SELECT t.* FROM transactions t JOIN recurring_series r ON r.counterparty = t.counterparty AND r.account_id = t.account_id
  WHERE t.status = 'posted' AND t.posted_date >= (SELECT window_start FROM meta) + 10
    AND t.posted_date <= CAST((SELECT as_of FROM meta) AS DATE) - 5
  ORDER BY hash(t.txn_id || '{seed}') LIMIT {k};
DELETE FROM transactions WHERE txn_id IN (SELECT txn_id FROM _gone);
DELETE FROM acct_sync WHERE external_ref IN (SELECT external_ref FROM _gone);
UPDATE daily_balances SET
  closing_cents = closing_cents - (SELECT COALESCE(SUM(amount_cents), 0) FROM _gone g WHERE g.account_id = daily_balances.account_id AND g.posted_date <= daily_balances.d),
  opening_cents = opening_cents - (SELECT COALESCE(SUM(amount_cents), 0) FROM _gone g WHERE g.account_id = daily_balances.account_id AND g.posted_date < daily_balances.d);
