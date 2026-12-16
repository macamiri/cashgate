-- A real customer pays a large catch-up invoice (5x their typical payment). Must NOT close the gate.
CREATE OR REPLACE TEMP TABLE _new AS
SELECT 'big-' || txn_id AS txn_id, account_id, posted_date - 7 AS auth_date, posted_date - 7 AS posted_date,
       amount_cents * 5 AS amount_cents, status, category, counterparty, source_feed,
       'bank-' || strftime(posted_date - 7, '%Y%m%d') AS import_batch_id, 'big-' || external_ref AS external_ref
FROM transactions WHERE category IN ('invoice_payment', 'card_settlement') AND status = 'posted'
  AND posted_date > (SELECT window_start FROM meta) + 20
ORDER BY hash(txn_id || '{seed}') LIMIT 1;
