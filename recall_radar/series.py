"""Monthly complaint counts per (make, model, model year, component group).

Only aggregates live in memory; narratives are read in a second pass for the
alerts that need an evidence brief.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .ingest import Complaint, Recall
from .normalize import EXCLUDED_GROUPS

Key = tuple[str, str, int, str]     # make, model, year, group
VKey = tuple[str, str, int]


@dataclass
class Store:
    cnt: dict[Key, dict[int, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    veh: dict[VKey, dict[int, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    grp: dict[str, dict[int, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    tot: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    severity: dict[Key, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0, 0, 0]))  # crash, fire, injured, deaths
    severe: dict[Key, dict[int, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))  # crash/fire/injury/death complaints per month
    sub: dict[Key, dict[int, dict[str, int]]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(int))))
    recalls: dict[Key, list[Recall]] = field(default_factory=lambda: defaultdict(list))
    first_month: int = 10 ** 9
    last_month: int = 0
    n_complaints: int = 0
    n_recall_rows: int = 0

    def add_complaints(self, rows: Iterable[Complaint]) -> None:
        seen: set[tuple[str, str]] = set()
        for c in rows:
            if c.group in EXCLUDED_GROUPS:
                continue
            tag = (c.odino, c.group)
            if c.odino and tag in seen:
                continue           # one complaint can list several sub-components
            seen.add(tag)
            k = (c.make, c.model, c.year, c.group)
            self.cnt[k][c.month] += 1
            self.veh[k[:3]][c.month] += 1
            self.grp[c.group][c.month] += 1
            self.tot[c.month] += 1
            s = self.severity[k]
            s[0] += c.crash; s[1] += c.fire; s[2] += c.injured; s[3] += c.deaths
            if c.crash or c.fire or c.injured or c.deaths:
                self.severe[k][c.month] += 1
            self.sub[k][c.month][c.compdesc] += 1
            self.first_month = min(self.first_month, c.month)
            self.last_month = max(self.last_month, c.month)
            self.n_complaints += 1

    def add_recalls(self, rows: Iterable[Recall]) -> None:
        for r in rows:
            if r.group in EXCLUDED_GROUPS:
                continue
            self.recalls[(r.make, r.model, r.year, r.group)].append(r)
            self.n_recall_rows += 1
        for lst in self.recalls.values():
            lst.sort(key=lambda r: r.month)

    def first_recall_month(self, k: Key) -> int | None:
        lst = self.recalls.get(k)
        return lst[0].month if lst else None


def window_sum(series: dict[int, int], t: int, w: int) -> int:
    return sum(series.get(m, 0) for m in range(t - w + 1, t + 1))


def truncated(store: Store, t: int) -> Store:
    """A copy holding only what was known at month t (for the no-look-ahead check)."""
    s = Store()
    for k, ser in store.cnt.items():
        kept = {m: c for m, c in ser.items() if m <= t}
        if kept:
            s.cnt[k].update(kept)
    for src, dst in ((store.veh, s.veh), (store.grp, s.grp)):
        for k, ser in src.items():
            dst[k].update({m: c for m, c in ser.items() if m <= t})
    s.tot.update({m: c for m, c in store.tot.items() if m <= t})
    for k, ser in store.severe.items():
        s.severe[k].update({m: c for m, c in ser.items() if m <= t})
    for k, ser in store.sub.items():
        for m, c in ser.items():
            if m <= t:
                s.sub[k][m].update(c)
    for k, lst in store.recalls.items():
        kept = [r for r in lst if r.month <= t]
        if kept:
            s.recalls[k] = kept
    s.first_month, s.last_month = store.first_month, min(store.last_month, t)
    return s
