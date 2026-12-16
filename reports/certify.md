
**Held-out businesses, same population (family A)**

| | static rule | guard, alpha 0.005 | guard, alpha 0.01 | guard, alpha 0.02 |
|---|---|---|---|---|
| lambda_hat (days of spending) | n/a | -2.0 | -2.5 | -3.0 |
| harm rate, average over businesses | 2.23% | 0.02% (UCB 0.21%) | 0.05% (UCB 0.28%) | 0.28% (UCB 0.68%) |
| declined scheduled payments per business-year | 2.93 | 0.07 | 0.10 | 0.28 |
| businesses with any decline | 32% | 3% | 4% | 9% |
| share of split let through | 100% | 90% | 90% | 91% |
| nights the owner is asked | 0% | 7.1% | 6.8% | 6.3% |
| catch-up owed (days of spending, mean) | 0 | 0.9 | 0.8 | 0.7 |
| G1 switched off: declines per business-year | n/a | 0.20 | 0.29 | 0.53 |

**Shifted population (family B)**

| | static rule | guard, alpha 0.005 | guard, alpha 0.01 | guard, alpha 0.02 |
|---|---|---|---|---|
| lambda_hat (days of spending) | n/a | -2.0 | -2.5 | -3.0 |
| harm rate, average over businesses | 5.79% | 0.70% (UCB 2.60%) | 1.08% (UCB 3.24%) | 1.34% (UCB 3.66%) |
| declined scheduled payments per business-year | 18.96 | 2.76 | 3.50 | 4.20 |
| businesses with any decline | 72% | 37% | 43% | 48% |
| share of split let through | 100% | 69% | 70% | 71% |
| nights the owner is asked | 0% | 25.7% | 25.1% | 24.4% |
| catch-up owed (days of spending, mean) | 0 | 6.4 | 6.0 | 5.5 |
| G1 switched off: declines per business-year | n/a | 3.15 | 3.95 | 5.07 |

Held out, alpha 0.005: the first 400 test businesses were looked at before the pool was enlarged. Counting both looks, the 97.5% upper bound on all 2000 is 0.25%; on the 1600 never looked at before, harm 0.015% (95% upper bound 0.24%).
