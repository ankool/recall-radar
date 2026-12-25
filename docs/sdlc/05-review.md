# 5. Review

Checklist run before each publish:
- [x] Every figure on the page comes from `site/data/*.json` written by the pipeline; nothing typed by hand.
- [x] Badges: MEASURED for the real NHTSA run, SIMULATED for synthetic, LIVE only for what the browser computes (review decisions).
- [x] Method review: no look-ahead (eval), equal alert volume across methods, precision window leaves 36 months.
- [x] Fairness: features never name a make (guardrail `same_rules_every_make`); the watchlist is the model's ranking with no manual edits.
- [x] Language: briefs describe signals, never defects or causes (guardrails `neutral_language`, `no_safety_determination`).
- [x] Code review of the diff, tests green in CI.
- [x] Claims: the page says "signal for human review", states the limits, and links the source data.
