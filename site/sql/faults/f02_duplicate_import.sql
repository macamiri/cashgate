-- target: C4. k days of the bank feed are imported a second time under a new batch id.
INSERT INTO transactions
SELECT 'dup-' || txn_id, account_id, auth_date, posted_date, amount_cents, status, category, counterparty,
       source_feed, import_batch_id || '-retry', external_ref
FROM transactions WHERE posted_date IN (
  SELECT DISTINCT posted_date FROM transactions WHERE status = 'posted'
  ORDER BY hash(CAST(posted_date AS VARCHAR) || '{seed}') LIMIT {k});
