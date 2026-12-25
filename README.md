# Recall Radar

Early warning of vehicle defects from public NHTSA complaint data, backtested against recalls filed later.

**Latest held-out backtest (2015 to 2026, MEASURED on 1,981,724 NHTSA complaints):** at 20 alerts a month, the
walk-forward model's alerts led to a recall within 36 months **19.3%** of the time, against **14.4%** for raw
complaint counts at the same volume (95% CI for the lift +2.1 to +7.5 points). It flagged **407** later recalls
1 to 36 months early, against 292, with a median 10 months of warning.

Every alert gets an evidence brief with cited complaint numbers, written by Claude with structured output (or a
deterministic writer offline), and checked by guardrails before it is shown. A person makes every decision.

The site (`site/`) is static and shows the six-stage AI SDLC, evals, telemetry and guardrails in a collapsible
left panel from the shared [agent-harness](https://github.com/ankool/agent-harness).

| Stage | Record |
|---|---|
| 1. Requirement analysis | [docs/sdlc/01-requirements.md](docs/sdlc/01-requirements.md) |
| 2. Design | [docs/sdlc/02-design.md](docs/sdlc/02-design.md) |
| 3. Build | [docs/sdlc/03-build.md](docs/sdlc/03-build.md) |
| 4. Testing | [docs/sdlc/04-testing.md](docs/sdlc/04-testing.md) |
| 5. Review | [docs/sdlc/05-review.md](docs/sdlc/05-review.md) |
| 6. Security | [docs/sdlc/06-security.md](docs/sdlc/06-security.md) |

Quick start: `pip install -e .[dev] && pytest && python -m recall_radar demo` (synthetic, SIMULATED). Real run:
see [03-build](docs/sdlc/03-build.md).

Data: NHTSA ODI complaints and recalls (public domain). Personal research project; not affiliated with NHTSA or
any manufacturer. Signals are statistical and are not findings that a defect exists.

## Run it as a service (0.2)
- **API**: read-only signals, cited briefs, a portfolio check for up to 10,000 vehicles, and the model's backtest
  figures, with API keys and an append-only audit log. See [docs/API.md](docs/API.md).
- **Container**: `docker build -t recall-radar .` then mount a published run at `/data`.
- **Monthly refresh**: `.github/workflows/refresh.yml` pulls the NHTSA files, reruns the backtest, fails if any
  eval gate fails, and opens a pull request for a person to review before publishing.
- **Trust papers**: [model card](docs/MODEL_CARD.md) and [data provenance](docs/DATA_PROVENANCE.md).
