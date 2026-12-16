-- target: C7 (and C1). k amounts were loaded in the wrong unit (x100).
UPDATE transactions SET amount_cents = amount_cents * 100 WHERE txn_id IN (
  SELECT txn_id FROM transactions WHERE category IN ('card_settlement', 'card', 'invoice_payment') AND status = 'posted'
  ORDER BY hash(txn_id || '{seed}') LIMIT {k});
