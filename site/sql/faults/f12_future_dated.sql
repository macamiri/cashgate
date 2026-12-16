-- target: C2. k postings are dated after the as-of time (clock or timezone error).
UPDATE transactions SET posted_date = CAST((SELECT as_of FROM meta) AS DATE) + {k} WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE status = 'posted' ORDER BY hash(txn_id || '{seed}') LIMIT 1);
