# Model card: Recall Radar ranker 0.2

**What it does.** Each month it ranks every vehicle (make, model, model year) and component with three or more
NHTSA owner complaints in the last six months, by how likely the series is to be followed by a recall within
36 months. The top of the ranking is a review queue for a person. It is a ranking, not a probability forecast,
and never a finding that a defect exists.

**Intended users.** Quality, risk and claims teams who want early, evidence-backed signals on vehicles they
insure, operate, finance or supply. **Not for**: deciding a vehicle is safe or unsafe, consumer advice,
naming a manufacturer at fault, or any automated decision without human review.

## Data
Public NHTSA ODI flat files only (see `DATA_PROVENANCE.md`): 1,981,724 vehicle complaints received 1995-01 to
2026-12 and 248,259 recall rows. No personal data is used: the owner-name field is never read and narratives
are redacted before any brief is written.

## Method
- Candidates: series with >= 3 complaints in a 6-month window, skipping series already recalled.
- 18 features: volume, growth, acceleration, disproportionality (PRR and its 95% lower bound), share of
  complaints on one sub-component, crash/fire/injury share, vehicle age, months active, within-month
  percentiles, and the component's historical recall base rate. **No feature names a make or manufacturer.**
- Gradient-boosted trees (scikit-learn HistGradientBoostingClassifier), walk-forward: the model that scores
  year Y is trained only on months whose 36-month outcome was known by 1 January of Y.
- Top 20 alerts a month, 12-month cooldown per series.

## Results (MEASURED, held-out 2015-01 to 2026-12, alerts judged to 2023-12)
| Method | Alerts | Led to a recall | Precision | Recalls flagged early | Median lead |
|---|---|---|---|---|---|
| Walk-forward model | 2,160 | 416 | 19.3% | 407 of 3,267 (12.5%) | 10 months |
| Raw complaint count | 2,160 | 311 | 14.4% | 292 (8.9%) | 10 months |
| Disproportionality (PRR) | 2,160 | 269 | 12.4% | 255 (7.8%) | 10 months |

Precision lift over raw counts: +4.8 points, 95% interval +2.1 to +7.5 (bootstrap over 108 months).
About 16 of 20 monthly alerts do not lead to a recall within 36 months; the queue is sized for that.

Top features by permutation importance: component base rate, cumulative complaints, vehicle age,
months active, top sub-component share.

## Release gates (evals.json, all must pass)
precision beats count baseline; coverage beats count baseline; lift interval above zero; median lead >= 6
months; no look-ahead (features identical when the future is removed); every published brief passes guardrails.

## Limits and risks
- Complaints are unverified and not adjusted for vehicles in service, so popular vehicles get more complaints.
- A recall is the label: a real defect that never led to a recall counts as a false alarm; recalls with no
  prior complaints cannot be flagged (they are excluded from coverage).
- Manufacturers differ in how readily they recall; the model can learn that indirectly through base rates.
  Signals must be reviewed with that in mind, and the same rules apply to every make.
- Briefs are drafts for human review, checked by seven guardrails (redaction, evidence, citations, neutral
  language, no safety determination, review flag, same rules for every make).

## Monitoring
Monthly refresh reruns the whole backtest; the refresh PR fails if any gate fails. The API's `/v1/model`
returns the figures for the run being served.
