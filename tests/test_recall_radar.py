import json

import pytest

from agent_harness import Badge, GuardrailBlocked
from recall_radar import ranker
from recall_radar.brief import offline_brief
from recall_radar.detect import prr_stats
from recall_radar.evidence import redact
from recall_radar.ingest import iter_complaints, iter_recalls
from recall_radar.normalize import comp_group, month_of
from recall_radar.pipeline import run
from recall_radar.rails import build_rails
from recall_radar.series import Store, truncated
from recall_radar.synth import generate


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    d = tmp_path_factory.mktemp("synth")
    c, r, truth = generate(str(d), n_defects=40, end_year=2019, n_makes=3, models_per_make=3)
    return c, r, truth


def test_component_groups_are_canonical():
    assert comp_group("ENGINE AND ENGINE COOLING:COOLING SYSTEM") == "ENGINE"
    assert comp_group("SERVICE BRAKES, HYDRAULIC:FOUNDATION") == "SERVICE BRAKES"
    assert comp_group("FUEL SYSTEM, GASOLINE:DELIVERY") == "FUEL/PROPULSION SYSTEM"
    assert month_of("20190314") == 2019 * 12 + 2 and month_of("") is None and month_of("99999999") is None


def test_prr_is_one_when_shares_match():
    prr, low = prr_stats(10, 90, 100, 900)
    assert abs(prr - 1) < 0.05 and low < 1


def test_ingest_reads_synthetic_layout(synth):
    c, r, truth = synth
    cs = list(iter_complaints(c))
    rs = list(iter_recalls(r))
    assert len(cs) > 1000 and len(rs) == truth["recalled"] + truth["noise_recalls"]
    assert all(x.make and x.group for x in cs[:100])


def test_redaction_removes_identifiers():
    t, n = redact("call 313-555-0142 or a@b.com, vin 1FAPP6045NH123456")
    assert "[phone]" in t and "[email]" in t and "[vin]" in t and n == 3


def test_features_have_no_lookahead(synth):
    c, r, _ = synth
    s = Store(); s.add_complaints(iter_complaints(c)); s.add_recalls(iter_recalls(r))
    cut = 2016 * 12
    full = {(x.key, x.month): x.x for x in ranker.candidates(s, 2014 * 12, s.last_month) if x.month <= cut}
    part = {(x.key, x.month): x.x for x in ranker.candidates(truncated(s, cut), 2014 * 12, cut)}
    assert full and full == part


def test_feature_names_never_name_a_make():
    assert not any(w in f for f in ranker.FEATURES for w in ("make", "mfr", "brand", "manufacturer"))


def _brief():
    ev = {"key": ["AURELIA", "AU1X", 2015, "STEERING"], "alert_month": "2019-03", "window_months": 6,
          "complaints": 12, "odinos": [str(i) for i in range(12)], "crashes": 1, "fires": 0, "injuries": 0,
          "deaths": 0, "subcomponents": [("STEERING:COLUMN", 9)], "terms": ["column", "stiff"],
          "quotes": [{"odino": "3", "crash": True, "fire": False, "injured": 0, "text": "x"}], "redactions": 0}
    b = offline_brief(ev, {"prr": 4.0, "prr_low": 2.1, "growth": 2.0})
    b["status"] = "draft_for_human_review"
    return ev, b


def test_offline_brief_passes_rails():
    ev, b = _brief()
    rails = build_rails()
    rails.run("output", b, {"odinos": ev["odinos"]}, kind="brief")


@pytest.mark.parametrize("mutate,rail", [
    (lambda b: b["evidence"].append({"claim": "made up", "odinos": ["999"]}), "citations_required"),
    (lambda b: b.__setitem__("headline", "Manufacturer negligence suspected"), "neutral_language"),
    (lambda b: b.__setitem__("signal_summary", "The column is defective."), "no_safety_determination"),
    (lambda b: b.__setitem__("status", "final"), "human_review_flag"),
])
def test_rails_block_bad_briefs(mutate, rail):
    ev, b = _brief()
    mutate(b)
    with pytest.raises(GuardrailBlocked) as e:
        build_rails().run("output", b, {"odinos": ev["odinos"]}, kind="brief")
    assert e.value.name == rail


def test_pipeline_end_to_end(synth, tmp_path):
    c, r, _ = synth
    res = run(c, r, str(tmp_path), badge=Badge.SIMULATED, source="test", train_from=2008, test_start=2014,
              k_per_month=3, max_briefs=4)
    for f in ("sdlc.json", "telemetry.json", "evals.json", "guardrails.json", "results.json"):
        assert (tmp_path / f).exists()
    ev = json.loads((tmp_path / "evals.json").read_text())["suites"][0]
    assert ev["badge"] == "SIMULATED"
    names = {x["name"]: x for x in ev["cases"]}
    assert names["no_lookahead"]["passed"] and names["brief_guardrail_pass_rate"]["passed"]
    assert set(res["scorecard"]) == {"model", "prr", "count"}
    assert all(w["brief"]["status"] == "draft_for_human_review" for w in res["watchlist"])
