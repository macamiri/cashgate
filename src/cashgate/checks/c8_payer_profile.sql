-- C8 payer profile: a learned check. For each business, a Gaussian naive Bayes model of
-- log(payment amount) per paying customer, fitted from the ledger itself. Each invoice payment is
-- scored against every customer: score = log-likelihood under the best other customer minus the
-- log-likelihood under the labelled one, with the payment left out of its own customer's fit.
-- A high score means the payment looks like it came from someone else. The threshold is set by
-- split conformal on clean ledgers of a separate seed (scripts/calibrate_c8.py): on average over that
-- calibration draw, at most 2% of clean ledgers from the same population trip it at a single check.
-- A payment is scored only when its labelled customer has at least 5 other payments; every other
-- customer with at least 5 payments is a candidate.
WITH p AS (
    SELECT txn_id, account_id, counterparty AS c, ln(amount_cents::DOUBLE) AS x, posted_date
    FROM transactions WHERE status = 'posted' AND category = 'invoice_payment' AND amount_cents > 0
),
s AS (
    SELECT account_id, c, COUNT(*) AS n, SUM(x) AS sx, SUM(x * x) AS sxx FROM p GROUP BY account_id, c
),
own AS (   -- leave-one-out fit of the labelled customer
    SELECT p.txn_id, p.account_id, p.c, p.x, p.posted_date, s.n - 1 AS m,
           (s.sx - p.x) / (s.n - 1) AS mu,
           greatest(sqrt(greatest((s.sxx - p.x * p.x) / (s.n - 1) - power((s.sx - p.x) / (s.n - 1), 2), 0)), 0.1) AS sd
    FROM p JOIN s ON s.account_id = p.account_id AND s.c = p.c
    WHERE s.n - 1 >= 5
),
other AS (  -- full fit of every other customer
    SELECT o.txn_id, max(-ln(sd2) - power(o.x - mu2, 2) / (2 * sd2 * sd2)) AS ll_best_other
    FROM own o JOIN (
        SELECT account_id, c, sx / n AS mu2, greatest(sqrt(greatest(sxx / n - power(sx / n, 2), 0)), 0.1) AS sd2
        FROM s WHERE n >= 5) t ON t.account_id = o.account_id AND t.c <> o.c
    GROUP BY o.txn_id
),
scored AS (
    SELECT own.*, other.ll_best_other - (-ln(own.sd) - power(own.x - own.mu, 2) / (2 * own.sd * own.sd)) AS score
    FROM own JOIN other USING (txn_id)
)
SELECT 'C8_payer_profile' AS check_id, account_id, posted_date AS ref_date,
       'payment ' || txn_id || ' labelled ' || c || ' fits another customer better (score '
       || CAST(round(score, 2) AS VARCHAR) || ')' AS detail
FROM scored
WHERE score > 16.62  -- threshold: scripts/calibrate_c8.py
