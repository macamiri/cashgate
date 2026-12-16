Target miss rate 10%; H = 14 days; 80 businesses per family.

| method | family A miss (mean, p10-p90 across businesses) | family B miss |
|---|---|---|
| B0 point forecast | 54.1% (46.2% to 62.1%) | 58.4% (50.7% to 64.6%) |
| B1 raw 10% quantile | 15.1% (8.8% to 20.9%) | 21.6% (12.9% to 28.8%) |
| B1 + delayed quantile tracker, eta 0.1 (used by the guard) | 11.6% (10.0% to 13.3%) | 13.5% (10.8% to 15.9%) |
| B1 + delayed ACI, gamma 0.01 | 12.1% (10.0% to 15.0%) | 13.3% (10.8% to 15.5%) |
| B1 + delayed ACI, gamma 0.05 | 11.0% (9.6% to 12.1%) | 11.1% (9.6% to 12.9%) |

Drift monitor (alpha_t < -0.455 after 30 decisions): alarms in 5% of family A business-years (threshold set on these same business-years, so in sample; the guard does not use this monitor), 20% of family B.
