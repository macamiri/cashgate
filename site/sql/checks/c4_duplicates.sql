-- C4 duplicate imports: one external reference seen twice, or the same posting arriving in two batches.
SELECT 'C4_duplicates' AS check_id, MIN(account_id) AS account_id, MIN(posted_date) AS ref_date,
       'external_ref ' || external_ref || ' appears ' || COUNT(*) || ' times' AS detail
FROM transactions GROUP BY external_ref HAVING COUNT(*) > 1
UNION ALL
SELECT 'C4_duplicates', account_id, posted_date,
       'same posting in ' || COUNT(DISTINCT import_batch_id) || ' batches: ' || counterparty || ' ' || amount_cents
FROM transactions WHERE status = 'posted'
GROUP BY account_id, posted_date, amount_cents, counterparty
HAVING COUNT(DISTINCT import_batch_id) > 1
