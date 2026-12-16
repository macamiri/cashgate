-- target: C5. k card authorisations from 10 days ago never posted.
INSERT INTO transactions
SELECT 'pend-' || txn_id, account_id, CAST((SELECT as_of FROM meta) AS DATE) - 10, NULL, amount_cents, 'pending',
       category, counterparty, source_feed, import_batch_id, external_ref || '-p'
FROM transactions WHERE category = 'card' AND status = 'posted'
ORDER BY hash(txn_id || '{seed}') LIMIT {k};
