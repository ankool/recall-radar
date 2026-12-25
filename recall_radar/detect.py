"""Disproportionality detector (PRR, as in pharmacovigilance) plus a raw-count baseline.

For a vehicle (make, model, model year) and component group at month t, over the
trailing window W:
    a = complaints for this vehicle and component
    b = complaints for this vehicle, other components
    c = complaints for this component, all other vehicles
    d = complaints for other components, all other vehicles
    PRR = [a / (a + b)] / [c / (c + d)]
An alert needs a >= min_count, PRR >= prr_min, the 95% lower bound of PRR > 1,
and growth: the window holds at least `growth` times the complaints of the same
length of time just before it. Only data received by month t is used.
Series that already have a recall for that component are skipped: that defect is
already known, so an alert would not be early warning.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict

from .series import Key, Store, window_sum


@dataclass(frozen=True)
class Params:
    window: int = 6
    min_count: int = 5
    prr_min: float = 2.0
    growth: float = 1.5
    cooldown: int = 12          # months before the same series can alert again

    def label(self) -> str:
        return f"W{self.window}-n{self.min_count}-prr{self.prr_min}-g{self.growth}"


@dataclass
class Alert:
    key: Key
    month: int
    a: int
    prr: float
    prr_low: float
    score: float
    method: str

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = list(self.key)
        return d


def prr_stats(a: int, b: int, c: int, d: int) -> tuple[float, float]:
    a_, b_, c_, d_ = a + .5, b + .5, c + .5, d + .5
    prr = (a_ / (a_ + b_)) / (c_ / (c_ + d_))
    se = math.sqrt(max(1 / a_ - 1 / (a_ + b_) + 1 / c_ - 1 / (c_ + d_), 1e-12))
    return prr, math.exp(math.log(prr) - 1.96 * se)


def _candidate_months(series: dict[int, int], w: int, min_count: int, lo: int, hi: int) -> list[int]:
    if sum(series.values()) < min_count:
        return []
    months = set()
    for m in series:
        for t in range(m, m + w):
            if lo <= t <= hi:
                months.add(t)
    return sorted(months)


def _known(store: Store, k: Key, t: int) -> bool:
    fr = store.first_recall_month(k)
    return fr is not None and fr <= t


def evaluate_series(store: Store, k: Key, t: int, p: Params) -> tuple[int, float, float, float] | None:
    s = store.cnt[k]
    a = window_sum(s, t, p.window)
    if a < p.min_count:
        return None
    nv = window_sum(store.veh[k[:3]], t, p.window)
    ng = window_sum(store.grp[k[3]], t, p.window)
    N = window_sum(store.tot, t, p.window)
    b, c = nv - a, ng - a
    d = N - nv - c
    prr, low = prr_stats(a, b, c, d)
    prior = window_sum(s, t - p.window, p.window)
    growth = a / max(prior, 0.5)
    return a, prr, low, growth


def detect(store: Store, p: Params, lo: int, hi: int) -> list[Alert]:
    """PRR alerts (first month of each episode) for months lo..hi inclusive."""
    alerts: list[Alert] = []
    for k, s in store.cnt.items():
        last = -10 ** 9
        for t in _candidate_months(s, p.window, p.min_count, lo, hi):
            if t - last < p.cooldown or _known(store, k, t):
                continue
            r = evaluate_series(store, k, t, p)
            if r is None:
                continue
            a, prr, low, growth = r
            if prr >= p.prr_min and low > 1.0 and growth >= p.growth:
                alerts.append(Alert(k, t, a, round(prr, 3), round(low, 3),
                                    round(math.log(low) * math.sqrt(a), 4), "prr"))
                last = t
    alerts.sort(key=lambda x: (x.month, -x.score))
    return alerts


def baseline(store: Store, p: Params, lo: int, hi: int, per_month: dict[int, int]) -> list[Alert]:
    """Raw complaint-count baseline with the same alert volume as the detector each month.

    Each month it flags the series with the most complaints in the window
    (same min_count, cooldown and known-recall rule), so any difference in
    precision or coverage comes from the PRR signal, not from alerting more.
    """
    by_month: dict[int, list[tuple[int, Key]]] = {}
    for k, s in store.cnt.items():
        for t in _candidate_months(s, p.window, p.min_count, lo, hi):
            if per_month.get(t, 0) == 0 or _known(store, k, t):
                continue
            a = window_sum(s, t, p.window)
            if a >= p.min_count:
                by_month.setdefault(t, []).append((a, k))
    alerts: list[Alert] = []
    last: dict[Key, int] = {}
    for t in sorted(by_month):
        picked = 0
        for a, k in sorted(by_month[t], key=lambda x: (-x[0], x[1])):
            if picked >= per_month[t]:
                break
            if t - last.get(k, -10 ** 9) < p.cooldown:
                continue
            alerts.append(Alert(k, t, a, 0.0, 0.0, float(a), "count"))
            last[k] = t
            picked += 1
    return alerts


def per_month_counts(alerts: list[Alert]) -> dict[int, int]:
    out: dict[int, int] = {}
    for a in alerts:
        out[a.month] = out.get(a.month, 0) + 1
    return out
