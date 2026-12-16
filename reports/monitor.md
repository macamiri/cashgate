Monitor: alpha 0.005, false-alarm level 0.05 overall (0.0304 in year 1); one label per business (its harm share over one of 11 periods of 30 days); guard lambda -2.0, fallback -1.0 (days of spending).

| fleet | businesses | monitor fired | mean period label | harm rate per business, no fallback | with fallback | declines per business-year, no fallback | with fallback |
|---|---|---|---|---|---|---|---|
| test_A | 400 | no alarm | 0.00% | 0.02% | n/a | 0.08 | n/a |
| shift_B | 300 | no alarm | 1.10% | 0.70% | n/a | 2.76 | n/a |

Detection at larger fleets (labels resampled from the shifted fleet's per-business period labels, rescaled to a mean period label of k x alpha, capped at 1 per label so the realised mean is shown; one label per business per year in the same periods; share fired within a year, median days to alarm). The rate is in the monitor's unit, the mean period label, not the yearly per-business harm rate:

| mean period label | 1,000 businesses | 10,000 businesses | 100,000 businesses |
|---|---|---|---|
| 1 x alpha (0.50%) | 0.5%, 163 days | 1.0%, 268 days | 0.0% |
| 1.5 x alpha (0.75%) | 13.0%, 253 days | 95.0%, 163 days | 100.0%, 43 days |
| 2 x alpha (1.00%) | 36.5%, 223 days | 100.0%, 73 days | 100.0%, 43 days |
| 3 x alpha (1.38%) | 76.5%, 193 days | 100.0%, 43 days | 100.0%, 43 days |
