-- Payroll clears two days late (inside the 3-day tolerance). Must NOT close the gate.
CREATE OR REPLACE TEMP TABLE _old AS
SELECT * FROM transactions WHERE category = 'payroll' AND status = 'posted'
  AND posted_date BETWEEN (SELECT window_start FROM meta) + 20 AND CAST((SELECT as_of FROM meta) AS DATE) - 10
ORDER BY hash(txn_id || '{seed}') LIMIT 1;
DELETE FROM transactions WHERE txn_id IN (SELECT txn_id FROM _old);
DELETE FROM acct_sync WHERE external_ref IN (SELECT external_ref FROM _old);
UPDATE daily_balances SET
  closing_cents = closing_cents - (SELECT COALESCE(SUM(amount_cents), 0) FROM _old n WHERE n.account_id = daily_balances.account_id AND n.posted_date <= daily_balances.d),
  opening_cents = opening_cents - (SELECT COALESCE(SUM(amount_cents), 0) FROM _old n WHERE n.account_id = daily_balances.account_id AND n.posted_date < daily_balances.d);
CREATE OR REPLACE TEMP TABLE _new AS
SELECT txn_id, account_id, auth_date + 2 AS auth_date, posted_date + 2 AS posted_date, amount_cents, status, category,
       counterparty, source_feed, 'bank-' || strftime(posted_date + 2, '%Y%m%d') AS import_batch_id, external_ref FROM _old;
