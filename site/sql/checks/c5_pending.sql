-- C5 stale pending: an authorisation that has not posted after 5 days makes the available balance unknowable.
SELECT 'C5_pending' AS check_id, account_id, auth_date AS ref_date,
       'pending since ' || CAST(auth_date AS VARCHAR) || ': ' || txn_id AS detail
FROM transactions, meta
WHERE status = 'pending' AND auth_date < CAST(meta.as_of AS DATE) - 5
