-- target: C1. The latest day's import was cut off halfway (k = share of rows lost, in tenths).
DELETE FROM transactions WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE status = 'posted'
    AND posted_date = (SELECT MAX(posted_date) FROM transactions WHERE status = 'posted')
  ORDER BY hash(txn_id || '{seed}')
  LIMIT GREATEST(1, CAST({k} / 10.0 * (SELECT COUNT(*) FROM transactions WHERE status = 'posted'
        AND posted_date = (SELECT MAX(posted_date) FROM transactions WHERE status = 'posted')) AS BIGINT)));
