-- target: C7 (and C1). k debits arrive with the wrong sign.
UPDATE transactions SET amount_cents = -amount_cents WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE category IN ('vendor', 'card', 'payroll') AND status = 'posted'
  ORDER BY hash(txn_id || '{seed}') LIMIT {k});
