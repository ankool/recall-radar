"""Read-only HTTP API over a published Recall Radar run.

Serves what the pipeline exported (signals.json, results.json, evals.json) so a buyer can call it from
their own systems: list current signals, read a cited brief, check a portfolio of vehicles, and read the
model card figures. It never writes to the data and never makes a decision.

Run:  RR_API_KEYS=key1,key2 uvicorn recall_radar.api:app --port 8080
      RR_DATA=site/data (default). RR_ALLOW_ANON=1 only for local development.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Security
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, field_validator

from . import __version__
from .normalize import norm_text

DISCLAIMER = ("Statistical signals from unverified owner complaints, for human review. "
              "Computed the same way for every manufacturer. Not a finding that a defect exists.")
MAX_PORTFOLIO = 10_000

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _data_dir() -> str:
    return os.environ.get("RR_DATA", "site/data")


def _mtime_key() -> tuple:
    d = _data_dir()
    return tuple(os.path.getmtime(os.path.join(d, f)) if os.path.exists(os.path.join(d, f)) else 0
                 for f in ("signals.json", "results.json", "evals.json"))


@lru_cache(maxsize=2)
def _load(key: tuple) -> dict:
    d = _data_dir()

    def rd(name):
        p = os.path.join(d, name)
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    sig, res, ev = rd("signals.json"), rd("results.json"), rd("evals.json")
    if sig is None or res is None:
        raise RuntimeError(f"no published run in {d}: run `python -m recall_radar run` first")
    briefs = {b["id"]: b for b in res.get("watchlist", []) if "id" in b}
    by_vehicle: dict[tuple, list] = {}
    for s in sig["signals"]:
        by_vehicle.setdefault((s["make"], s["model"], s["year"]), []).append(s)
    return {"signals": sig, "results": res, "evals": ev, "briefs": briefs, "by_vehicle": by_vehicle,
            "by_id": {s["id"]: s for s in sig["signals"]}}


def data() -> dict:
    try:
        return _load(_mtime_key())
    except RuntimeError as e:
        raise HTTPException(503, str(e))


# --- auth and audit ------------------------------------------------------------------------------

def _keys() -> list[str]:
    return [k.strip() for k in os.environ.get("RR_API_KEYS", "").split(",") if k.strip()]


def client_id(key: str | None = Security(api_key_header)) -> str:
    keys = _keys()
    if not keys:
        if os.environ.get("RR_ALLOW_ANON") == "1":
            return "anonymous"
        raise HTTPException(503, "API keys are not configured (set RR_API_KEYS)")
    if key and any(hmac.compare_digest(key, k) for k in keys):
        return "key:" + hashlib.sha256(key.encode()).hexdigest()[:12]
    raise HTTPException(401, "missing or invalid X-API-Key", headers={"WWW-Authenticate": "APIKey"})


_audit_lock = threading.Lock()


def audit(event: dict) -> None:
    """Append-only JSON lines: who called what, when, and how much came back. No request bodies."""
    path = os.environ.get("RR_AUDIT_LOG")
    if not path:
        return
    line = json.dumps(event, sort_keys=True)
    with _audit_lock, open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# --- schemas -------------------------------------------------------------------------------------

class Signal(BaseModel):
    id: str
    make: str
    model: str
    year: int
    component: str
    month: str = Field(description="Latest month of the 6-month complaint window")
    complaints_window: int
    prr_low: float = Field(description="95% lower bound of the share of this component's complaints vs other vehicles")
    score: float = Field(description="Model ranking score; a ranking, not a probability forecast")
    rank: int
    briefed: bool


class SignalList(BaseModel):
    as_of: str
    total: int
    signals: list[Signal]
    disclaimer: str = DISCLAIMER


class Vehicle(BaseModel):
    make: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=60)
    year: int = Field(ge=1950, le=2100)
    ref: str | None = Field(default=None, max_length=64, description="Your own id for this row, echoed back")

    @field_validator("make", "model")
    @classmethod
    def _clean(cls, v: str) -> str:
        return v.strip()


class PortfolioIn(BaseModel):
    vehicles: list[Vehicle] = Field(min_length=1, max_length=MAX_PORTFOLIO)
    min_score: float = Field(default=0.0, ge=0, le=1)


class VehicleResult(BaseModel):
    ref: str | None
    make: str
    model: str
    year: int
    signals: list[Signal]


class PortfolioOut(BaseModel):
    as_of: str
    vehicles_checked: int
    vehicles_with_signals: int
    results: list[VehicleResult]
    disclaimer: str = DISCLAIMER


# --- app -----------------------------------------------------------------------------------------

app = FastAPI(title="Recall Radar API", version=__version__,
              description="Early-warning signals of vehicle defects from public NHTSA complaints, "
                          "backtested against later recalls. Read-only. " + DISCLAIMER)


@app.middleware("http")
async def _audit_mw(request: Request, call_next):
    t0 = time.perf_counter()
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/v1/"):
        audit({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "path": request.url.path,
               "method": request.method, "status": resp.status_code,
               "client": getattr(request.state, "client", "unauthenticated"),
               "ms": round((time.perf_counter() - t0) * 1000, 1)})
    return resp


def authed(request: Request, cid: str = Depends(client_id)) -> str:
    request.state.client = cid
    return cid


@app.get("/health")
def health():
    try:
        d = _load(_mtime_key())
        return {"status": "ok", "version": __version__, "as_of": d["signals"]["as_of"],
                "signals": len(d["signals"]["signals"])}
    except RuntimeError as e:
        return JSONResponse({"status": "no_data", "detail": str(e)}, status_code=503)


@app.get("/v1/signals", response_model=SignalList)
def list_signals(_: str = Depends(authed),
                 make: str | None = Query(None, max_length=40), model: str | None = Query(None, max_length=60),
                 year: int | None = Query(None, ge=1950, le=2100),
                 component: str | None = Query(None, max_length=80),
                 min_score: float = Query(0.0, ge=0, le=1),
                 limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
    d = data()
    rows = d["signals"]["signals"]
    if make:
        rows = [s for s in rows if s["make"] == norm_text(make)]
    if model:
        rows = [s for s in rows if s["model"] == norm_text(model)]
    if year:
        rows = [s for s in rows if s["year"] == year]
    if component:
        c = component.strip().upper()
        rows = [s for s in rows if s["component"] == c]
    rows = [s for s in rows if s["score"] >= min_score]
    return {"as_of": d["signals"]["as_of"], "total": len(rows), "signals": rows[offset:offset + limit]}


@app.get("/v1/signals/{signal_id}")
def get_signal(signal_id: str, _: str = Depends(authed)):
    d = data()
    s = d["by_id"].get(signal_id)
    if not s:
        raise HTTPException(404, "no current signal with that id")
    b = d["briefs"].get(signal_id)
    return {"signal": s, "brief": b["brief"] if b else None, "evidence": b["evidence"] if b else None,
            "display": b["display"] if b else None, "disclaimer": DISCLAIMER}


@app.post("/v1/portfolio/check", response_model=PortfolioOut)
def portfolio_check(body: PortfolioIn, _: str = Depends(authed)):
    """Match a list of vehicles (an insurer's book, a fleet, a dealer's stock) to current signals."""
    d = data()
    out, hits = [], 0
    for v in body.vehicles:
        key = (norm_text(v.make), norm_text(v.model), v.year)
        sig = [s for s in d["by_vehicle"].get(key, []) if s["score"] >= body.min_score]
        hits += bool(sig)
        out.append({"ref": v.ref, "make": key[0], "model": key[1], "year": v.year, "signals": sig})
    return {"as_of": d["signals"]["as_of"], "vehicles_checked": len(out), "vehicles_with_signals": hits,
            "results": out}


@app.get("/v1/model")
def model_card(_: str = Depends(authed)):
    """The backtest figures a buyer needs to judge the signals: precision, coverage, lead time, evals."""
    d = data()
    r = d["results"]
    sc = {k: {f: v[f] for f in ("alerts", "hits", "precision", "coverage", "median_lead_months")}
          for k, v in r["scorecard"].items()}
    ev = d["evals"] or {}
    cases = [{"name": c["name"], "score": c["score"], "threshold": c["threshold"], "passed": c["passed"]}
             for s in ev.get("suites", []) for c in s.get("cases", [])]
    return {"version": r["version"], "generated": r["generated"], "badge": r["badge"], "data": r["data"],
            "test_period": r["test"], "horizon_months": r["horizon_months"], "params": r["params"],
            "scorecard": sc, "lift": r["lift"], "top_features": r["importances"][:8], "evals": cases,
            "limitations": ["Complaints are unverified owner reports and are not adjusted for vehicles in service.",
                            "A recall is the label, so a real defect that never led to a recall counts against the model.",
                            "Recalls with no prior complaints cannot be flagged."]}

