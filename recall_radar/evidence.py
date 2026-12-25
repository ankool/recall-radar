"""Collect evidence for an alert: complaint narratives (redacted), severity, distinctive terms."""
from __future__ import annotations

import math
import re
from collections import Counter

from .ingest import Complaint
from .normalize import month_label

_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{2,}")
STOP = set("""the and was that with for this have had not but are were when from they would been then
there what which while about after again also into just more most other over some such than them very
vehicle car dealer dealership told said time times stated could did does going get got still back their
your you our out any all can will its it's one two three while being because before during should only
contact owner owners problem issue issues failure failed nhtsa model year make miles approximately
manufacturer notified repair repaired remedy recall recalls investigation independent mechanic
synthetic contact stated informed diagnosed remained local mileage approximate unknown consumer
vin caused causing occurred while driving drive driving vehicles cars light also however""".split())

_VIN = re.compile(r"\b[A-HJ-NPR-Z0-9]{11,17}\b")
_PHONE = re.compile(r"\b(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_REDACTION = re.compile(r"\*[^*]{0,4}\*|\bXX+\b")


def redact(text: str) -> tuple[str, int]:
    n = 0
    for rx, tag in ((_EMAIL, "[email]"), (_PHONE, "[phone]"), (_VIN, "[vin]")):
        text, k = rx.subn(tag, text)
        n += k
    return _REDACTION.sub("[redacted]", text), n


def tokens(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text) if w.lower() not in STOP]


def distinctive_terms(target: list[str], background: Counter, bg_total: int, k: int = 8,
                      exclude: set[str] | None = None) -> list[str]:
    """Terms over-represented in the alert's narratives vs all narratives of that component group."""
    exclude = exclude or set()
    tc = Counter()
    for t in target:
        tc.update(set(w for w in tokens(t) if w not in exclude))
    n = max(len(target), 1)
    scored = []
    for w, c in tc.items():
        if c < max(2, n * 0.15):
            continue
        p = c / n
        q = (background.get(w, 0) + 1) / (bg_total + 2)
        scored.append((p * math.log(p / q), w))
    return [w for _, w in sorted(scored, reverse=True)[:k]]


def build_evidence(alert_key, alert_month: int, window: int, rows: list[Complaint],
                   background: Counter, bg_total: int, max_quotes: int = 8) -> dict:
    """rows: complaints for the alert's series received in the window up to the alert month."""
    narr = []
    redactions = 0
    for c in rows:
        t, n = redact(c.narrative.strip())
        redactions += n
        narr.append((c, t))
    make, model, _year, group = alert_key
    own = {w.lower() for w in _WORD.findall(f"{make} {model} {group}")}
    own |= {w.rstrip("s") for w in own} | {model.lower(), make.lower()}
    terms = distinctive_terms([t for _, t in narr], background, bg_total, exclude=own)
    # quotes: prefer severe complaints, then those mentioning the most distinctive terms
    def rank(item):
        c, t = item
        low = t.lower()
        return (-(c.crash + c.fire + c.injured + c.deaths), -sum(w in low for w in terms), c.odino)
    quotes = [{"odino": c.odino, "received": month_label(c.month), "component": c.compdesc,
               "crash": c.crash, "fire": c.fire, "injured": c.injured,
               "text": (t[:420] + "…") if len(t) > 420 else t}
              for c, t in sorted(narr, key=rank)[:max_quotes] if t]
    return {
        "key": list(alert_key), "alert_month": month_label(alert_month), "window_months": window,
        "complaints": len(rows), "odinos": sorted({c.odino for c in rows}),
        "crashes": sum(c.crash for c in rows), "fires": sum(c.fire for c in rows),
        "injuries": sum(c.injured for c in rows), "deaths": sum(c.deaths for c in rows),
        "subcomponents": Counter(c.compdesc for c in rows).most_common(5),
        "terms": terms, "quotes": quotes, "redactions": redactions,
    }
