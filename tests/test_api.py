import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from agent_harness import Badge  # noqa: E402
from recall_radar.pipeline import run  # noqa: E402
from recall_radar.synth import generate  # noqa: E402

KEY = "test-key-123"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    work, out = tmp_path_factory.mktemp("w"), tmp_path_factory.mktemp("out")
    c, r, _ = generate(str(work), n_defects=40, end_year=2019, n_makes=3, models_per_make=3)
    run(c, r, str(out), badge=Badge.SIMULATED, source="test", train_from=2008, test_start=2014,
        k_per_month=3, max_briefs=4)
    mp = pytest.MonkeyPatch()
    mp.setenv("RR_DATA", str(out))
    mp.setenv("RR_API_KEYS", KEY)
    mp.setenv("RR_AUDIT_LOG", str(out / "audit.jsonl"))
    from recall_radar.api import app
    yield TestClient(app), out
    mp.undo()


def h():
    return {"X-API-Key": KEY}


def test_requires_key(client):
    cl, _ = client
    assert cl.get("/v1/signals").status_code == 401
    assert cl.get("/v1/signals", headers={"X-API-Key": "wrong"}).status_code == 401
    assert cl.get("/health").json()["status"] == "ok"


def test_signals_and_detail(client):
    cl, _ = client
    r = cl.get("/v1/signals?limit=5", headers=h()).json()
    assert r["total"] > 0 and len(r["signals"]) <= 5 and "Not a finding" in r["disclaimer"]
    scores = [s["score"] for s in r["signals"]]
    assert scores == sorted(scores, reverse=True)
    briefed = cl.get("/v1/signals?limit=1000", headers=h()).json()["signals"]
    b = next(s for s in briefed if s["briefed"])
    d = cl.get(f"/v1/signals/{b['id']}", headers=h()).json()
    assert d["brief"]["status"] == "draft_for_human_review"
    assert cl.get("/v1/signals/NOPE", headers=h()).status_code == 404


def test_portfolio_check_matches_and_validates(client):
    cl, _ = client
    s = cl.get("/v1/signals?limit=1", headers=h()).json()["signals"][0]
    body = {"vehicles": [{"make": s["make"].lower(), "model": s["model"], "year": s["year"], "ref": "pol-1"},
                         {"make": "nomake", "model": "x", "year": 2015}]}
    r = cl.post("/v1/portfolio/check", json=body, headers=h()).json()
    assert r["vehicles_checked"] == 2 and r["vehicles_with_signals"] == 1
    assert r["results"][0]["ref"] == "pol-1" and r["results"][0]["signals"]
    bad = cl.post("/v1/portfolio/check", json={"vehicles": [{"make": "a", "model": "b", "year": 1800}]}, headers=h())
    assert bad.status_code == 422


def test_model_card_and_audit_log(client):
    cl, out = client
    m = cl.get("/v1/model", headers=h()).json()
    assert set(m["scorecard"]) == {"model", "prr", "count"} and m["evals"] and m["badge"] == "SIMULATED"
    lines = [json.loads(x) for x in (out / "audit.jsonl").read_text().splitlines()]
    assert lines and all("path" in x and "client" in x for x in lines)
    assert not any(KEY in json.dumps(x) for x in lines)
