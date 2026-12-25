# 6. Security and responsible AI

## Threat model
| Threat | Control |
|---|---|
| Personal data in complaints (VINs, phone numbers, emails, names) | Parser never reads field 51 (operator name); VIN, phone and email redacted before any model or page sees text; `pii_redacted` blocks if any survive |
| Invented evidence | `citations_required` blocks any brief citing a complaint number not in its evidence set |
| Defamation or blame | `neutral_language` and `no_safety_determination` rails; same rules for every make |
| Prompt injection through complaint text | Narratives go in as data inside a JSON payload; output is schema-constrained; rails run on the output, not trusting the model |
| Automation bias | Every brief is a `draft_for_human_review`; the page requires a reason for any decision and stores it only in the browser |
| XSS from data on the page | All text set with `textContent`; strict CSP (`default-src 'self'`), no third-party scripts, fonts or trackers |
| Supply chain | Standard library plus numpy and scikit-learn; pinned in CI |

## Guardrails (counts in the left panel)
`pii_redacted`, `enough_evidence`, `citations_required`, `neutral_language`, `no_safety_determination`,
`human_review_flag`, `same_rules_every_make`. A rail that crashes fails closed.
