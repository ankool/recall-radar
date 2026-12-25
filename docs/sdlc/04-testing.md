# 4. Testing and evals

## Unit and integration tests (`pytest`)
Taxonomy mapping, PRR math, ingest of the real layout (via synthetic files), redaction, feature parity on
truncated data, no make in feature names, every guardrail blocking a bad brief, and the pipeline end to end.

## Eval suite (`site/data/evals.json`, shown in the left panel)
| Case | Threshold | Latest (MEASURED) |
|---|---|---|
| precision_beats_count_baseline | baseline precision, 14.4% | 19.3% |
| coverage_beats_count_baseline | baseline coverage, 8.9% (292 of 3,267) | 12.5% (407 of 3,267) |
| lift_ci_above_zero | 95% bootstrap CI over months > 0 | +2.1 to +7.5 points |
| median_lead_time_6_months | 6 months | 10 months |
| no_lookahead | features on data cut at 2020-12 equal the full run | 160,054 of 160,054 rows identical |
| brief_guardrail_pass_rate | 100% | 12 of 12 |

Held-out test months: 2015-01 to 2026-12. Precision is judged on alerts to 2023-12 so each had 36 months to come
true. Coverage counts recalls filed 2015-01 to 2026-12 whose series had at least 3 complaints before filing.

## Honest negatives
- The PRR rule alone is less precise than raw counts (12.4% vs 14.4%). It is kept as a baseline, not shipped.
- A model trained once on 2005 to 2011 lost to counts; walk-forward retraining and within-month percentiles fixed it.
- On synthetic data the lift is not significant; the synthetic set is built to test plumbing, not to flatter the model.
