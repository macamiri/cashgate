
**Held-out businesses, same population (family A)**

| | static rule | guard, alpha 0.005 | guard, alpha 0.01 | guard, alpha 0.02 |
|---|---|---|---|---|
| lambda_hat (days of spending) | n/a | -2.0 | -3.0 | -3.0 |
| harm rate, average over businesses | 2.23% | 0.02% (UCB 0.21%) | 0.21% (UCB 0.57%) | 0.21% (UCB 0.57%) |
| declined scheduled payments per business-year | 2.93 | 0.07 | 0.26 | 0.26 |
| businesses with any decline | 32% | 3% | 8% | 8% |
| share of split let through | 100% | 90% | 91% | 91% |
| nights the owner is asked | 0% | 6.7% | 6.0% | 6.0% |
| catch-up owed (days of spending, mean) | 0 | 0.9 | 0.7 | 0.7 |
| G1 switched off: declines per business-year | n/a | 0.19 | 0.48 | 0.48 |

**Shifted population (family B)**

| | static rule | guard, alpha 0.005 | guard, alpha 0.01 | guard, alpha 0.02 |
|---|---|---|---|---|
| lambda_hat (days of spending) | n/a | -2.0 | -3.0 | -3.0 |
| harm rate, average over businesses | 5.79% | 0.60% (UCB 2.43%) | 1.33% (UCB 3.65%) | 1.33% (UCB 3.65%) |
| declined scheduled payments per business-year | 18.96 | 2.71 | 4.16 | 4.16 |
| businesses with any decline | 72% | 36% | 50% | 50% |
| share of split let through | 100% | 70% | 72% | 72% |
| nights the owner is asked | 0% | 24.8% | 23.5% | 23.5% |
| catch-up owed (days of spending, mean) | 0 | 6.4 | 5.5 | 5.5 |
| G1 switched off: declines per business-year | n/a | 3.02 | 4.74 | 4.74 |

Held out, alpha 0.005: the first 400 test businesses were looked at before the pool was enlarged. Counting both looks, the 97.5% upper bound on all 2000 is 0.24%; on the 1600 never looked at before, harm 0.02% (95% upper bound 0.25%).
