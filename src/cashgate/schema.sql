-- cashgate ledger schema. Money is BIGINT cents. No uniqueness constraints on purpose:
-- the data-trust checks must find duplicates, not the database.
CREATE TABLE meta (business_id VARCHAR, as_of TIMESTAMP, window_start DATE);
CREATE TABLE accounts (account_id VARCHAR, role VARCHAR, floor_cents BIGINT);
CREATE TABLE transactions (
    txn_id VARCHAR, account_id VARCHAR, auth_date DATE, posted_date DATE,
    amount_cents BIGINT, status VARCHAR, category VARCHAR, counterparty VARCHAR,
    source_feed VARCHAR, import_batch_id VARCHAR, external_ref VARCHAR
);
CREATE TABLE daily_balances (account_id VARCHAR, d DATE, opening_cents BIGINT, closing_cents BIGINT);
CREATE TABLE recurring_series (
    series_id VARCHAR, account_id VARCHAR, counterparty VARCHAR, cadence_days INTEGER,
    first_date DATE, expected_cents BIGINT, tolerance_pct DOUBLE
);
CREATE TABLE feeds (feed_id VARCHAR, last_sync TIMESTAMP, max_lag_hours INTEGER);
CREATE TABLE acct_sync (external_ref VARCHAR, account_id VARCHAR, d DATE, amount_cents BIGINT);
