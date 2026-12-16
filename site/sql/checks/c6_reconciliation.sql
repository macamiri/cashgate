-- C6 reconciliation: the bank and the accounting sync agree on every settled operating posting.
WITH m AS (SELECT CAST(as_of AS DATE) AS today FROM meta),
bank AS (
    SELECT t.external_ref, t.account_id, t.posted_date AS d, t.amount_cents
    FROM transactions t JOIN accounts a ON a.account_id = t.account_id AND a.role = 'operating', m
    WHERE t.status = 'posted' AND t.posted_date BETWEEN m.today - 30 AND m.today - 3
),
book AS (SELECT s.* FROM acct_sync s, m WHERE s.d BETWEEN m.today - 30 AND m.today - 3)
SELECT 'C6_reconciliation' AS check_id, COALESCE(bank.account_id, book.account_id) AS account_id,
       COALESCE(bank.d, book.d) AS ref_date,
       CASE WHEN book.external_ref IS NULL THEN 'in bank, missing from books: ' || bank.external_ref
            WHEN bank.external_ref IS NULL THEN 'in books, missing from bank: ' || book.external_ref
            ELSE 'amount differs: bank ' || bank.amount_cents || ' vs books ' || book.amount_cents END AS detail
FROM bank FULL OUTER JOIN book ON bank.external_ref = book.external_ref
WHERE bank.external_ref IS NULL OR book.external_ref IS NULL OR bank.amount_cents <> book.amount_cents
