-- target: C1. k reported closing balances are off by $10 to $10*k.
UPDATE daily_balances SET closing_cents = closing_cents + 1000 * {k} WHERE (account_id, d) IN (
  SELECT (account_id, d) FROM daily_balances ORDER BY hash(account_id || CAST(d AS VARCHAR) || '{seed}') LIMIT {k});
