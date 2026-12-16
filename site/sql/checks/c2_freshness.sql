-- C2 freshness: every feed synced within its allowed lag, and nothing is dated in the future.
SELECT 'C2_freshness' AS check_id, feed_id AS account_id, CAST(last_sync AS DATE) AS ref_date,
       'last sync ' || CAST(last_sync AS VARCHAR) || ' older than ' || max_lag_hours || 'h' AS detail
FROM feeds, meta
WHERE last_sync < meta.as_of - to_hours(max_lag_hours)
UNION ALL
SELECT 'C2_freshness', account_id, posted_date, 'posted after as_of: ' || txn_id
FROM transactions, meta
WHERE posted_date >= CAST(meta.as_of AS DATE)
