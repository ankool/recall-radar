"""End-to-end run: ingest, tune on a training period, backtest on a held-out period,
write evidence briefs for the current watchlist, and export everything for the site."""
from __future__ import annotations

import json
import os
import time
from collections import Counter, defaultdict
from dataclasses import asdict

from agent_harness import AgentRegistry, Badge, GuardrailBlocked, SDLCRecord, Suite, Trace, export_bundle, llm
from agent_harness._util import utc_now, write_json

from . import PRODUCT, __version__
from .backtest import score
from .brief import write_brief
from . import ranker
from .detect import Params, evaluate_series
from .evidence import build_evidence, tokens
from .ingest import check_layout, iter_complaints, iter_recalls
from .normalize import month_label
from .rails import build_rails
from .series import Store, truncated

DOCS = "https://github.com/ankool/recall-radar/blob/main/docs/sdlc/"


def build_agents(llm_on: bool) -> AgentRegistry:
    reg = AgentRegistry(PRODUCT, "Run Orchestrator",
                        "Plans the run, starts each agent when its inputs are ready, and records every gate")
    reg.set_sdlc_orchestrator("Claude Code (Opus 5.5)", "One Claude Code session ran all six AI-SDLC stages, with a person reviewing each gate")
    reg.add("steward", "Data Steward", "Streams NHTSA complaint and recall files, maps component names, checks the layout",
            glyph="DS")
    reg.add("miner", "Signal Miner", "Builds monthly candidates and 18 features from data received by each month",
            glyph="SM", depends_on=["steward"])
    reg.add("trainer", "Model Trainer", "Trains one gradient-boosted model per test year on outcomes already known",
            engine="ml", glyph="ML", depends_on=["miner"])
    reg.add("judge", "Backtest Judge", "Scores model, PRR and count alerts against later recalls; runs the evals",
            glyph="BJ", depends_on=["trainer"])
    reg.add("scout", "Watchlist Scout", "Retrains on all known outcomes and ranks this quarter's signals",
            engine="ml", glyph="WS", depends_on=["trainer"])
    reg.add("evidence", "Evidence Collector", "Pulls and redacts complaint narratives, finds distinctive terms",
            glyph="EC", depends_on=["scout"])
    reg.add("writer", "Brief Writer",
            "Writes a cited evidence brief with Claude structured output" if llm_on else
            "Writes a cited evidence brief. Claude when API credentials are set; this run used the deterministic writer",
            engine="llm" if llm_on else "deterministic", glyph="BW", depends_on=["evidence"],
            model=llm.DEFAULT_MODEL if llm_on else None)
    reg.add("sentinel", "Guardrail Sentinel", "Checks every brief for PII, invented citations, loaded language and "
            "defect determinations; blocks on failure", glyph="GS", depends_on=["writer"])
    reg.add("publisher", "Publisher", "Writes the site data and the SDLC, eval, telemetry and guardrail records",
            glyph="PB", depends_on=["judge", "sentinel"])
    sdlc_agents = [
        ("req", "Requirements Agent", "requirements", "Problem, users, success measures and non-goals", "01-requirements.md"),
        ("des", "Design Agent", "design", "Architecture, the ranking decision record and the walk-forward scheme", "02-design.md"),
        ("bld", "Build Agent", "build", "Pipeline, ranker, briefs, guardrails and site", "03-build.md"),
        ("tst", "Test Agent", "testing", "Unit tests, eval suite and the honest negatives", "04-testing.md"),
        ("rev", "Review Agent", "review", "Method, fairness, language and claims review", "05-review.md"),
        ("sec", "Security Agent", "security", "Threat model, redaction and the guardrail set", "06-security.md"),
    ]
    prev = []
    for aid, name, stage, out, doc in sdlc_agents:
        a = reg.add(aid, name, f"AI-SDLC {stage} stage", kind="sdlc", engine="llm", glyph=aid.upper(),
                    depends_on=prev, model="Claude (Claude Code)")
        a.status, a.output = "done", out
        a.artifacts = [{"title": doc, "href": DOCS + doc}]
        prev = [aid]
    return reg


def _nice(word: str) -> str:
    if len(word) <= 3 or any(ch.isdigit() for ch in word) or "-" in word:
        return word.upper()
    return word.capitalize()


def signal_id(key) -> str:
    return "-".join(str(k) for k in key).replace(" ", "_").replace("/", "_")


def signal_row(c, score: float, rank: int, briefed: bool) -> dict:
    """One scored vehicle-component series in the current window, for the API and exports."""
    return {"id": signal_id(c.key), "make": c.key[0], "model": c.key[1], "year": c.key[2], "component": c.key[3],
            "month": month_label(c.month), "complaints_window": int(c.count), "prr_low": round(float(c.prr_low), 3),
            "score": round(score, 4), "rank": rank, "briefed": briefed}


