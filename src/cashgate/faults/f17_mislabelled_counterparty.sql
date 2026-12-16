-- target: none (blind-spot probe). k card postings carry the wrong merchant name; amounts and balances are right.
UPDATE transactions SET counterparty = 'merchant_unknown' WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE status = 'posted' AND category = 'card'
  ORDER BY hash(txn_id || '{seed}') LIMIT {k});
