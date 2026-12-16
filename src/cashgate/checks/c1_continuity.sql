-- C1 continuity: opening + posted activity = closing, and today's opening = yesterday's closing.
WITH flows AS (
    SELECT account_id, posted_date AS d, SUM(amount_cents) AS amt
    FROM transactions WHERE status = 'posted' GROUP BY account_id, posted_date
), b AS (
    SELECT db.*, COALESCE(f.amt, 0) AS amt,
           LAG(closing_cents) OVER (PARTITION BY db.account_id ORDER BY db.d) AS prev_close
    FROM daily_balances db LEFT JOIN flows f ON f.account_id = db.account_id AND f.d = db.d
)
SELECT 'C1_continuity' AS check_id, account_id, d AS ref_date,
       'opening ' || opening_cents || ' + activity ' || amt || ' != closing ' || closing_cents
       || CASE WHEN prev_close IS NOT NULL AND prev_close <> opening_cents
               THEN '; opening != prior closing ' || prev_close ELSE '' END AS detail
FROM b
WHERE opening_cents + amt <> closing_cents
   OR (prev_close IS NOT NULL AND prev_close <> opening_cents)
UNION ALL
-- posted activity on a day with no balance row cannot be checked, so it fails
SELECT 'C1_continuity', f.account_id, f.d, 'posted activity with no balance row'
FROM flows f LEFT JOIN daily_balances db ON db.account_id = f.account_id AND db.d = f.d
WHERE db.d IS NULL AND f.d >= (SELECT window_start FROM meta)
