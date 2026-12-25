"""Evidence brief for one alert: deterministic offline writer, or Claude with structured output.

Either way the brief goes through the output guardrails before it is published.
"""
from __future__ import annotations

import json

from agent_harness import llm

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["headline", "signal_summary", "failure_mode", "evidence", "severity",
                 "recommended_next_step", "limitations"],
    "properties": {
        "headline": {"type": "string"},
        "signal_summary": {"type": "string"},
        "failure_mode": {"type": "string"},
        "evidence": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["claim", "odinos"],
            "properties": {"claim": {"type": "string"},
                           "odinos": {"type": "array", "items": {"type": "string"}}}}},
        "severity": {"type": "string", "enum": ["routine", "elevated", "high"]},
        "recommended_next_step": {"type": "string"},
        "limitations": {"type": "string"},
    },
}

SYSTEM = """You write evidence briefs for vehicle quality engineers from public NHTSA complaint data.
A statistical detector has flagged a vehicle and component whose complaints are rising faster than
expected. Your job is to summarise what the complaints describe so an engineer can decide whether
to investigate. Rules:
- Describe a signal, never a conclusion. Do not say a vehicle is defective or unsafe, that something
  caused a crash, or that a recall will or must happen. Those calls belong to people.
- Neutral, factual language about every manufacturer. No blame, legal or emotive words.
- Every evidence line must cite one or more complaint numbers (odinos) taken only from the input.
- Quote nothing that identifies a person. Complaint text has been redacted; keep it that way.
- Severity: "high" if complaints report crashes, fires, injuries or deaths linked to the failure;
  "elevated" if the failure affects control of the vehicle without those; otherwise "routine".
- Keep it short: headline under 14 words, summary 2 sentences, 3 to 5 evidence lines."""


def _severity(ev: dict) -> str:
    if ev["deaths"] or ev["injuries"] or ev["fires"] or ev["crashes"]:
        return "high"
    control = {"STEERING", "SERVICE BRAKES", "POWER TRAIN", "ENGINE", "SUSPENSION", "VEHICLE SPEED CONTROL",
               "ELECTRONIC STABILITY CONTROL (ESC)", "FORWARD COLLISION AVOIDANCE", "TIRES", "WHEELS"}
    return "elevated" if ev["key"][3] in control else "routine"


def offline_brief(ev: dict, stats: dict, display: dict | None = None) -> dict:
    make, model, year, group = ev["key"]
    if display:
        make, model = display["make"], display["model"]
    terms = ", ".join(ev["terms"][:5]) or "no single recurring term"
    sub = ev["subcomponents"][0][0] if ev["subcomponents"] else group
    q = ev["quotes"]
    lines = [{"claim": f"{ev['complaints']} complaints on {group.lower()} in the {ev['window_months']} months to "
                       f"{ev['alert_month']}, {stats['prr']:.1f} times the share seen across other vehicles.",
              "odinos": ev["odinos"][:6]}]
    if ev["crashes"] or ev["fires"] or ev["injuries"]:
        sev = [x["odino"] for x in q if x["crash"] or x["fire"] or x["injured"]] or ev["odinos"][:3]
        lines.append({"claim": f"{ev['crashes']} report a crash, {ev['fires']} a fire, {ev['injuries']} injuries.",
                      "odinos": sev[:6]})
    lines.append({"claim": f"Most cite {sub.lower()}; recurring words: {terms}.",
                  "odinos": [x["odino"] for x in q[:4]] or ev["odinos"][:4]})
    return {
        "headline": f"Rising {group.lower()} complaints, {year} {make} {model}",
        "signal_summary": f"Complaints about {group.lower()} rose to {ev['complaints']} in {ev['window_months']} months, "
                          f"{stats['growth']:.1f} times the prior period. The share is {stats['prr']:.1f} times the "
                          f"rate for the same component on other vehicles (95% lower bound {stats['prr_low']:.1f}).",
        "failure_mode": f"Narratives most often mention: {terms}.",
        "evidence": lines,
        "severity": _severity(ev),
        "recommended_next_step": "Quality engineer to read the cited complaints, check field and warranty data, "
                                 "and decide whether to open an investigation.",
        "limitations": "Complaints are unverified owner reports. Counts are not adjusted for vehicles in service. "
                       "This is a signal for review, not a finding.",
    }


def llm_brief(span, ev: dict, stats: dict) -> dict:
    payload = {"vehicle": {"make": ev["key"][0], "model": ev["key"][1], "model_year": ev["key"][2]},
               "component_group": ev["key"][3], "stats": stats,
               **{k: ev[k] for k in ("alert_month", "window_months", "complaints", "crashes", "fires",
                                     "injuries", "deaths", "subcomponents", "terms", "quotes", "odinos")}}
    return llm.json_call(span, system=SYSTEM, schema=SCHEMA,
                         user="Write the brief for this alert.\n\n" + json.dumps(payload, indent=1))


def write_brief(span, ev: dict, stats: dict, use_llm: bool, display: dict | None = None) -> tuple[dict, str]:
    if use_llm:
        try:
            b = llm_brief(span, ev, stats)
            mode = "claude"
        except Exception as exc:
            span.set(llm_fallback=f"{type(exc).__name__}: {str(exc)[:120]}")
            b, mode = offline_brief(ev, stats, display), "offline"
    else:
        b, mode = offline_brief(ev, stats, display), "offline"
    b["status"] = "draft_for_human_review"
    b["writer"] = mode
    return b, mode
