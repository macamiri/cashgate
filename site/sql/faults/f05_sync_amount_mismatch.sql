-- target: C6. The accounting sync recorded k recent postings with the wrong amount.
UPDATE acct_sync SET amount_cents = amount_cents + 1000 WHERE external_ref IN (
  SELECT external_ref FROM acct_sync WHERE d >= CAST((SELECT as_of FROM meta) AS DATE) - 30
  ORDER BY hash(external_ref || '{seed}') LIMIT {k});
