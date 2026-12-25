"""Score alerts against recalls that were filed later. No look-ahead: an alert at
month t used only complaints received by t and recalls filed by t.

Definitions (horizon H months, default 36):
  hit        a recall for the same make, model, model year and component group
             filed 1..H months after the alert
  precision  hits / alerts, counted only for alerts at least H months before the
             end of the data, so every alert had a full H months to come true
  coverage   share of recalls in the window that had an alert 1..H months before
             filing, among recalls whose series had >= min_count complaints before
             filing (a detector cannot see a defect nobody complained about)
  lead time  months from the first alert to the recall filing
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from .detect import Alert
from .normalize import month_label
from .series import Key, Store


@dataclass
class Score:
    method: str
    alerts: int
    hits: int
    precision: float
    recalls_in_window: int
    detectable: int
    covered: int
    coverage: float
    median_lead_months: float | None
    false_alarms_per_month: float
    examples: list[dict]

    def to_dict(self) -> dict:
        return dict(vars(self))


def _recall_after(store: Store, k: Key, t: int, horizon: int):
    for r in store.recalls.get(k, ()):
        if t < r.month <= t + horizon:
            return r
    return None


def score(store: Store, alerts: list[Alert], *, method: str, lo: int, hi: int,
          data_end: int, horizon: int = 36, min_count: int = 5) -> Score:
    judged = [a for a in alerts if lo <= a.month <= min(hi, data_end - horizon)]
    hits = []
    for a in judged:
        r = _recall_after(store, a.key, a.month, horizon)
        if r:
            hits.append((a, r))
    months = max(min(hi, data_end - horizon) - lo + 1, 1)

    first_alert: dict[Key, list[int]] = {}
    for a in alerts:
        first_alert.setdefault(a.key, []).append(a.month)
    targets = detectable = covered = 0
    leads = []
    examples = []
    for k, lst in store.recalls.items():
        rm = lst[0].month
        if not (lo <= rm <= hi):
            continue
        targets += 1
        prior = sum(c for m, c in store.cnt.get(k, {}).items() if m < rm)
        if prior < min_count:
            continue
        detectable += 1
        early = [m for m in first_alert.get(k, ()) if rm - horizon <= m < rm]
        if early:
            covered += 1
            lead = rm - min(early)
            leads.append(lead)
            if len(examples) < 400:
                examples.append({"key": list(k), "alert": month_label(min(early)),
                                 "recall": month_label(rm), "campaign": lst[0].campno, "lead_months": lead})
    examples.sort(key=lambda e: -e["lead_months"])
    return Score(method, len(judged), len(hits), round(len(hits) / max(len(judged), 1), 4),
                 targets, detectable, covered, round(covered / max(detectable, 1), 4),
                 statistics.median(leads) if leads else None,
                 round((len(judged) - len(hits)) / months, 2), examples[:25])
