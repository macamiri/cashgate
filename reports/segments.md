## Pre-registered (alpha 0.5%)

Segment thresholds at alpha 0.5%, delta 0.1 split four ways; buffer cut 25.1 days (calibration median); global lambda_hat -2.0.

| segment | calibration businesses | largest certifiable risk | lambda_hat |
|---|---|---|---|
| other, thin buffer | 193 | infeasible | -2.0 (fallback) |
| other, thick buffer | 249 | infeasible | -2.0 (fallback) |
| restaurant, thin buffer | 107 | infeasible | -2.0 (fallback) |
| restaurant, thick buffer | 51 | infeasible | -2.0 (fallback) |

**test**

| | global threshold | segment thresholds |
|---|---|---|
| harm rate, average over businesses | 0.02% | 0.02% |
| share of each split sent on time | 89.9% | 89.9% |
| nights the owner is asked | 7.1% | 7.1% |
| declined scheduled payments per business year | 0.07 | 0.07 |

**shift**

| | global threshold | segment thresholds |
|---|---|---|
| harm rate, average over businesses | 0.70% | 0.70% |
| share of each split sent on time | 69.5% | 69.5% |
| nights the owner is asked | 25.7% | 25.7% |
| declined scheduled payments per business year | 2.76 | 2.76 |

## Exploratory (alpha 2%, not pre-registered)

Segment thresholds at alpha 2.0%, delta 0.1 split four ways; buffer cut 25.1 days (calibration median); global lambda_hat -3.0.

| segment | calibration businesses | largest certifiable risk | lambda_hat |
|---|---|---|---|
| other, thin buffer | 193 | 0.019% | -0.5 |
| other, thick buffer | 249 | 0.149% | -4.5 |
| restaurant, thin buffer | 107 | infeasible | -3.0 (fallback) |
| restaurant, thick buffer | 51 | infeasible | -3.0 (fallback) |

**test**

| | global threshold | segment thresholds |
|---|---|---|
| harm rate, average over businesses | 0.28% | 0.09% |
| share of each split sent on time | 91.1% | 89.1% |
| nights the owner is asked | 6.3% | 7.7% |
| declined scheduled payments per business year | 0.28 | 0.09 |

**shift**

| | global threshold | segment thresholds |
|---|---|---|
| harm rate, average over businesses | 1.34% | 1.21% |
| share of each split sent on time | 71.1% | 69.5% |
| nights the owner is asked | 24.4% | 25.7% |
| declined scheduled payments per business year | 4.20 | 3.74 |

## How many businesses before anything can certify (zero observed harm)

| harm limit | one threshold, delta | four segments, delta / 4 each |
|---|---|---|
| 0.5% | 460 | 736 |
| 1.0% | 230 | 368 |
| 2.0% | 114 | 183 |

Largest calibration harm rate that still certifies at 0.5%: 600 businesses 0.031%, 5,000 businesses 0.302%, 50,000 businesses 0.442%.
