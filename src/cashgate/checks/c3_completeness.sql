-- C3 completeness: every expected recurring item in the window has a matching posted debit.
-- A missing item is a failure. Absent is never zero. A declined attempt counts as present: the bill
-- was presented, so the data is complete, and the decline itself is the forecast's business.
WITH m AS (SELECT CAST(as_of AS DATE) AS today, window_start FROM meta),
expected AS (
    SELECT r.*, unnest(generate_series(r.first_date, m.today - 4, to_days(r.cadence_days)))::DATE AS due
    FROM recurring_series r, m
)
SELECT 'C3_completeness' AS check_id, e.account_id, e.due AS ref_date,
       'expected ' || e.series_id || ' ~' || e.expected_cents || ' around ' || CAST(e.due AS VARCHAR) || ' not found' AS detail
FROM expected e, m
WHERE e.due >= m.window_start + 3
  AND NOT EXISTS (
    SELECT 1 FROM transactions t
    WHERE t.account_id = e.account_id AND t.counterparty = e.counterparty AND t.status IN ('posted', 'declined')
      AND COALESCE(t.posted_date, t.auth_date) BETWEEN e.due - 3 AND e.due + 3
      AND abs(-t.amount_cents - e.expected_cents) <= e.tolerance_pct * e.expected_cents + 1
  )
