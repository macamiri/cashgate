-- target: none (blind-spot probe). k pairs of same-day operating postings swap amounts, so every daily total still balances.
CREATE OR REPLACE TEMP TABLE _pairs AS
WITH ranked AS (
  SELECT txn_id, posted_date, amount_cents,
         row_number() OVER (PARTITION BY posted_date ORDER BY hash(txn_id || '{seed}')) AS rn
  FROM transactions WHERE status = 'posted' AND account_id LIKE '%-operating' AND amount_cents < 0
    AND category IN ('vendor', 'card')
), pairs AS (
  SELECT a.txn_id AS t1, b.txn_id AS t2, a.amount_cents AS a1, b.amount_cents AS a2
  FROM ranked a JOIN ranked b ON a.posted_date = b.posted_date AND a.rn = 1 AND b.rn = 2
  ORDER BY hash(a.txn_id || '{seed}') LIMIT {k}
)
SELECT t1 AS txn_id, a2 AS new_amount FROM pairs UNION ALL SELECT t2, a1 FROM pairs;
UPDATE transactions SET amount_cents = (SELECT new_amount FROM _pairs p WHERE p.txn_id = transactions.txn_id)
WHERE txn_id IN (SELECT txn_id FROM _pairs);
