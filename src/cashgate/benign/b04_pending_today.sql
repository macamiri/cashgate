-- A card authorisation from yesterday is still pending (normal). Must NOT close the gate.
INSERT INTO transactions
SELECT 'auth-' || txn_id, account_id, CAST((SELECT as_of FROM meta) AS DATE) - 1, NULL, amount_cents, 'pending',
       category, counterparty, source_feed, import_batch_id, 'auth-' || external_ref
FROM transactions WHERE category = 'card' AND status = 'posted' ORDER BY hash(txn_id || '{seed}') LIMIT 1;
