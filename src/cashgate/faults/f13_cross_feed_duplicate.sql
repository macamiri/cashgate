-- target: C4. k postings arrive twice, once from the bank and once from a CSV upload with a different reference.
INSERT INTO transactions
SELECT 'csv-' || txn_id, account_id, auth_date, posted_date, amount_cents, status, category, counterparty,
       'csv_upload', 'csv-' || CAST(posted_date AS VARCHAR), 'csv-' || external_ref
FROM transactions WHERE status = 'posted' AND account_id LIKE '%-operating'
ORDER BY hash(txn_id || '{seed}') LIMIT {k};
