-- C7 sign and unit sanity: money moves in the direction its category says, at a plausible scale.
WITH typical AS (
    SELECT account_id, counterparty, median(abs(amount_cents)) AS med, COUNT(*) AS n
    FROM transactions GROUP BY account_id, counterparty
)
SELECT 'C7_sanity' AS check_id, t.account_id, COALESCE(t.posted_date, t.auth_date) AS ref_date,
       'sign: ' || t.category || ' ' || t.amount_cents || ' (' || t.txn_id || ')' AS detail
FROM transactions t
WHERE (t.category IN ('card_settlement', 'invoice_payment') AND t.amount_cents <= 0)
   OR (t.category IN ('payroll', 'rent', 'vendor', 'card', 'owner_draw') AND t.amount_cents >= 0)
UNION ALL
SELECT 'C7_sanity', t.account_id, COALESCE(t.posted_date, t.auth_date),
       'scale: ' || t.amount_cents || ' vs typical ' || CAST(ty.med AS BIGINT) || ' for ' || t.counterparty
FROM transactions t JOIN typical ty USING (account_id, counterparty)
WHERE ty.n >= 5 AND t.category NOT IN ('split_transfer', 'borrow_back', 'owner_draw')
  AND abs(t.amount_cents) > 20 * ty.med
