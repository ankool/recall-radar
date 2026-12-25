# 3. Build

| Module | Role |
|---|---|
| `layouts.py` | Column layouts verified against NHTSA's CMPL.txt (Apr 2026) and RCL.txt (May 2025). Stops before field 51, a person's name. |
| `ingest.py` | Streams the zip files; uses LDATE (received) because DATEA was rewritten in NHTSA's May 2021 system update. Vehicles only. |
| `normalize.py` | Canonical component groups, month arithmetic. |
| `series.py` | In-memory monthly aggregates, `truncated()` copy for the look-ahead check. |
| `ranker.py` | Candidates, features, the model, and the count and PRR scorers. |
| `backtest.py` | Precision, coverage and lead time definitions. |
| `evidence.py` | Redaction (VIN, phone, email), distinctive terms, quote selection. |
| `brief.py` | Claude structured-output writer and the offline writer. |
| `rails.py` | Seven guardrails on the shared harness. |
| `pipeline.py` | The run, traced span by span, exported for the site. |
| `synth.py` | NHTSA-format synthetic data with fictional makes for tests and the SIMULATED demo. |

Run it:
```
pip install -e ../agent-harness -e .[dev]
curl -O https://static.nhtsa.gov/odi/ffdd/cmpl/FLAT_CMPL.zip
curl -O https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_PRE_2010.zip
curl -O https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip
python -m recall_radar run --complaints FLAT_CMPL.zip --recalls FLAT_RCL_PRE_2010.zip FLAT_RCL_POST_2010.zip --out site/data
```
A full run on 2.0 million complaints takes about 3 minutes on 4 cores. Add `--llm` to write briefs with Claude
(`ant auth login`, or set `ANTHROPIC_API_KEY`).
