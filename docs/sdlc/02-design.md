# 2. Design

## Architecture
```
NHTSA flat files ─► ingest (stream, typed rows, canonical component groups)
                 ─► monthly series per (make, model, model year, component)
                 ─► candidates: month t, >=3 complaints in 6 months, no recall filed yet
                 ─► features (only data received by t) ─► three scorers ─► top K a month
                 ─► backtest vs later recalls          ─► evals.json
                 ─► watchlist ─► evidence (redacted) ─► brief writer ─► guardrails ─► results.json
everything ─► agent_harness Trace / GuardrailSet / Suite / SDLCRecord ─► static JSON ─► left panel
```

## Decision record: how to rank signals
**Context.** The first version used a disproportionality rule (PRR, as in drug safety). On real data it found
more recalls than raw counts but was less precise, so it failed the gate.

**Options.** (a) Tune the PRR rule. (b) Learned ranker over many weak signals. (c) LLM reads narratives and scores.

**Decision.** (b), gradient-boosted trees, with PRR and counts kept as baselines. (c) is too costly to run on
~300k candidate months and hard to backtest without leakage; the LLM is used where it is strong, writing the brief.

**Walk-forward training.** The model that scores year Y is trained only on candidate months whose 36-month
outcome was known on 1 January of Y (t <= Y*12 - 1 - 36). Twelve yearly models for 2015 to 2026.

**Features (18).** Window volume, prior volume, growth, acceleration, complaints to date, PRR and its lower
bound, share of the vehicle's complaints, the vehicle's volume, crash/fire/injury share, concentration on one
sub-component, number of sub-components, vehicle age, months since first complaint, three within-month
percentiles (keep the model stable as total volume grew after 2010), and the component's recall base rate
measured on training rows. No feature names a make, model or manufacturer; a guardrail checks this.

**Alert policy.** Each method flags its top K = 20 per month, with a 12-month cooldown per series. Equal
volume makes precision comparable.

## Component taxonomy
NHTSA renamed top-level groups over time (for example ENGINE AND ENGINE COOLING became ENGINE, and four fuel
system groups became FUEL/PROPULSION SYSTEM). Both files are mapped to one name so complaints and recalls meet;
child seats, equipment and "unknown" groups are excluded. See `recall_radar/normalize.py`.

## Brief writer
Claude (`claude-opus-5-6`) with structured output against a JSON schema, server-side fallbacks, and a system
prompt that forbids determinations and loaded language. A deterministic writer produces the same schema
offline, so the pipeline and CI never depend on a model call.
