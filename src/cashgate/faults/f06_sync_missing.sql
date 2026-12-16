-- target: C6. The accounting sync dropped k recent postings.
DELETE FROM acct_sync WHERE external_ref IN (
  SELECT external_ref FROM acct_sync WHERE d >= CAST((SELECT as_of FROM meta) AS DATE) - 30
  ORDER BY hash(external_ref || '{seed}') LIMIT {k});
