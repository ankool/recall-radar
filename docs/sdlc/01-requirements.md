# 1. Requirement analysis

## Problem
Vehicle defects reach a recall months or years after owners first report them. Every month of delay adds
warranty cost, recall scope and safety exposure. NHTSA publishes every owner complaint, but at about
2 million complaints across tens of thousands of vehicle and component pairs, nobody reads them all, and a
team that watches raw complaint counts mostly sees the vehicles that sell the most.

## Users
| User | Need |
|---|---|
| Quality or field engineer at an OEM or supplier | A short, ranked queue of signals worth reading this month, with the evidence |
| Product safety lead | Fewer false alarms than watching counts, and earlier warning |
| Product-liability or warranty insurer | Early view of exposure by vehicle and component |

## Success measures (decided before building)
1. Precision at a fixed review budget beats a raw-count baseline flagging the same number of alerts a month.
2. Coverage of later recalls beats the same baseline.
3. The precision lift holds up: its 95% bootstrap interval stays above zero.
4. Median warning of at least 6 months before a recall is filed.
5. No look-ahead anywhere in the backtest.
6. Every brief cites real complaint numbers and passes the guardrails.

## Non-goals
- Deciding that a defect exists, assigning a cause, or predicting a specific recall. Those are human and regulatory calls.
- Ranking or commenting on manufacturers. The same rules apply to every make.

## Constraints
- Public data only: NHTSA ODI complaint and recall flat files. No employer or private data.
- Static site, no backend, no trackers. Any synthetic data is stated once, in the side panel.