def display_name(key, label: str) -> dict:
    make, model = (label.split("\t") + [""])[:2] if label else (key[0], key[1])
    return {"make": " ".join(_nice(w) for w in make.split()), "model": " ".join(_nice(w) for w in model.split()),
            "year": key[2], "component": key[3].title().replace("(Esc)", "(ESC)")}


def bootstrap_lift(store, model_alerts, base_alerts, lo, hi, horizon, n=2000, seed=0) -> dict:
    """Precision lift (model minus baseline), with a 95% interval from resampling months."""
    import random

    def per_month(alerts):
        out = {}
        for a in alerts:
            if lo <= a.month <= hi:
                fr = store.first_recall_month(a.key)
                hit = int(fr is not None and a.month < fr <= a.month + horizon)
                h, t = out.get(a.month, (0, 0))
                out[a.month] = (h + hit, t + 1)
        return out
    pm, pb = per_month(model_alerts), per_month(base_alerts)
    months = sorted(set(pm) | set(pb))
    rng = random.Random(seed)
    diffs = []
    for _ in range(n):
        hm = tm = hb = tb = 0
        for m in (rng.choice(months) for _ in months):
            a, b = pm.get(m, (0, 0)), pb.get(m, (0, 0))
            hm += a[0]; tm += a[1]; hb += b[0]; tb += b[1]
        diffs.append(hm / max(tm, 1) - hb / max(tb, 1))
    diffs.sort()
    mean = sum(diffs) / n
    return {"mean": round(mean, 4), "ci95": [round(diffs[int(.025 * n)], 4), round(diffs[int(.975 * n)], 4)],
            "months": len(months)}


