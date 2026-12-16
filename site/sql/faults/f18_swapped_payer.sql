-- target: C8. k invoice payments are credited to a different known customer of the same business
-- (a payer-matching error). Amounts and balances are right, so C1 to C7 cannot see it, but the
-- forecast's per-customer time-to-pay curves are fitted on these labels.
UPDATE transactions SET counterparty = (
    SELECT o.counterparty FROM transactions o
    WHERE o.account_id = transactions.account_id AND o.category = 'invoice_payment' AND o.status = 'posted'
      AND o.counterparty <> transactions.counterparty
    GROUP BY o.counterparty HAVING COUNT(*) >= 5
    ORDER BY hash(o.counterparty || transactions.txn_id || '{seed}') LIMIT 1)
WHERE txn_id IN (
    SELECT txn_id FROM transactions WHERE status = 'posted' AND category = 'invoice_payment'
    ORDER BY hash(txn_id || '{seed}') LIMIT {k})
  AND EXISTS (
    SELECT 1 FROM transactions o WHERE o.account_id = transactions.account_id AND o.category = 'invoice_payment'
      AND o.counterparty <> transactions.counterparty GROUP BY o.counterparty HAVING COUNT(*) >= 5);
