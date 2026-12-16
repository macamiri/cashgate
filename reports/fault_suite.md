| fault | k=1 | k=3 | k=10 | intended check fired (k=3) |
|---|---|---|---|---|
| f01_dropped_transactions | 100% | 100% | 100% | 100% |
| f02_duplicate_import | 100% | 100% | 100% | 100% |
| f03_stale_feed | 0% | 100% | 100% | 100% |
| f04_stale_pending | 100% | 100% | 100% | 100% |
| f05_sync_amount_mismatch | 95% | 100% | 100% | 100% |
| f06_sync_missing | 95% | 100% | 100% | 100% |
| f07_sign_flip | 100% | 100% | 100% | 100% |
| f08_unit_error | 100% | 100% | 100% | 98% |
| f09_balance_drift | 100% | 100% | 100% | 100% |
| f10_missing_recurring | 86% | 97% | 100% | 97% |
| f11_partial_day | 100% | 100% | 100% | 100% |
| f12_future_dated | 100% | 100% | 100% | 100% |
| f13_cross_feed_duplicate | 100% | 100% | 100% | 100% |
| f14_misrouted_account | 100% | 100% | 100% | 100% |
| f15_stale_accounting_sync | 100% | 100% | 100% | 100% |
| f18_swapped_payer | 42% | 59% | 76% | 58% |

Blind-spot probes (faults built to slip past the checks; caught only by luck):
| probe | k=1 | k=3 | k=10 |
|---|---|---|---|
| f16_offsetting_errors | 51% | 76% | 98% |
| f17_mislabelled_counterparty | 0% | 0% | 0% |

Businesses: 59 (excluded 1 whose clean ledger already failed G1).
Overall recall 94.8% -> gate OK. Over the 15 faults that target a gate-closing check (f18 excluded), the gate closed on 97.2%. Planted always-pass gate recall 0.0% -> BROKEN (must be BROKEN).
False alarms on benign changes (gate closed): b01_large_invoice 0%, b02_new_vendor 0%, b03_recurring_two_days_late 0%, b04_pending_today 0%
Advisory flags on benign changes (gate stays open): b01_large_invoice 10%, b02_new_vendor 0%, b03_recurring_two_days_late 0%, b04_pending_today 0%
