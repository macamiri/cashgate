**Held-out businesses (family A)**, alpha 0.005

| | plain rule | shipped guard | point forecast, same gates | owner draw takes held money |
|---|---|---|---|---|
| threshold (days of spending) | n/a | -2.0 | -0.5 | 2.5 |
| harm rate (95% upper bound) | 2.23% | 0.02% (0.21%) | 0.02% (0.21%) | 0.01% (0.18%) |
| declines per business-year | 2.93 | 0.07 | 0.06 | 0.38 |
| businesses with any decline | 32% | 2.5% | 2.3% | 8.5% |
| share of split let through | 100% | 89.9% | 90.0% | 75.6% |
| nights the owner is asked | 0% | 7.1% | 6.6% | 21.3% |

**Shifted population (family B)**, alpha 0.005

| | plain rule | shipped guard | point forecast, same gates | owner draw takes held money |
|---|---|---|---|---|
| threshold (days of spending) | n/a | -2.0 | -0.5 | 2.5 |
| harm rate (95% upper bound) | 5.79% | 0.70% (2.60%) | 0.89% (2.93%) | 0.04% (1.18%) |
| declines per business-year | 18.96 | 2.76 | 3.53 | 3.01 |
| businesses with any decline | 72% | 36.7% | 37.7% | 24.0% |
| share of split let through | 100% | 69.5% | 71.0% | 54.4% |
| nights the owner is asked | 0% | 25.7% | 23.8% | 42.5% |

point forecast, same gates: lowest calibration harm rate 0.00%, against 0.031% needed to certify with 600 businesses. At the shipped threshold (-2.0): declines per business-year 0.24 held out, 6.68 shifted; harm rate 0.16% held out; share let through 91.7%; asked 5.6%.

owner draw takes held money: lowest calibration harm rate 0.00%, against 0.031% needed to certify with 600 businesses. At the shipped threshold (-2.0): declines per business-year 0.82 held out, 4.20 shifted; harm rate 0.29% held out; share let through 86.2%; asked 11.2%.

In the owner draw arm the guard counts money held before a draw only until the draw.

Owner draw arm, plain rule under the same engine: harm rate 1.82% held out, 5.29% shifted (declines unchanged: 2.93, 18.96). The plain rule column above uses the default engine.

Owner draw arm, confirmation on a fresh calibration pool (family A, seed 5400, 600 businesses): threshold 2.0; held out harm rate 0.01% (95% upper bound 0.20%), declines 0.38, share let through 76.8%, asked 20.1%.
