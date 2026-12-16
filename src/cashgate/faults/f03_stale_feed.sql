-- target: C2. The bank feed stopped syncing k days ago.
UPDATE feeds SET last_sync = last_sync - to_days({k}) WHERE feed_id = 'bank';
