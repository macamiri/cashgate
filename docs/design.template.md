# Production design

How cashgate would run at a small business banking provider that already has automatic split rules, a warehouse, and a DuckDB engine per business in the browser. Measured numbers come from `reports/runtime.json` and are filled in by `scripts/render_docs.py`; everything else is a design choice, stated as one.

## 1. What runs where

| when | where | what | output |
|---|---|---|---|
| continuously | bank feed and accounting sync | postings, declined attempts, sync status | ledger tables per business |
| 00:30 to 01:45 | warehouse batch | G1: the same SQL checks as the browser, one receipt per business | `g1_receipts` |
| 00:30 to 01:45 | warehouse batch | G2: simulate 14 days, apply the learned forecaster, read the tracker offset | bound per route |
| 00:30 to 01:45 | warehouse batch | router: first route whose bound clears the certified threshold | `guard_decisions` |
| next day, as each deposit lands | rule engine | executes the split with the decided fraction; the catch up sweep runs once, on the first deposit | transfers |
| daily | warehouse batch | reveal outcomes that are 14 days old; label harm by replaying the rule engine from that night's saved state with the night's move held back; update the tracker; when a business's 30 day monitoring period has been revealed, add its harm share to the monitor | `guard_outcomes`, nightly state snapshot, monitor state |
| on demand | owner's browser | re-runs G1 on the owner's own data and shows the receipt | the same receipt id |

A Split incoming deposits rule moves money the moment each deposit lands, so the nightly decision is a standing fraction for the next day's deposits. (The simulator batches each day's split at 02:00 instead, which keeps the plain rule's money in the operating account up to a day longer.) Profit First rules, which cap an Income account and allocate the excess (operating expenses included), and rules on the Instant frequency need a different action and are out of scope. A maximum balance rule or owner draw on the bill account must count held money as owed and leave it in place; the certified result assumes this (reports/sensitivity.md shows what happens if it does not).

The rule engine treats the guard as advice with a default: when no decision row exists for a business and night, the split runs exactly as the owner configured it. A failure of the guard (no batch, or a kill switch) therefore returns the business to today's behaviour. A failed data check is different: the guard writes a decision row that pauses that night's split and asks the owner. It never invents a transfer.

## 2. Data model

```
guard_decisions(business_id, night, route, let_fraction, sweep_cents,
                bound_let, bound_half, bound_hold, tracker_offset,
                lambda, certificate_id, g1_receipt_id, forecaster_version, reason)
guard_outcomes(business_id, night, moved_cents, first_decline_day, shortfall_cents,
               harm_label, revealed_on)
g1_receipts(receipt_id, business_id, as_of, ledger_digest, code_version, passed, violations_json)
certificates(certificate_id, alpha, delta, lambda_hat, n_businesses, cal_risk, p_value,
             population_definition, created_on, expires_on)
owed_balances(business_id, target_account, owed_cents, oldest_owed_night)
```

Every decision points to the receipt it relied on and the certificate it acted under, so any night can be audited and replayed.

## 3. Rollout

1. Shadow mode. The guard writes decisions but the rule engine ignores them. Outcomes are labelled by replaying the rule engine over the logged flows. After one quarter, Learn then Test certifies a threshold on the provider's own businesses. The feasibility table in `reports/segments.md` sets the sample size: at a 0.5% limit, about 460 businesses with zero observed harm are needed before anything certifies, and the certifiable empirical risk approaches the limit only in the tens of thousands.
2. Suggestions. The existing shortfall warning gains a "hold tonight's split" button. Approval and override rates are logged.
3. Bounded autonomy. Opt in, randomized by business, with caps: at most a set share of a split held per night, at most a set number of days a dollar may stay owed, and holds near a tax due date limited. Guardrails: declined payments, reversals, support contacts, money owed.

## 4. Failure modes

| failure | detection | response |
|---|---|---|
| a feed is stale or a check fails | G1 for that business | pause the split, ask the owner, show the receipt |
| many businesses fail G1 at once (a feed outage) | share of failed receipts above a set level | pause the guard globally; rules run as configured |
| forecaster artifact missing or fails to load | batch health check | fall back to the per business simulation forecaster, which needs no artifact |
| tracker state lost | missing offset | rebuild from the last 120 days of `guard_outcomes`, as the warm up does |
| monitor alarm | e-process above 1/delta | switch to the fallback threshold, page the owning team, open a review |
| batch misses its 01:45 deadline | no decision row | rule runs as configured for that night |
| certificate expires or the population drifts | `expires_on`, monitor | recertify from the latest shadow logs |

## 5. Kill switches

Per business (the owner's toggle), per segment, and global. All three default to "rules run as configured".

## 6. Compute

Measured single threaded on an {{rt_machine}} laptop, median over businesses and nights:

| step | measured cost |
|---|---|
| G1, seven SQL checks plus the advisory C8, one business | {{rt_g1}} ms |
| forecast, 200 paths over 14 days, one business-night | {{rt_sim}} ms |
| learned forecaster, features plus prediction, one business-night | {{rt_learned}} ms |

At that rate, all three steps for 150,000 businesses need about {{rt_core_hours}} core hours a night, so a modest worker pool clears the batch well inside the overnight window. The batch is embarrassingly parallel across businesses.

## 7. What stays private

Ledger data never leaves the provider. Receipts hold a digest of the ledger and the violations found, never the ledger itself. The learned forecaster is trained on derived features in units of each business's own daily spending, so the model holds no raw balances.
