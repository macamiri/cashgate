-- target: C1. k operating postings were attributed to the tax account.
UPDATE transactions SET account_id = replace(account_id, '-operating', '-tax') WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE status = 'posted' AND account_id LIKE '%-operating'
  ORDER BY hash(txn_id || '{seed}') LIMIT {k});
