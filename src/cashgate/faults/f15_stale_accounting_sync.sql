-- target: C2. The accounting sync stopped k days ago.
UPDATE feeds SET last_sync = last_sync - to_days({k}) WHERE feed_id = 'accounting_sync';
