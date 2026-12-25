/* Recall Radar page. Reads data/results.json and data/telemetry.json (same origin).
 * Text is set with textContent only. Review decisions are stored in localStorage only. */
(function () {
  "use strict";
  var SVG = "http://www.w3.org/2000/svg";
  var METHODS = [["model", "Walk-forward model"], ["count", "Raw complaint count (baseline)"], ["prr", "Disproportionality (PRR)"]];
  var DKEY = "rr-decisions-v1";
  function el(t, c, x) { var n = document.createElement(t); if (c) n.className = c; if (x !== undefined && x !== null) n.textContent = String(x); return n; }
  function s(t, attrs, text) { var n = document.createElementNS(SVG, t); for (var k in attrs) n.setAttribute(k, attrs[k]); if (text !== undefined) n.textContent = String(text); return n; }
  function pct(x, d) { return (x * 100).toFixed(d === undefined ? 1 : d) + "%"; }
  function title(str) { return String(str).toLowerCase().replace(/\b[a-z]/g, function (c) { return c.toUpperCase(); }); }
  function vehicle(k, d) { return d ? d.year + " " + d.make + " " + d.model : k[2] + " " + title(k[0]) + " " + k[1]; }
  function getJSON(u) { return fetch(u, { credentials: "omit", cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }
  function decisions() { try { return JSON.parse(localStorage.getItem(DKEY) || "{}"); } catch (e) { return {}; } }
  function saveDecision(id, d) { var all = decisions(); all[id] = d; try { localStorage.setItem(DKEY, JSON.stringify(all)); } catch (e) {} }

  function kpis(r) {
    var m = r.scorecard.model, c = r.scorecard.count, box = document.getElementById("kpis");
    var rel = c.precision ? (m.precision / c.precision - 1) : 0;
    [[pct(m.precision), "vs " + pct(c.precision) + " baseline", "of alerts led to a recall within 36 months"],
     ["+" + pct(rel, 0), "95% CI " + (r.lift.ci95[0] * 100).toFixed(1) + " to " + (r.lift.ci95[1] * 100).toFixed(1) + " pts", "more precise than raw counts at the same alert volume"],
     [m.covered.toLocaleString(), "vs " + c.covered.toLocaleString() + " baseline", "later recalls flagged 1 to 36 months early"],
     [m.median_lead_months + " months", "median", "of warning before the recall was filed"]]
      .forEach(function (k) { var d = el("div", "kpi"); var b = el("b", null, k[0]); d.appendChild(b); d.appendChild(el("span", "vs", k[1])); d.appendChild(el("span", "l", k[2])); box.appendChild(d); });
    document.getElementById("asof").textContent = r.data.complaints.toLocaleString() + " complaints to " + r.data.last_month;
  }

  function chart(id, curve, field, label) {
    var W = 520, H = 230, P = { l: 44, r: 92, t: 10, b: 30 };
    var ks = curve.map(function (c) { return c.k; });
    var max = 0; curve.forEach(function (c) { METHODS.forEach(function (m) { max = Math.max(max, c[m[0]][field]); }); });
    max = Math.ceil(max * 20) / 20 || 0.05;
    var x = function (k) { var i = ks.indexOf(k); return P.l + i * (W - P.l - P.r) / (ks.length - 1); };
    var y = function (v) { return P.t + (1 - v / max) * (H - P.t - P.b); };
    var svg = s("svg", { viewBox: "0 0 " + W + " " + H });
    for (var g = 0; g <= 4; g++) { var v = max * g / 4; svg.appendChild(s("line", { x1: P.l, x2: W - P.r, y1: y(v), y2: y(v), "class": "grid" })); svg.appendChild(s("text", { x: P.l - 8, y: y(v) + 4, "text-anchor": "end" }, pct(v, 0))); }
    ks.forEach(function (k) { svg.appendChild(s("text", { x: x(k), y: H - 10, "text-anchor": "middle" }, k)); });
    svg.appendChild(s("text", { x: (P.l + W - P.r) / 2, y: H + 6, "text-anchor": "middle" }, "alerts per month"));
    svg.appendChild(s("line", { x1: x(20), x2: x(20), y1: P.t, y2: H - P.b, "class": "k20" }));
    METHODS.slice().reverse().forEach(function (m) {
      var d = curve.map(function (c, i) { return (i ? "L" : "M") + x(c.k).toFixed(1) + " " + y(c[m[0]][field]).toFixed(1); }).join(" ");
      svg.appendChild(s("path", { d: d, "class": "s-" + m[0] }));
      curve.forEach(function (c) { svg.appendChild(s("circle", { cx: x(c.k), cy: y(c[m[0]][field]), r: m[0] === "model" ? 3.2 : 2.4, "class": "d-" + m[0] })); });
      var last = curve[curve.length - 1];
      svg.appendChild(s("text", { x: x(last.k) + 8, y: y(last[m[0]][field]) + 4, "class": m[0] === "model" ? "lbl-model" : "" }, m[0] === "model" ? "Model" : m[0] === "count" ? "Count" : "PRR"));
    });
    var box = document.getElementById(id); box.setAttribute("aria-label", label); box.appendChild(svg);
  }

  function scoreTable(r) {
    var t = document.getElementById("score-table");
    var head = el("thead"), hr = el("tr");
    ["Method", "Alerts judged", "Led to a recall", "Precision", "Recalls flagged early", "Coverage", "Median lead"].forEach(function (h, i) { var th = el("th", i ? "num" : "", h); th.scope = "col"; hr.appendChild(th); });
    head.appendChild(hr); t.appendChild(head);
    var tb = el("tbody");
    METHODS.forEach(function (m) {
      var x = r.scorecard[m[0]], tr = el("tr", m[0] === "model" ? "model" : "");
      [m[1], x.alerts.toLocaleString(), x.hits.toLocaleString(), pct(x.precision), x.covered + " of " + x.detectable, pct(x.coverage), x.median_lead_months + " mo"]
        .forEach(function (v, i) { tr.appendChild(el("td", i ? "num" : "", v)); });
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    document.getElementById("score-note").textContent = "Held-out test " + r.test[0] + " to " + r.test[1] + ". Each method flags its top " + r.params.k_per_month +
      " vehicle and component pairs a month. Precision counts alerts up to " + (Number(r.test[1].slice(0, 4)) - 3) + r.test[1].slice(4) +
      ", so every alert had a full 36 months to come true. The model for each year was trained only on outcomes known before that year began.";
    var lg = document.getElementById("legend");
    [["model", "var(--blue)"], ["count", "var(--base)"], ["prr", "var(--base2)"]].forEach(function (p, i) { var x = el("span"); var sw = el("i"); sw.style.borderColor = p[1]; if (p[0] === "prr") sw.style.borderTopStyle = "dashed"; x.appendChild(sw); x.appendChild(document.createTextNode(METHODS[i][1])); lg.appendChild(x); });
    lg.appendChild(el("span", null, "Dotted line: the default budget, " + r.params.k_per_month + " a month"));
  }

  function importances(r) {
    var box = document.getElementById("imp"), top = r.importances.filter(function (p) { return p[1] > 0; }).slice(0, 8);
    var max = top.length ? top[0][1] : 1;
    var names = { group_base_rate: "Component recall base rate", log_cum: "Complaints to date", age_months: "Vehicle age", months_active: "Months since first complaint",
      top_sub_share: "Concentration on one part", vehicle_share: "Share of the vehicle's complaints", pct_count: "Volume rank this month", severe_share: "Crash, fire or injury share",
      log_count: "Complaints in 6 months", growth: "Growth vs prior 6 months", accel: "Acceleration", log_prr: "PRR", log_prr_low: "PRR lower bound", pct_prr_low: "PRR rank this month",
      pct_vehicle: "Vehicle volume rank", n_subs: "Distinct parts named", log_prior: "Prior 6 months", log_vehicle_window: "Vehicle complaints, 6 months" };
    top.forEach(function (p) {
      var row = el("div", "imp"); var lab = el("span", null, names[p[0]] || p[0]); lab.title = p[0]; row.appendChild(lab);
      var tr = el("span", "track"), f = el("i"); f.style.width = (p[1] / max * 100) + "%"; tr.appendChild(f); row.appendChild(tr);
      row.appendChild(el("span", "num", p[1].toFixed(3))); box.appendChild(row);
    });
  }

  var rows = [], current = null, spans = {};
  function watchlist(r) {
    var tb = document.querySelector("#watch tbody"), dec = decisions();
    var maxScore = Math.max.apply(null, r.watchlist.map(function (w) { return w.alert.score; }).concat([0.01]));
    r.watchlist.forEach(function (w, i) {
      var k = w.alert.key, tr = el("tr"); tr.tabIndex = 0; tr.setAttribute("aria-selected", "false");
      var v = el("td", "veh"); v.appendChild(el("b", null, vehicle(k, w.display))); v.appendChild(el("span", null, "signal " + w.alert_month)); tr.appendChild(v);
      tr.appendChild(el("td", null, title(k[3])));
      tr.appendChild(el("td", "num", w.stats.window_complaints));
      tr.appendChild(el("td", "num", w.stats.prr.toFixed(1) + "×"));
      var sc = el("td", "num", w.alert.score.toFixed(2)); var bar = el("span", "bar"); bar.style.width = Math.round(w.alert.score / maxScore * 48) + "px"; sc.appendChild(bar); tr.appendChild(sc);
      var sv = el("td"); sv.appendChild(el("span", "chip " + w.brief.severity, w.brief.severity)); tr.appendChild(sv);
      var rv = el("td"), d = dec[id(w)]; rv.appendChild(d ? el("span", "chip " + d.decision, d.decision === "investigate" ? "Investigate" : "Dismissed") : el("span", "small", "Pending")); tr.appendChild(rv);
      tr.addEventListener("click", function () { open(i); });
      tr.addEventListener("keydown", function (e) { if (e.key === "Enter") open(i); });
      tb.appendChild(tr); rows.push({ tr: tr, w: w, review: rv });
    });
    document.addEventListener("keydown", function (e) {
      var t = e.target; if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
      if (document.getElementById("drawer").open) return;
      if (e.key !== "j" && e.key !== "k") return;
      var i = rows.findIndex(function (r) { return r.tr === document.activeElement; });
      i = e.key === "j" ? Math.min(rows.length - 1, i + 1) : Math.max(0, i - 1);
      rows.forEach(function (r, j) { r.tr.setAttribute("aria-selected", j === i ? "true" : "false"); });
      rows[i].tr.focus();
    });
  }
  function id(w) { return w.alert.key.join("|") + "|" + w.alert_month; }

  function open(i) {
    current = rows[i]; var w = current.w, b = w.brief, k = w.alert.key, dlg = document.getElementById("drawer");
    document.getElementById("d-eyebrow").textContent = title(k[3]) + " · signal " + w.alert_month + " · " + (b.writer === "claude" ? "written by Claude" : "deterministic writer") + " · draft for human review";
    document.getElementById("d-title").textContent = vehicle(k, w.display);
    document.getElementById("d-summary").textContent = b.signal_summary;
    var quotes = {}; (w.evidence.quotes || []).forEach(function (q) { quotes[q.odino] = q; });
    var ev = document.getElementById("d-evidence"); ev.textContent = "";
    b.evidence.forEach(function (e) {
      var li = el("li"); li.appendChild(el("span", null, e.claim + " "));
      e.odinos.slice(0, 6).forEach(function (o) {
        var c = el("span", "cite", o); c.tabIndex = 0; c.setAttribute("role", "note");
        var q = quotes[o]; var tip = el("span", "tip", q ? q.text : "Complaint " + o + ". Full text in NHTSA's complaint search."); c.appendChild(tip);
        c.setAttribute("aria-label", "Complaint " + o + (q ? ": " + q.text : "")); li.appendChild(c);
      });
      ev.appendChild(li);
    });
    var qb = document.getElementById("d-quotes"); qb.textContent = "";
    (w.evidence.quotes || []).slice(0, 4).forEach(function (q) {
      var bq = el("blockquote"); bq.appendChild(el("cite", null, "ODI " + q.odino + " · received " + q.received + (q.crash ? " · crash" : "") + (q.fire ? " · fire" : "") + (q.injured ? " · " + q.injured + " injured" : "")));
      bq.appendChild(document.createTextNode(q.text)); qb.appendChild(bq);
    });
    document.getElementById("d-meta").textContent = b.limitations + " Model score " + w.alert.score.toFixed(2) + " on a 0 to 1 scale: higher means the pattern looks more like past ones that ended in a recall. It is a ranking, not a forecast. Owner text is quoted as filed, with identifiers removed.";
    var d = decisions()[id(w)], rec = document.getElementById("d-record");
    document.querySelector(".reason").hidden = true; document.getElementById("d-err").hidden = true; document.getElementById("d-reason").value = "";
    document.querySelectorAll("[data-decision]").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
    if (d) { rec.hidden = false; rec.textContent = "Recorded in this browser: " + (d.decision === "investigate" ? "open investigation" : "dismiss") + ". Reason: " + d.reason + " (" + d.at.slice(0, 16).replace("T", " ") + ")"; } else rec.hidden = true;
    dlg.showModal();
  }

  function wireDrawer() {
    var choice = null;
    document.querySelectorAll("[data-decision]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        choice = btn.getAttribute("data-decision");
        document.querySelectorAll("[data-decision]").forEach(function (x) { x.setAttribute("aria-pressed", x === btn ? "true" : "false"); });
        var r = document.querySelector(".reason"); r.hidden = false; document.getElementById("d-reason").focus();
      });
    });
    document.getElementById("d-save").addEventListener("click", function () {
      var reason = document.getElementById("d-reason").value.trim();
      if (!choice || reason.length < 4) { document.getElementById("d-err").hidden = false; return; }
      var d = { decision: choice, reason: reason.slice(0, 500), at: new Date().toISOString() };
      saveDecision(id(current.w), d);
      current.review.textContent = ""; current.review.appendChild(el("span", "chip " + choice, choice === "investigate" ? "Investigate" : "Dismissed"));
      document.getElementById("drawer").close(); current.tr.focus();
    });
    document.getElementById("d-trace").addEventListener("click", function () {
      var sp = spans[current.w.trace_span];
      if (window.AgentHarnessPanel && sp) { document.getElementById("drawer").close(); window.AgentHarnessPanel.showTrace([sp], vehicle(current.w.alert.key, current.w.display) + " brief"); }
    });
  }

  Promise.all([getJSON("data/results.json"), getJSON("data/telemetry.json")]).then(function (res) {
    var r = res[0]; if (!r) { document.getElementById("kpis").textContent = "Results not found."; return; }
    ((res[1] && res[1].spans) || []).forEach(function (sp) { spans[sp.id] = sp; });
    document.querySelectorAll(".avtabs button").forEach(function (b) {
      b.addEventListener("click", function () {
        document.querySelectorAll(".avtabs button").forEach(function (x) { x.setAttribute("aria-selected", x === b ? "true" : "false"); });
        var v = document.getElementById("agents-view"), n = v.cloneNode(false); n.setAttribute("data-kind", b.getAttribute("data-kind"));
        v.replaceWith(n); if (window.AgentsView) window.AgentsView.mount(n);
      });
    });
    ["score-badge", "watch-badge", "agents-badge"].forEach(function (b) { var n = document.getElementById(b); n.textContent = r.badge; n.classList.add(r.badge); });
    kpis(r); chart("chart-precision", r.curve, "precision", "Precision by alerts per month for the three methods");
    chart("chart-coverage", r.curve, "coverage", "Coverage of later recalls by alerts per month for the three methods");
    scoreTable(r); importances(r); watchlist(r); wireDrawer();
  });
})();