def run(complaints: str, recalls, out_dir: str, *, badge: Badge, source: str,
        train_from: int = 2003, test_start: int = 2015, horizon: int = 36, window: int = 6,
        min_count: int = 3, k_per_month: int = 20, watch_months: int = 3, max_briefs: int = 12, max_signals: int = 5000,
        use_llm: bool = False) -> dict:
    recall_paths = [recalls] if isinstance(recalls, str) else list(recalls)

    def all_recalls():
        for path in recall_paths:
            yield from iter_recalls(path)

    trace = Trace(PRODUCT, badge=badge)
    rails = build_rails()
    agents_reg = build_agents(use_llm and llm.available())
    sdlc = SDLCRecord(PRODUCT)
    store = Store()

    with trace.span("build", "ingest_complaints", agent="steward", source=os.path.basename(complaints)) as sp:
        store.add_complaints(iter_complaints(complaints))
        sp.set(complaints=store.n_complaints, series=len(store.cnt),
               first=month_label(store.first_month), last=month_label(store.last_month))
    with trace.span("build", "ingest_recalls", agent="steward", source=", ".join(map(os.path.basename, recall_paths))) as sp:
        store.add_recalls(all_recalls())
        sp.set(recall_rows=store.n_recall_rows, recalled_series=len(store.recalls))
    with trace.span("testing", "layout_check", agent="steward") as sp:
        sample_c = []
        for i, c in enumerate(iter_complaints(complaints)):
            if i >= 2000:
                break
            sample_c.append(c)
        sample_r = [r for _, r in zip(range(2000), all_recalls())]
        probs = check_layout(sample_c, sample_r)
        sp.set(problems=probs)
        if probs:
            raise RuntimeError("layout check failed: " + "; ".join(probs))

    data_end = store.last_month
    te_lo, te_hi = test_start * 12, data_end
    train_lo = train_from * 12

    with trace.span("build", "candidate_features", agent="miner", window=window, min_count=min_count) as sp:
        rails.run("input", {"window": window, "min_count": min_count, "k_per_month": k_per_month,
                            "features": ranker.FEATURES}, {"subject": "ranker settings"}, kind="params")
        cands = ranker.candidates(store, train_lo, data_end, window=window, min_count=min_count)
        y_all = [ranker.label(store, c, horizon) for c in cands]
        sp.set(candidates=len(cands), features=len(ranker.FEATURES))

    # Walk-forward: the model that scores year Y is trained only on months whose
    # 36-month outcome was already known on 1 January of year Y.
    test_rows = [c for c in cands if c.month >= te_lo]
    model_scores = [0.0] * len(test_rows)
    fits = []
    for year in range(test_start, data_end // 12 + 1):
        cutoff = year * 12 - 1 - horizon
        with trace.span("design", f"train_model_{year}", agent="trainer", train_until=month_label(cutoff)) as sp:
            idx_tr = [i for i, c in enumerate(cands) if c.month <= cutoff]
            m = ranker.Model(seed=year).fit([cands[i] for i in idx_tr], [y_all[i] for i in idx_tr])
            idx = [i for i, c in enumerate(test_rows) if c.month // 12 == year]
            for i, p in zip(idx, m.predict([test_rows[i] for i in idx])):
                model_scores[i] = p
            fits.append({"year": year, "train_until": month_label(cutoff), **m.train_info})
            sp.set(**m.train_info, scored=len(idx))

    with trace.span("testing", "backtest_held_out", agent="judge", period=f"{month_label(te_lo)}..{month_label(te_hi)}",
                    k_per_month=k_per_month) as sp:
        scorers = {"model": model_scores, "prr": ranker.score_prr(test_rows), "count": ranker.score_count(test_rows)}
        alerts = {name: ranker.top_k_alerts(test_rows, sc, k_per_month) for name, sc in scorers.items()}
        scores = {name: score(store, a, method=name, lo=te_lo, hi=te_hi, data_end=data_end, horizon=horizon,
                              min_count=min_count) for name, a in alerts.items()}
        curve = []
        for k in (5, 10, 20, 40, 80):
            row = {"k": k}
            for name, sc in scorers.items():
                s_ = score(store, ranker.top_k_alerts(test_rows, sc, k), method=name, lo=te_lo, hi=te_hi,
                           data_end=data_end, horizon=horizon, min_count=min_count)
                row[name] = {"precision": s_.precision, "coverage": s_.coverage}
            curve.append(row)
        lift = bootstrap_lift(store, alerts["model"], alerts["count"], te_lo, data_end - horizon, horizon)
        sp.set(**{f"{n}_precision": v.precision for n, v in scores.items()},
               **{f"{n}_coverage": v.coverage for n, v in scores.items()}, lift_ci=lift["ci95"])

    with trace.span("testing", "no_lookahead_check", agent="judge") as sp:
        cut = te_lo + (te_hi - te_lo) // 2
        small = truncated(store, cut)
        feat_full = {(c.key, c.month): [round(v, 9) for v in c.x[:-1]] for c in cands if te_lo <= c.month <= cut}
        feat_cut = {(c.key, c.month): [round(v, 9) for v in c.x[:-1]]
                    for c in ranker.candidates(small, train_lo, cut, window=window, min_count=min_count)
                    if c.month >= te_lo}
        same = feat_full == feat_cut
        sp.set(cut=month_label(cut), rows_full=len(feat_full), rows_truncated=len(feat_cut), identical=same)

    with trace.span("design", "train_model_current", agent="scout", train_until=month_label(data_end - horizon)) as sp:
        idx_tr = [i for i, c in enumerate(cands) if c.month <= data_end - horizon]
        current = ranker.Model(seed=1).fit([cands[i] for i in idx_tr], [y_all[i] for i in idx_tr])
        importances = current.importances([cands[i] for i in idx_tr], [y_all[i] for i in idx_tr])
        sp.set(**current.train_info, top_feature=importances[0][0])

    # Current watchlist: newest alerts on series with no recall yet.
    with trace.span("build", "watchlist", agent="scout") as sp:
        recent = [c for c in cands if c.month > data_end - watch_months]
        latest: dict = {}
        for c, p in zip(recent, current.predict(recent)):
            if c.key not in latest or c.month > latest[c.key][0].month:
                latest[c.key] = (c, p)
        ranked = sorted(latest.values(), key=lambda cp: -cp[1])
        from .detect import Alert
        watch = [Alert(c.key, c.month, c.count, 0.0, round(c.prr_low, 3), round(float(p), 4), "model")
                 for c, p in ranked if c.count >= 5][:max_briefs]
        keys = {a.key: a for a in watch}
        signals = [signal_row(c, float(p), i + 1, c.key in keys) for i, (c, p) in enumerate(ranked)][:max_signals]
        sp.set(recent_alerts=len(recent), briefed=len(watch), signals=len(signals))

    with trace.span("build", "collect_evidence", agent="evidence", alerts=len(watch)) as sp:
        rows = defaultdict(list)
        labels: dict = {}
        bg: dict[str, Counter] = defaultdict(Counter)
        bg_n: Counter = Counter()
        groups = {k[3] for k in keys}
        for c in iter_complaints(complaints, keep_narrative=True):
            k = (c.make, c.model, c.year, c.group)
            a = keys.get(k)
            if a and a.month - window < c.month <= a.month:
                rows[k].append(c)
                labels.setdefault(k, c.label)
            if c.group in groups and c.month > data_end - 24 and bg_n[c.group] < 20000:
                bg[c.group].update(set(tokens(c.narrative)))
                bg_n[c.group] += 1
        sp.set(narratives=sum(len(v) for v in rows.values()))

    briefs, brief_stats = [], Counter()
    use_llm = use_llm and llm.available()
    for a in watch:
        k = a.key
        subject = f"{k[2]} {k[0]} {k[1]} / {k[3]}"
        with trace.span("build", "evidence_brief", agent="writer", subject=subject) as sp:
            ev = build_evidence(k, a.month, window, rows[k], bg[k[3]], bg_n[k[3]])
            a_, prr, low, growth = evaluate_series(store, k, a.month, Params(window=window, min_count=1))
            stats = {"prr": round(prr, 2), "prr_low": round(low, 2), "growth": round(growth, 2),
                     "window_complaints": a_, "recall_probability_36m": a.score}
            disp = display_name(k, labels.get(k, ""))
            try:
                with trace.span("security", "check_evidence", agent="sentinel", subject=subject):
                    rails.run("input", ev, {"subject": subject}, kind="evidence")
                b, mode = write_brief(sp, ev, stats, use_llm, disp)
                agents_reg.handoff("writer", "sentinel", subject)
                with trace.span("security", "check_brief", agent="sentinel", subject=subject):
                    rails.run("output", b, {"subject": subject, "odinos": ev["odinos"]}, kind="brief")
                brief_stats["published"] += 1
                brief_stats[mode] += 1
                briefs.append({"id": signal_id(a.key), "alert": a.to_dict(), "alert_month": month_label(a.month), "stats": stats,
                               "display": disp, "brief": b,
                               "evidence": {k2: ev[k2] for k2 in ("complaints", "crashes", "fires", "injuries",
                                                                  "deaths", "terms", "subcomponents", "quotes")},
                               "trace_span": sp.id})
            except GuardrailBlocked as gb:
                brief_stats["blocked"] += 1
                sp.set(blocked_by=gb.name)

    # Evals
    sm, sc_, sp_ = scores["model"], scores["count"], scores["prr"]
    suite = Suite("Backtest vs later recalls", badge)
    tie = 1e-9

    @suite.case("precision_beats_count_baseline", threshold=round(sc_.precision + tie, 4),
                description=f"Share of alerts ({k_per_month} a month) followed by a recall on the same vehicle "
                            f"and component within {horizon} months. Threshold: the raw-count baseline.")
    def _p():
        return sm.precision, f"model {sm.hits}/{sm.alerts}, count {sc_.hits}/{sc_.alerts}, PRR {sp_.hits}/{sp_.alerts}"

    @suite.case("coverage_beats_count_baseline", threshold=round(sc_.coverage + tie, 4),
                description=f"Share of recalls filed in the test years that were flagged 1 to {horizon} months "
                            "before filing. Threshold: the raw-count baseline.")
    def _c():
        return sm.coverage, f"model {sm.covered}/{sm.detectable}, count {sc_.covered}/{sc_.detectable}"

    @suite.case("lift_ci_above_zero", threshold=1.0,
                description="95% bootstrap interval (resampling months) for model minus baseline precision "
                            "lies above zero.")
    def _b():
        lo_, hi_ = lift["ci95"]
        return (1.0 if lo_ > 0 else 0.0), f"lift {lift['mean']:+.3f}, 95% CI {lo_:+.3f} to {hi_:+.3f}"

    @suite.case("median_lead_time_6_months", threshold=0.5,
                description="Median months of warning before a recall, scored as months/12 (threshold 6).")
    def _l():
        m_ = sm.median_lead_months or 0
        return min(m_ / 12, 1.0), f"median lead {m_} months"

    @suite.case("no_lookahead", threshold=1.0, stage="review",
                description="Features computed on data cut at a past month match the full-data run exactly.")
    def _n():
        return 1.0 if same else 0.0, f"{len(feat_cut)} vs {len(feat_full)} candidate rows to {month_label(cut)}"

    @suite.case("brief_guardrail_pass_rate", threshold=1.0, stage="security",
                description="Share of evidence briefs that passed every guardrail (citations, neutral language, "
                            "no safety determination, PII, human review flag).")
    def _g():
        n = brief_stats["published"] + brief_stats["blocked"]
        return (brief_stats["published"] / n if n else 1.0), f"{brief_stats['published']} of {n} published"

    ev_result = suite.run(meta={"k_per_month": k_per_month, "test": f"{month_label(te_lo)}..{month_label(te_hi)}",
                                "horizon_months": horizon, "source": source, "gate": True})

    # SDLC record
    gate_pass = ev_result.cases[0].passed and ev_result.cases[1].passed and ev_result.cases[2].passed
    docs = "https://github.com/ankool/recall-radar/blob/main/docs/sdlc/"
    sdlc.set("requirements", "done", "Problem, users, success measures and non-goals.")
    sdlc.add_artifact("requirements", "Product requirements", docs + "01-requirements.md")
    sdlc.add_gate("requirements", "Public data only", True, "NHTSA complaints and recalls")
    sdlc.set("design", "done", "Walk-forward gradient-boosted ranker, compared with PRR and raw counts.")
    sdlc.add_artifact("design", "Design and decision record", docs + "02-design.md")
    sdlc.add_gate("design", "Trained only on outcomes known before each test year", True, f"{len(fits)} yearly models")
    sdlc.add_gate("design", "No make, model or manufacturer in features", True, f"{len(ranker.FEATURES)} features")
    sdlc.set("build", "done", f"{store.n_complaints:,} complaints, {len(cands):,} candidate months, {len(briefs)} briefs.")
    sdlc.add_artifact("build", "Build notes", docs + "03-build.md")
    sdlc.add_artifact("build", "Source", "https://github.com/ankool/recall-radar/tree/main/recall_radar")
    sdlc.set("testing", "done" if ev_result.passed else "in_progress",
             f"Held-out backtest {month_label(te_lo)} on, {k_per_month} alerts a month per method.")
    sdlc.add_artifact("testing", "Test and eval plan", docs + "04-testing.md")
    sdlc.add_gate("testing", "Beats complaint-count baseline", gate_pass,
                  f"precision {sm.precision:.3f} vs {sc_.precision:.3f}")
    sdlc.add_gate("testing", "No look-ahead", same)
    sdlc.set("review", "done", "Code review, method review and claims review before publishing.")
    sdlc.add_artifact("review", "Review checklist", docs + "05-review.md")
    sdlc.add_gate("review", "Simulated figures labelled", True, badge.value)
    sdlc.set("security", "done", "Threat model, PII redaction, guardrails on every brief.")
    sdlc.add_artifact("security", "Threat model", docs + "06-security.md")
    sdlc.add_gate("security", "All briefs passed guardrails", brief_stats["blocked"] == 0,
                  f"{brief_stats['blocked']} blocked")

    results = {
        "product": PRODUCT, "version": __version__, "generated": utc_now(), "badge": badge.value, "source": source,
        "data": {"complaints": store.n_complaints, "recall_rows": store.n_recall_rows,
                 "first_month": month_label(store.first_month), "last_month": month_label(data_end)},
        "params": {"window": window, "min_count": min_count, "k_per_month": k_per_month, "cooldown": 12},
        "train_from": month_label(train_lo), "test": [month_label(te_lo), month_label(te_hi)],
        "horizon_months": horizon, "models": fits, "features": ranker.FEATURES, "importances": importances,
        "scorecard": {n: v.to_dict() for n, v in scores.items()}, "curve": curve, "lift": lift,
        "watchlist": briefs, "brief_stats": dict(brief_stats), "llm": use_llm,
    }
    for src, dst, item in (("steward", "miner", f"{store.n_complaints:,} complaints, {store.n_recall_rows:,} recall rows"),
                           ("miner", "trainer", f"{len(cands):,} candidate months"),
                           ("trainer", "judge", f"{len(fits)} yearly models"),
                           ("trainer", "scout", "training rows and labels"),
                           ("scout", "evidence", f"{len(watch)} watchlist alerts"),
                           ("evidence", "writer", f"{sum(len(v) for v in rows.values())} redacted narratives"),
                           ("sentinel", "publisher", f"{brief_stats['published']} briefs passed"),
                           ("judge", "publisher", f"{len(ev_result.cases)} eval cases")):
        agents_reg.handoff(src, dst, item)
    with trace.span("review", "export_site_data", agent="publisher", out=out_dir):
        write_json(os.path.join(out_dir, "results.json"), results)
        write_json(os.path.join(out_dir, "signals.json"), {
            "product": PRODUCT, "version": __version__, "generated": results["generated"], "badge": badge.value,
            "as_of": month_label(data_end), "window_months": window, "watch_months": watch_months,
            "note": "Statistical signals for human review, computed the same way for every manufacturer. Not a defect finding.",
            "signals": signals})
    agents_reg.from_trace(trace)
    export_bundle(out_dir, sdlc=sdlc, trace=trace, evals=[ev_result], guardrails=rails, agents=agents_reg)
    return results
