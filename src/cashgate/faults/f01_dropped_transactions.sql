-- target: C1. The feed silently loses k posted operating transactions; the bank's balances still include them.
DELETE FROM transactions WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE status = 'posted' AND account_id LIKE '%-operating'
  ORDER BY hash(txn_id || '{seed}') LIMIT {k});
