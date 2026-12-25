# API

Read-only HTTP API over a published run. OpenAPI spec at `/openapi.json`, docs at `/docs`.

```
pip install -e ".[api]"
RR_API_KEYS=change-me RR_AUDIT_LOG=audit.jsonl uvicorn recall_radar.api:app --port 8080
# or: docker build -t recall-radar . && docker run -p 8080:8080 -e RR_API_KEYS=change-me -v "$PWD/site/data:/data:ro" recall-radar
```

| Endpoint | What it returns |
|---|---|
| `GET /health` | status, version, data as-of month, number of signals (no key needed) |
| `GET /v1/signals?make=&model=&year=&component=&min_score=&limit=&offset=` | current scored signals, best first |
| `GET /v1/signals/{id}` | one signal, with its cited brief and evidence when one was written |
| `POST /v1/portfolio/check` | up to 10,000 vehicles `{make, model, year, ref}` matched to current signals |
| `GET /v1/model` | backtest scorecard, lift, evals and limits for the run being served |

Every `/v1` call needs `X-API-Key`. Keys come from `RR_API_KEYS` (comma-separated); only a hash prefix of the
key is logged. Every response carries the disclaimer that a signal is for human review, not a defect finding.

```
curl -s -H "X-API-Key: $KEY" -H 'content-type: application/json' localhost:8080/v1/portfolio/check \
  -d '{"vehicles":[{"make":"Honda","model":"Civic","year":2013,"ref":"policy-1001"}]}'
```
