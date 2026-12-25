"""Learned early-warning ranker, plus the two scorers it is compared with.

Every month, each (vehicle, component) series with enough recent complaints is a
candidate. Three scorers rank the same candidates and each flags its top K per
month (K = what a quality team could review), with the same cooldown and the
same rule that series with a recall already filed are skipped:

  count  raw complaints in the window (the baseline any team already has)
  prr    disproportionality: lower 95% bound of PRR times sqrt(count)
  model  gradient-boosted trees on the features below, trained only on months
         whose 36-month outcome was known before the test period starts

No feature names a make, model or manufacturer. The component group enters
only through its recall base rate measured on training months.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .detect import prr_stats
from .series import Key, Store, window_sum

FEATURES = ["log_count", "log_prior", "growth", "accel", "log_cum", "log_prr", "log_prr_low",
            "vehicle_share", "log_vehicle_window", "severe_share", "top_sub_share", "n_subs",
            "age_months", "months_active", "pct_count", "pct_prr_low", "pct_vehicle", "group_base_rate"]
# Percentile-in-month features keep the model stable as total complaint volume grows
# over the years (NHTSA received far more complaints online after 2010).


@dataclass
class Candidate:
    key: Key
    month: int
    count: int
    prr_low: float
    x: list[float]


def _group_base_rates(rows: list[Candidate], labels: list[int]) -> dict[str, float]:
    tot: dict[str, list[int]] = {}
    for c, y in zip(rows, labels):
        t = tot.setdefault(c.key[3], [0, 0])
        t[0] += y
        t[1] += 1
    prior = sum(labels) / max(len(labels), 1)
    return {g: (h + 20 * prior) / (n + 20) for g, (h, n) in tot.items()}   # shrunk to the overall rate


def candidates(store: Store, lo: int, hi: int, window: int = 6, min_count: int = 3) -> list[Candidate]:
    out: list[Candidate] = []
    W = window
    for k, s in store.cnt.items():
        if sum(s.values()) < min_count:
            continue
        months = sorted(s)
        first = months[0]
        fr = store.first_recall_month(k)
        ts = set()
        for m in months:
            for t in range(max(m, lo), min(m + W, hi + 1)):
                ts.add(t)
        if not ts:
            continue
        veh, grp, tot, sev, sub = store.veh[k[:3]], store.grp[k[3]], store.tot, store.severe.get(k, {}), store.sub.get(k, {})
        cum = 0
        mi = 0
        for t in sorted(ts):
            if fr is not None and fr <= t:
                break                      # already recalled: not early warning any more
            while mi < len(months) and months[mi] <= t:
                cum += s[months[mi]]
                mi += 1
            a = window_sum(s, t, W)
            if a < min_count:
                continue
            prior = window_sum(s, t - W, W)
            half = window_sum(s, t, W // 2)
            nv = window_sum(veh, t, W)
            ng = window_sum(grp, t, W)
            N = window_sum(tot, t, W)
            prr, low = prr_stats(a, nv - a, ng - a, N - nv - (ng - a))
            subs: dict[str, int] = {}
            for m in range(t - W + 1, t + 1):
                for name, c in sub.get(m, {}).items():
                    subs[name] = subs.get(name, 0) + c
            top = max(subs.values()) if subs else 0
            x = [math.log1p(a), math.log1p(prior), math.log((a + 1) / (prior + 1)),
                 math.log((half + 1) / (a - half + 1)), math.log1p(cum), math.log(prr), math.log(low),
                 a / max(nv, 1), math.log1p(nv), window_sum(sev, t, W) / a, top / a, len(subs),
                 t - k[2] * 12, t - first]
            out.append(Candidate(k, t, a, low, x))
    _add_month_percentiles(out)
    for c in out:
        c.x.append(0.0)                    # group_base_rate, filled in by Model from training labels
    return out


def _add_month_percentiles(rows: list[Candidate]) -> None:
    by_month: dict[int, list[int]] = {}
    for i, c in enumerate(rows):
        by_month.setdefault(c.month, []).append(i)
    for idx in by_month.values():
        n = max(len(idx) - 1, 1)
        for f in (0, 6, 8):                # log_count, log_prr_low, log_vehicle_window
            order = sorted(idx, key=lambda i: rows[i].x[f])
            rank = {i: r / n for r, i in enumerate(order)}
            for i in idx:
                rows[i].x.append(rank[i])


def label(store: Store, c: Candidate, horizon: int) -> int:
    fr = store.first_recall_month(c.key)
    return int(fr is not None and c.month < fr <= c.month + horizon)


class Model:
    def __init__(self, seed: int = 0):
        self.seed = seed
        self.rates: dict[str, float] = {}
        self.default_rate = 0.0
        self.clf = None
        self.train_info: dict = {}

    def _X(self, rows: list[Candidate]):
        import numpy as np
        X = np.array([c.x for c in rows], dtype=float)
        X[:, -1] = [self.rates.get(c.key[3], self.default_rate) for c in rows]
        return X

    def fit(self, rows: list[Candidate], y: list[int]) -> "Model":
        import numpy as np
        from sklearn.ensemble import HistGradientBoostingClassifier
        self.rates = _group_base_rates(rows, y)
        self.default_rate = sum(y) / max(len(y), 1)
        self.clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                                  min_samples_leaf=80, l2_regularization=1.0,
                                                  early_stopping=True, validation_fraction=0.15,
                                                  random_state=self.seed)
        self.clf.fit(self._X(rows), np.array(y))
        self.train_info = {"rows": len(rows), "positives": int(sum(y)), "iterations": int(self.clf.n_iter_)}
        return self

    def predict(self, rows: list[Candidate]) -> list[float]:
        if not rows:
            return []
        return list(self.clf.predict_proba(self._X(rows))[:, 1])

    def importances(self, rows: list[Candidate], y: list[int], n: int = 4000) -> list[tuple[str, float]]:
        import numpy as np
        from sklearn.inspection import permutation_importance
        idx = np.random.default_rng(self.seed).choice(len(rows), size=min(n, len(rows)), replace=False)
        sub = [rows[i] for i in idx]
        r = permutation_importance(self.clf, self._X(sub), np.array([y[i] for i in idx]), scoring="average_precision",
                                   n_repeats=3, random_state=self.seed)
        return sorted(zip(FEATURES, [round(float(v), 4) for v in r.importances_mean]), key=lambda t: -t[1])


def top_k_alerts(rows: list[Candidate], scores: list[float], k_per_month: int, cooldown: int = 12):
    """Each month flag the k highest-scoring candidates not alerted in the last `cooldown` months."""
    from .detect import Alert
    by_month: dict[int, list[tuple[float, Candidate]]] = {}
    for c, s in zip(rows, scores):
        by_month.setdefault(c.month, []).append((s, c))
    last: dict[Key, int] = {}
    alerts = []
    for t in sorted(by_month):
        picked = 0
        for s, c in sorted(by_month[t], key=lambda p: (-p[0], p[1].key)):
            if picked >= k_per_month:
                break
            if t - last.get(c.key, -10 ** 9) < cooldown:
                continue
            alerts.append(Alert(c.key, t, c.count, 0.0, round(c.prr_low, 3), round(float(s), 5), "ranked"))
            last[c.key] = t
            picked += 1
    return alerts


def score_count(rows):
    return [float(c.count) for c in rows]


def score_prr(rows):
    return [math.log(max(c.prr_low, 1e-9)) * math.sqrt(c.count) for c in rows]
