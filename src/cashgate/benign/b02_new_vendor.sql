-- A one-off payment to a vendor never seen before. Must NOT close the gate.
CREATE OR REPLACE TEMP TABLE _new AS
SELECT 'new-' || txn_id AS txn_id, account_id, posted_date AS auth_date, posted_date,
       -50000::BIGINT AS amount_cents, 'posted' AS status, 'vendor' AS category, 'one_off_contractor' AS counterparty,
       source_feed, import_batch_id, 'new-' || external_ref AS external_ref
FROM transactions WHERE category = 'vendor' AND status = 'posted'
  AND posted_date BETWEEN (SELECT window_start FROM meta) + 20 AND CAST((SELECT as_of FROM meta) AS DATE) - 10
ORDER BY hash(txn_id || '{seed}') LIMIT 1;
