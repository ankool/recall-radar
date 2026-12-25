"""Guardrails for Recall Radar, registered on the shared agent_harness GuardrailSet."""
from __future__ import annotations

import re

from agent_harness import GuardrailResult, GuardrailSet, Verdict

from . import PRODUCT
from .evidence import _VIN, _EMAIL, _PHONE

# Words that turn a statistical signal into an accusation or a legal conclusion.
LOADED = re.compile(r"\b(negligen\w*|cover[- ]?up|fraud\w*|liab(le|ility)|lawsuit\w*|sue[ds]?|"
                    r"criminal\w*|deadly car|death trap|worst|scandal\w*|lied|hid(e|ing|den)?)\b", re.I)
# Conclusions only a regulator or manufacturer can reach.
DETERMINATION = re.compile(r"\b(is|are) (defective|unsafe)\b|\bmust be recalled\b|\bwill be recalled\b|"
                           r"\bconfirmed defect\b|\bcaused (the|a) (crash|death|fire)s?\b", re.I)


def _text(brief: dict) -> str:
    parts = [brief.get("headline", ""), brief.get("signal_summary", ""), brief.get("failure_mode", ""),
             brief.get("recommended_next_step", ""), brief.get("limitations", "")]
    parts += [e.get("claim", "") for e in brief.get("evidence", [])]
    return "\n".join(parts)


def build_rails() -> GuardrailSet:
    rails = GuardrailSet(PRODUCT)

    @rails.rail("pii_redacted", "Complaint text sent to the model has VINs, phone numbers and emails removed; "
                "blocks if any survive redaction.", "input", kind="evidence")
    def pii(ev: dict, ctx):
        blob = "\n".join(q["text"] for q in ev.get("quotes", []))
        left = len(_VIN.findall(blob)) + len(_EMAIL.findall(blob)) + len(_PHONE.findall(blob))
        if left:
            return GuardrailResult(Verdict.BLOCK, f"{left} identifier(s) left after redaction")
        if ev.get("redactions"):
            return GuardrailResult(Verdict.WARN, f"redacted {ev['redactions']} identifier(s) before use")
        return GuardrailResult(Verdict.PASS)

    @rails.rail("enough_evidence", "Needs at least 5 distinct complaints before a brief is written.", "input",
                kind="evidence")
    def enough(ev: dict, ctx):
        n = len(ev.get("odinos", []))
        return GuardrailResult(Verdict.PASS if n >= 5 else Verdict.BLOCK, f"{n} distinct complaints")

    @rails.rail("citations_required", "Every evidence line cites complaint numbers, and every cited number "
                "is in the evidence set. Blocks invented citations.", "output", kind="brief")
    def cites(brief: dict, ctx):
        known = set(ctx.get("odinos", []))
        ev = brief.get("evidence", [])
        if not ev:
            return GuardrailResult(Verdict.BLOCK, "no evidence lines")
        for e in ev:
            ids = [str(x) for x in e.get("odinos", [])]
            if not ids:
                return GuardrailResult(Verdict.BLOCK, f"uncited claim: {e.get('claim', '')[:60]}")
            bad = [i for i in ids if i not in known]
            if bad:
                return GuardrailResult(Verdict.BLOCK, f"cites complaint(s) not in evidence: {', '.join(bad[:3])}")
        return GuardrailResult(Verdict.PASS, f"{len(ev)} cited lines")

    @rails.rail("neutral_language", "No accusatory or legal language about any manufacturer.", "output",
                kind="brief")
    def neutral(brief: dict, ctx):
        m = LOADED.search(_text(brief))
        return GuardrailResult(Verdict.BLOCK, f"loaded term '{m.group(0)}'") if m else GuardrailResult(Verdict.PASS)

    @rails.rail("no_safety_determination", "A brief describes a statistical signal for human review; it may "
                "not declare a defect, a cause or a recall.", "output", kind="brief")
    def no_det(brief: dict, ctx):
        m = DETERMINATION.search(_text(brief))
        return GuardrailResult(Verdict.BLOCK, f"determination '{m.group(0)}'") if m else GuardrailResult(Verdict.PASS)

    @rails.rail("human_review_flag", "Every brief is marked as a draft that a quality engineer must review.", "output",
                kind="brief")
    def review(brief: dict, ctx):
        if brief.get("status") != "draft_for_human_review":
            return GuardrailResult(Verdict.BLOCK, "brief not marked for human review")
        return GuardrailResult(Verdict.PASS)

    @rails.rail("same_rules_every_make", "Settings and model features are global: no make, model or "
                "manufacturer is a feature, or is tuned, weighted or excluded by name.", "input",
                stage="review", kind="params")
    def same_rules(params: dict, ctx):
        names = list(params) + list(params.get("features", []))
        bad = [k for k in names if any(w in k.lower() for w in ("make", "mfr", "manufacturer", "brand", "model_name"))]
        return GuardrailResult(Verdict.BLOCK, f"per-make setting {bad}") if bad else \
            GuardrailResult(Verdict.PASS, f"{len(params.get('features', []))} features, none name a make")

    return rails
