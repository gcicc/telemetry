/* TELEMETRY console. Reads live.json (every refresh) and history.json (lazily, for charts).
 * All charts are hand-rolled SVG coloured with CSS variables, so a theme switch needs no redraw.
 * Nothing here computes an indicator: every number arrives computed by the Python pipeline. */
(() => {
  "use strict";

  const POLL_MS = 5 * 60 * 1000;
  const SECTION_ORDER = ["stocks", "usfunds", "intl", "bonds", "candidate"];
  const DIMS = [["trend", "Trend"], ["momentum", "Momentum"], ["volatility", "Volatility"], ["volume", "Volume"], ["breadth", "Market"]];
  const SIG = [["analyst", "A", "Analysts"], ["insider", "I", "Insiders"], ["short", "S", "Short interest"], ["putcall", "O", "Options"]];
  const RANGES = [["3M", 63], ["6M", 126], ["1Y", 252]];

  const state = { live: null, history: null, historyLoading: null, section: "all", q: "", sort: "section", selected: null, range: 126, failed: false };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  // ── formatting ─────────────────────────────────────────────
  const fmtPrice = (v) => v == null ? "—" : v >= 1000 ? v.toLocaleString("en-US", { maximumFractionDigits: 0 }) : v.toFixed(2);
  const fmtPct = (v, d = 2) => v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(d)}%`;
  const fmtSigned = (v, d = 1) => v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(d)}`;
  const dirClass = (v) => v == null || v === 0 ? "flat" : v > 0 ? "up" : "down";
  const arrow = (v) => v == null || v === 0 ? "■" : v > 0 ? "▲" : "▼";
  const ago = (iso) => {
    if (!iso) return "—";
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 90) return `${Math.round(s)}s ago`;
    if (s < 5400) return `${Math.round(s / 60)}m ago`;
    if (s < 172800) return `${Math.round(s / 3600)}h ago`;
    return `${Math.round(s / 86400)}d ago`;
  };
  const mixPolar = (v, max) => {
    if (v == null) return "var(--panel-2)";
    const p = Math.min(1, Math.abs(v) / max) * 45;
    return `color-mix(in srgb, ${v >= 0 ? "var(--pos)" : "var(--neg)"} ${p.toFixed(0)}%, var(--panel))`;
  };

  // ── theme ─────────────────────────────────────────────────
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
  const applyTheme = (t) => { document.documentElement.dataset.theme = t; };
  applyTheme(store.get("telemetry-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
  $("theme").addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(next); store.set("telemetry-theme", next);
  });

  // ── tooltip ───────────────────────────────────────────────
  const tip = $("tip");
  const showTip = (html, x, y) => {
    tip.innerHTML = html; tip.hidden = false;
    const r = tip.getBoundingClientRect();
    tip.style.left = `${Math.min(innerWidth - r.width - 8, x + 14)}px`;
    tip.style.top = `${Math.min(innerHeight - r.height - 8, y + 14)}px`;
  };
  const hideTip = () => { tip.hidden = true; };
  document.addEventListener("mouseover", (e) => {
    const el = e.target.closest("[data-tip]");
    if (el) showTip(el.dataset.tip, e.clientX, e.clientY);
  });
  document.addEventListener("mousemove", (e) => {
    const el = e.target.closest("[data-tip]");
    if (el && !tip.hidden) showTip(el.dataset.tip, e.clientX, e.clientY);
  });
  document.addEventListener("mouseout", (e) => { if (e.target.closest("[data-tip]")) hideTip(); });

  // ── small SVG marks ────────────────────────────────────────
  const spark = (vals, w = 90, h = 22, cls) => {
    const v = (vals || []).filter((x) => x != null);
    if (v.length < 2) return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"></svg>`;
    const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
    const pts = v.map((y, i) => `${(i / (v.length - 1) * (w - 2) + 1).toFixed(1)},${(h - 2 - (y - lo) / span * (h - 4)).toFixed(1)}`).join(" ");
    const c = cls || (v[v.length - 1] >= v[0] ? "var(--up)" : "var(--down)");
    return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${c}" stroke-width="1.5" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
  };
  const compBar = (v) => {
    const w = 92, h = 12, mid = w / 2;
    if (v == null) return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true"><line x1="${mid}" x2="${mid}" y1="0" y2="${h}" stroke="var(--hair-2)"/></svg>`;
    const len = Math.min(1, Math.abs(v) / 10) * (mid - 1);
    const x = v >= 0 ? mid : mid - len;
    return `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true"><rect x="1" y="5" width="${w - 2}" height="2" rx="1" fill="var(--hair)"/><rect x="${x.toFixed(1)}" y="2" width="${Math.max(1.5, len).toFixed(1)}" height="8" rx="2" fill="${v >= 0 ? "var(--pos)" : "var(--neg)"}"/><line x1="${mid}" x2="${mid}" y1="0" y2="${h}" stroke="var(--ink-3)" stroke-width="1"/></svg>`;
  };
  const r52 = (pos) => {
    if (!pos || pos.pctOfRange == null) return "—";
    const x = 4 + Math.max(0, Math.min(100, pos.pctOfRange)) / 100 * 76;
    return `<svg class="r52" viewBox="0 0 84 10" data-tip="${esc(`52-week range<br><span class=k>low</span> ${fmtPrice(pos.low)}<br><span class=k>high</span> ${fmtPrice(pos.high)}<br><span class=k>at</span> ${pos.pctOfRange.toFixed(0)}% of range`)}"><rect x="4" y="4" width="76" height="2" rx="1" fill="var(--hair-2)"/><circle cx="${x.toFixed(1)}" cy="5" r="3.5" fill="var(--accent)"/></svg>`;
  };

  // ── data loading ────────────────────────────────────────────
  async function getJSON(name) {
    const res = await fetch(`${name}?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`${name}: HTTP ${res.status}`);
    return res.json();
  }

  async function loadLive() {
    try {
      const prev = state.live;
      state.live = await getJSON("live.json");
      state.failed = false;
      try { renderAll(prev); } catch (err) { console.error("[telemetry] render", err); }
    } catch (err) {
      state.failed = true;
      console.warn("[telemetry]", err);
      if (!state.live) $("rows").innerHTML = `<tr><td colspan="11">Data could not be loaded (${esc(err.message)}). Serve this folder over HTTP — a file:// page cannot fetch its data.</td></tr>`;
    }
    updateClock();
  }

  function loadHistory() {
    const newest = state.live && Object.values(state.live.tickers).reduce((m, t) => (t.provisional ? m : t.asOf > m ? t.asOf : m), "");
    if (state.history && (!newest || state.history.asOf >= newest)) return Promise.resolve(state.history);
    if (state.history) { state.history = null; state.historyLoading = null; } // a newer day has closed
    if (!state.historyLoading) {
      state.historyLoading = getJSON("history.json").then((h) => (state.history = h)).catch((e) => { state.historyLoading = null; throw e; });
    }
    return state.historyLoading;
  }

  // ── freshness clock ─────────────────────────────────────────
  function etParts() {
    const p = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", hour: "numeric", minute: "numeric", hour12: false }).formatToParts(new Date());
    const g = (t) => p.find((x) => x.type === t)?.value;
    return { wd: g("weekday"), h: +g("hour") % 24, m: +g("minute") };
  }
  function sessionOpenNow() {
    const { wd, h, m } = etParts();
    const mins = h * 60 + m;
    return !["Sat", "Sun"].includes(wd) && mins >= 570 && mins < 960;
  }
  function updateClock() {
    const live = $("live"), label = $("live-label");
    const open = sessionOpenNow();
    const { wd, h, m } = etParts();
    const settling = !open && !["Sat", "Sun"].includes(wd) && h * 60 + m >= 960 && h * 60 + m < 980;
    $("session").textContent = open ? "OPEN" : settling ? "SETTLING" : "CLOSED";
    if (!state.live) { live.dataset.state = state.failed ? "offline" : "loading"; label.textContent = state.failed ? "OFFLINE" : "CONNECTING"; return; }
    const gen = state.live.meta.generated;
    const ageMin = (Date.now() - new Date(gen).getTime()) / 60000;
    const quoteDay = Object.values(state.live.tickers).reduce((m, t) => (t.asOf > m ? t.asOf : m), "");
    $("gen-age").textContent = `${ago(gen)} · quotes ${quoteDay || "—"}`;
    // During the session the refresh runs every 15 min; outside it, every 4 hours.
    const [amber, red] = open ? [45, 120] : [300, 720];
    let s = "fresh", text = open ? "LIVE" : "AFTER HOURS";
    if (state.failed) { s = "offline"; text = "OFFLINE"; }
    else if (ageMin > red) { s = "stale"; text = "STALE"; }
    else if (ageMin > amber) { s = "aging"; text = "DELAYED"; }
    live.dataset.state = s; label.textContent = text;
    live.title = `Data generated ${new Date(gen).toLocaleString()}. ${state.live.meta.quoteNote}`;
  }

  // ── render: strip + regime ───────────────────────────────────
  function renderStrip() {
    $("strip").innerHTML = state.live.strip.map((t) => {
      if (t.last == null) return `<div class="tile"><div class="lbl">${esc(t.label)}</div><div class="v">—</div></div>`;
      const ch = t.kind === "yield" ? `${fmtSigned(t.chgBp, 0)}bp` : fmtPct(t.chgPct);
      const val = t.kind === "yield" ? `${t.last.toFixed(2)}%` : fmtPrice(t.last);
      // VIX up is risk rising: colour by meaning, not by sign.
      const good = t.kind === "vol" ? -t.chgPct : t.chgPct;
      return `<div class="tile" data-tip="${esc(`${t.label} · ${t.symbol}<br><span class=k>as of</span> ${t.asOf}`)}"><div class="lbl">${esc(t.label)}</div>
        <div class="row"><span class="v">${val}</span><span class="d ${dirClass(good)}">${arrow(t.chgPct)} ${ch}</span></div>${spark(t.spark, 120, 18, "var(--accent)")}</div>`;
    }).join("");
  }
  function renderRegime() {
    const r = state.live.regime;
    const color = r.call === "RISK-ON" ? "var(--up)" : r.call === "RISK-OFF" ? "var(--down)" : "var(--warn)";
    $("regime-rule").textContent = r.rule;
    $("regime").innerHTML = `<div class="call" style="color:${color}">${esc(r.call)}<small>${r.passed} of ${r.measured} tests pass · VIX ${r.vix ?? "—"} · VIX/VIX3M ${r.vixTerm ?? "—"}</small></div>
      <ul class="tests">${r.tests.map((t) => `<li><span class="mark ${t.pass == null ? "na" : t.pass ? "ok" : "no"}">${t.pass == null ? "N/A" : t.pass ? "✓" : "✕"}</span>${esc(t.text)}</li>`).join("")}</ul>`;
  }

  // ── render: board ─────────────────────────────────────────────
  function renderChips() {
    const counts = {};
    Object.values(state.live.tickers).forEach((t) => (counts[t.section] = (counts[t.section] || 0) + 1));
    const items = [["all", "All", Object.keys(state.live.tickers).length], ...SECTION_ORDER.map((s) => [s, state.live.meta.sections[s], counts[s] || 0])];
    $("sections").innerHTML = items.map(([k, label, n]) => `<button class="chip" type="button" data-sec="${k}" aria-pressed="${state.section === k}">${esc(label)} <span class="k">${n}</span></button>`).join("");
  }
  const sorters = {
    composite: (a, b) => (b.composite ?? -99) - (a.composite ?? -99),
    compositeAsc: (a, b) => (a.composite ?? 99) - (b.composite ?? 99),
    chg: (a, b) => (b.chgPct ?? -9) - (a.chgPct ?? -9),
    rsi: (a, b) => (b.ind.rsi ?? -1) - (a.ind.rsi ?? -1),
    y1: (a, b) => (b.vsSpy.y1 ?? -9) - (a.vsSpy.y1 ?? -9),
  };
  function visible() {
    const q = state.q.trim().toLowerCase();
    return Object.values(state.live.tickers).filter((t) =>
      (state.section === "all" || t.section === state.section) &&
      (!q || t.symbol.toLowerCase().includes(q) || t.name.toLowerCase().includes(q)));
  }
  function row(t, prev) {
    const c = t.card, rsi = t.ind.rsi;
    const changed = prev && prev.price !== t.price;
    const dims = DIMS.map(([k, label]) => {
      const v = t.dims[k];
      if (v == null) return `<span style="background:var(--panel-2);outline:1px dashed var(--hair-2)" data-tip="${esc(`${label}: n/a`)}"></span>`;
      const fill = v == null ? "var(--mid)" : `color-mix(in srgb, ${v >= 0 ? "var(--pos)" : "var(--neg)"} ${Math.round(Math.min(1, Math.abs(v) / 2) * 100)}%, var(--mid))`;
      return `<span style="background:${fill}" data-tip="${esc(`${label} ${fmtSigned(v, 2)} of ±2`)}"></span>`;
    }).join("");
    const sent = SIG.map(([k, letter, label]) => {
      const ev = c.evidence.find((e) => e.signal.startsWith(label.split(" ")[0])) || { stance: "na", reading: "n/a" };
      const glyph = ev.stance === "confirms" ? "+" : ev.stance === "contradicts" ? "−" : ev.stance === "na" ? "·" : "=";
      return `<span class="${ev.stance}" data-tip="${esc(`${label}: ${ev.stance === "na" ? "n/a" : ev.stance}<br>${esc(ev.reading)}`)}">${letter}${glyph}</span>`;
    }).join("");
    const asOf = t.provisional ? "" : (t.asOf !== state.live.tickers.SPY?.asOf ? `<span class="asof">as of ${t.asOf}</span>` : "");
    return `<tr class="t" tabindex="0" data-sym="${esc(t.symbol)}" aria-selected="${state.selected === t.symbol}">
      <td><span class="sym">${esc(t.symbol)}</span><span class="nm">${esc(t.name)}</span></td>
      <td class="num${changed ? " flash" : ""}">${fmtPrice(t.price)}${asOf}</td>
      <td class="num ${dirClass(t.chgPct)}">${arrow(t.chgPct)} ${fmtPct(t.chgPct)}</td>
      <td style="width:96px">${spark(t.spark)}</td>
      <td><div class="comp">${compBar(t.composite)}<b class="${t.composite >= 0 ? "" : ""}">${fmtSigned(t.composite, 1)}</b></div></td>
      <td><div class="dims">${dims}</div></td>
      <td class="num">${rsi == null ? "—" : rsi.toFixed(0)}</td>
      <td class="num ${dirClass(t.ind.price_vs_sma200)}">${t.ind.price_vs_sma200 == null ? "—" : fmtSigned(t.ind.price_vs_sma200, 1) + "%"}</td>
      <td>${r52(t.range52)}</td>
      <td><span class="pill ${c.action}${c.watch ? " watch" : ""}" ${c.watch ? `data-tip="${esc(esc(c.watch))}"` : ""}>${c.action}${c.provisional && c.action !== "HOLD" ? "<sup title='Intraday: can change before the close'>*</sup>" : ""}</span></td>
      <td><div class="sent">${sent}</div></td></tr>`;
  }
  function renderBoard(prevLive) {
    const rows = visible();
    const prev = prevLive ? prevLive.tickers : null;
    let html = "";
    if (state.sort === "section") {
      for (const sec of SECTION_ORDER) {
        const group = rows.filter((t) => t.section === sec);
        if (!group.length) continue;
        html += `<tr class="sec"><td colspan="11">${esc(state.live.meta.sections[sec])}</td></tr>`;
        html += group.map((t) => row(t, prev && prev[t.symbol])).join("");
      }
    } else {
      html = rows.sort(sorters[state.sort]).map((t) => row(t, prev && prev[t.symbol])).join("");
    }
    $("rows").innerHTML = html || `<tr><td colspan="11" class="hint">No tickers match.</td></tr>`;
  }

  // ── render: ticker card ─────────────────────────────────────────
  function stanceWord(s) { return s === "confirms" ? "+ confirms" : s === "contradicts" ? "− contradicts" : s === "na" ? "n/a" : "= neutral"; }
  async function renderDetail() {
    const box = $("detail");
    const t = state.selected && state.live.tickers[state.selected];
    if (!t) { box.innerHTML = `<div class="panel-h"><h2 id="detail-h">Ticker card</h2><span class="hint">Select a row above.</span></div>`; return; }
    const c = t.card, p = state.live.meta.profile;
    const drivers = c.because.map((d, i) => `<li><span class="n">${["X", "Y", "Z"][i] || i + 1}</span><div><span class="d">${esc(d.label)} ${fmtSigned(d.score, 2)}</span> <span class="${d.reads === "bullish" ? "up" : d.reads === "bearish" ? "down" : "flat"}">· reads ${d.reads}</span><p>${esc(d.text)}</p></div></li>`).join("");
    const ev = c.evidence.map((e) => `<tr><td>${esc(e.signal)}</td><td>${esc(e.reading)}</td><td class="st ${e.stance}">${stanceWord(e.stance)}</td></tr>`).join("");
    const r = t.returns, v = t.vsSpy;
    box.innerHTML = `
      <div class="panel-h"><h2 id="detail-h">Ticker card · ${esc(t.symbol)}</h2><span class="hint">${esc(t.note)}</span></div>
      <div class="detail-grid">
        <article class="cardx" aria-label="Teaching card">
          <h3>${esc(t.symbol)} <span class="${dirClass(t.chgPct)}" style="font-size:14px">${fmtPrice(t.price)} ${arrow(t.chgPct)} ${fmtPct(t.chgPct)}</span></h3>
          <div class="sub">${esc(t.name)} · composite <b class="mono">${fmtSigned(t.composite, 2)}</b> of ±10${c.provisional ? " · <span title='Includes today’s still-forming bar'>provisional (intraday)</span>" : ""}</div>
          ${(t.flags || []).map((f) => `<p class="watch">${esc(f)}</p>`).join("")}
          <div class="because">Because</div>
          <ol class="drivers">${drivers || "<li><span class='n'>—</span><div>No dimension moved the composite.</div></li>"}</ol>
          <div class="verdict">
            <div class="arrow">→ THE RULE SAYS</div>
            <div class="a ${c.action}">${c.action}</div>
            <dl><dt>IF YOU HOLD IT</dt><dd>${esc(c.ifHold)}</dd><dt>IF YOU DON'T</dt><dd>${esc(c.ifNot)}</dd></dl>
            ${c.watch ? `<p class="watch">${esc(c.watch)}</p>` : ""}
            <p class="rule">${esc(c.rule)} Weekly closes: ${t.weekly.map((w) => `${w.date.slice(5)} ${fmtSigned(w.composite, 1)}`).join(" · ") || "—"}.</p>
          </div>
          <div class="because">Measured sentiment — evidence only, never changes the rule</div>
          <table class="ev"><tbody>${ev}</tbody></table>
        </article>
        <div class="charts">
          <div class="chart-h">
            <span class="key"><i style="background:var(--price)"></i>price</span>
            <span class="key"><i style="background:var(--s1)"></i>SMA 50</span>
            <span class="key"><i style="background:var(--s2)"></i>SMA 200</span>
            <span class="key"><i style="background:var(--s7)"></i>Bollinger 20,2</span>
            <span class="key"><i style="background:none;border-top:1px dashed var(--ink-3)"></i>support / resistance</span>
            <div class="ranges">${RANGES.map(([l, n]) => `<button type="button" data-range="${n}" aria-pressed="${state.range === n}">${l}</button>`).join("")}</div>
          </div>
          <div id="chart"><p class="hint">Loading chart history…</p></div>
          <div class="facts">
            <div class="fact"><span class="k">RSI 14</span><span class="v">${t.ind.rsi?.toFixed(1) ?? "—"}</span></div>
            <div class="fact"><span class="k">ADX</span><span class="v">${t.ind.adx?.toFixed(1) ?? "—"}</span></div>
            <div class="fact"><span class="k">vs SMA 50</span><span class="v ${dirClass(t.pctSma50)}">${fmtPct(t.pctSma50, 1)}</span></div>
            <div class="fact"><span class="k">vs SMA 200</span><span class="v ${dirClass(t.ind.price_vs_sma200)}">${t.ind.price_vs_sma200 == null ? "—" : fmtSigned(t.ind.price_vs_sma200, 1) + "%"}</span></div>
            <div class="fact"><span class="k">1M · vs SPY</span><span class="v">${fmtPct(r.m1, 1)} <span class="${dirClass(v.m1)}">${fmtSigned(v.m1 == null ? null : v.m1 * 100, 1)}pp</span></span></div>
            <div class="fact"><span class="k">1Y · vs SPY</span><span class="v">${fmtPct(r.y1, 1)} <span class="${dirClass(v.y1)}">${fmtSigned(v.y1 == null ? null : v.y1 * 100, 1)}pp</span></span></div>
          </div>
        </div>
      </div>`;
    try {
      const h = await loadHistory();
      if (state.selected === t.symbol) drawChart(t, h.tickers[t.symbol]);
    } catch (e) {
      $("chart").innerHTML = `<p class="hint">Chart history unavailable (${esc(e.message)}).</p>`;
    }
  }

  // ── the drill-down chart ────────────────────────────────────────
  function drawChart(t, hist) {
    const el = $("chart");
    if (!el) return;
    if (!hist || !hist.bars.length) { el.innerHTML = `<p class="hint">No chart history for ${t.symbol}.</p>`; return; }
    const n = state.range;
    let bars = hist.bars.slice(-n), ov = {};
    for (const k in hist.ov) ov[k] = hist.ov[k].slice(-n);
    // Append today's still-forming bar from live.json, drawn dashed and with no overlay values.
    const today = t.today && t.today[0] > bars[bars.length - 1][0] ? t.today : null;
    const forming = Boolean(today && t.provisional);
    if (today) { bars = [...bars, today]; for (const k in ov) ov[k] = [...ov[k], null]; }

    const W = Math.max(320, el.clientWidth || 720), padL = 8, padR = 58;
    const Hp = 250, Hv = 46, Hr = 70, Hm = 70, gap = 14;
    const H = Hp + Hv + Hr + Hm + gap * 3 + 18;
    const iw = W - padL - padR, step = iw / bars.length, bw = Math.max(1, Math.min(9, step * 0.62));
    const X = (i) => padL + step * (i + 0.5);

    const lv = hist.levels || {};
    const lows = bars.map((b) => b[3] ?? b[4]).filter((x) => x != null), highs = bars.map((b) => b[2] ?? b[4]).filter((x) => x != null);
    let lo = Math.min(...lows, ...(ov.bbL || []).filter((x) => x != null));
    let hi = Math.max(...highs, ...(ov.bbU || []).filter((x) => x != null));
    if (!(hi > lo)) { hi = (hi || 1) * 1.01; lo = (lo || 1) * 0.99; }
    const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
    const Y = (v) => 8 + (hi - v) / (hi - lo) * (Hp - 16);
    const line = (arr, y0, Yf) => arr.map((v, i) => v == null ? null : `${X(i).toFixed(1)},${Yf(v).toFixed(1)}`).reduce((acc, p) => { if (p == null) acc.push([]); else acc[acc.length - 1].push(p); return acc; }, [[]]).filter((s) => s.length > 1).map((s) => `M${s.join("L")}`).join("");

    let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${t.symbol} price chart with SMA, Bollinger bands, volume, RSI and MACD">`;
    // grid + price axis
    const ticks = 5;
    for (let i = 0; i <= ticks; i++) {
      const v = lo + (hi - lo) * i / ticks, y = Y(v);
      svg += `<line x1="${padL}" x2="${W - padR}" y1="${y}" y2="${y}" stroke="var(--hair)" stroke-width="1"/><text x="${W - padR + 6}" y="${y + 4}" fill="var(--ink-3)" font-size="10" font-family="var(--mono)">${fmtPrice(v)}</text>`;
    }
    // Bollinger band
    if (ov.bbU) {
      const up = ov.bbU.map((v, i) => v == null ? null : [X(i), Y(v)]).filter(Boolean);
      const dn = ov.bbL.map((v, i) => v == null ? null : [X(i), Y(v)]).filter(Boolean).reverse();
      if (up.length > 1) svg += `<path d="M${up.map((p) => p.map((q) => q.toFixed(1)).join(",")).join("L")}L${dn.map((p) => p.map((q) => q.toFixed(1)).join(",")).join("L")}Z" fill="var(--s7)" opacity="0.10"/>`;
      svg += `<path d="${line(ov.bbU, 0, Y)}" fill="none" stroke="var(--s7)" stroke-width="1" opacity="0.7"/><path d="${line(ov.bbL, 0, Y)}" fill="none" stroke="var(--s7)" stroke-width="1" opacity="0.7"/>`;
    }
    // support / resistance (from iscore.ranges, completed bars)
    const piv = lv.pivots || {};
    // Nearest two of each side; a level whose label would collide with one already drawn is
    // dropped rather than overprinted.
    const drawn = [];
    [...(piv.support || []).slice(0, 2).map((p) => ["S", p]), ...(piv.resistance || []).slice(0, 2).map((p) => ["R", p])].forEach(([kind, p]) => {
      if (p.price < lo || p.price > hi) return;
      const y = Y(p.price);
      if (drawn.some((d) => Math.abs(d - y) < 13)) return;
      drawn.push(y);
      svg += `<line x1="${padL}" x2="${W - padR}" y1="${y}" y2="${y}" stroke="var(--ink-3)" stroke-dasharray="3 4" stroke-width="1"/><text x="${padL + 4}" y="${y - 3}" fill="var(--ink-2)" font-size="10" font-family="var(--mono)" paint-order="stroke" stroke="var(--panel)" stroke-width="3">${kind} ${fmtPrice(p.price)} · ${p.touches}×</text>`;
    });
    // candles: up = hollow, down = filled (shape carries direction, not colour alone)
    bars.forEach((b, i) => {
      const [, o, h, l, c] = b; if (c == null) return;
      const up = c >= (o ?? c), x = X(i), col = up ? "var(--up)" : "var(--down)";
      const y1 = Y(Math.max(o ?? c, c)), y2 = Y(Math.min(o ?? c, c));
      const dash = forming && i === bars.length - 1 ? ` stroke-dasharray="2 2"` : "";
      svg += `<line x1="${x}" x2="${x}" y1="${Y(h ?? c)}" y2="${Y(l ?? c)}" stroke="${col}" stroke-width="1"${dash}/>`;
      svg += `<rect x="${(x - bw / 2).toFixed(1)}" y="${y1.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, y2 - y1).toFixed(1)}" fill="${up ? "var(--panel)" : col}" stroke="${col}" stroke-width="1"${dash}/>`;
    });
    if (ov.sma50) svg += `<path d="${line(ov.sma50, 0, Y)}" fill="none" stroke="var(--s1)" stroke-width="2"/>`;
    if (ov.sma200) svg += `<path d="${line(ov.sma200, 0, Y)}" fill="none" stroke="var(--s2)" stroke-width="2"/>`;
    // last price tag
    const lastC = bars[bars.length - 1][4];
    svg += `<rect x="${W - padR + 2}" y="${Y(lastC) - 8}" width="${padR - 4}" height="16" rx="3" fill="var(--accent)"/><text x="${W - padR + 6}" y="${Y(lastC) + 4}" fill="var(--ground)" font-size="10" font-weight="700" font-family="var(--mono)">${fmtPrice(lastC)}</text>`;

    // volume
    let y0 = Hp + gap;
    const vmax = Math.max(...bars.map((b) => b[5] || 0)) || 1;
    svg += `<text x="${padL}" y="${y0 + 9}" fill="var(--ink-3)" font-size="10" font-family="var(--mono)">VOLUME</text>`;
    bars.forEach((b, i) => {
      const hgt = (b[5] || 0) / vmax * (Hv - 12);
      svg += `<rect x="${(X(i) - bw / 2).toFixed(1)}" y="${(y0 + Hv - hgt).toFixed(1)}" width="${bw.toFixed(1)}" height="${hgt.toFixed(1)}" fill="var(--ink-3)" opacity="0.45"/>`;
    });

    // RSI
    y0 += Hv + gap;
    const YR = (v) => y0 + (100 - v) / 100 * Hr;
    svg += `<rect x="${padL}" y="${YR(70)}" width="${iw}" height="${YR(30) - YR(70)}" fill="var(--accent)" opacity="0.05"/>`;
    [30, 70].forEach((v) => { svg += `<line x1="${padL}" x2="${W - padR}" y1="${YR(v)}" y2="${YR(v)}" stroke="var(--hair-2)" stroke-dasharray="2 3"/><text x="${W - padR + 6}" y="${YR(v) + 4}" fill="var(--ink-3)" font-size="10" font-family="var(--mono)">${v}</text>`; });
    svg += `<text x="${padL}" y="${y0 + 9}" fill="var(--ink-3)" font-size="10" font-family="var(--mono)">RSI 14</text>`;
    if (ov.rsi) svg += `<path d="${line(ov.rsi, 0, YR)}" fill="none" stroke="var(--accent)" stroke-width="1.5"/>`;

    // MACD
    y0 += Hr + gap;
    const mvals = [...(ov.macdHist || []), ...(ov.macd || []), ...(ov.macdSig || [])].filter((x) => x != null);
    const mabs = Math.max(...mvals.map(Math.abs), 1e-9);
    const YM = (v) => y0 + Hm / 2 - v / mabs * (Hm / 2 - 4);
    svg += `<line x1="${padL}" x2="${W - padR}" y1="${YM(0)}" y2="${YM(0)}" stroke="var(--hair-2)"/><text x="${padL}" y="${y0 + 9}" fill="var(--ink-3)" font-size="10" font-family="var(--mono)">MACD 12,26,9</text>`;
    (ov.macdHist || []).forEach((v, i) => {
      if (v == null) return;
      const y = Math.min(YM(v), YM(0)), hh = Math.abs(YM(v) - YM(0));
      svg += `<rect x="${(X(i) - bw / 2).toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0.5, hh).toFixed(1)}" fill="${v >= 0 ? "var(--pos)" : "var(--neg)"}" opacity="0.7"/>`;
    });
    if (ov.macd) svg += `<path d="${line(ov.macd, 0, YM)}" fill="none" stroke="var(--s1)" stroke-width="1.5"/><path d="${line(ov.macdSig, 0, YM)}" fill="none" stroke="var(--s2)" stroke-width="1.5"/>`;

    // date axis
    const yA = H - 4;
    [0, Math.floor(bars.length / 2), bars.length - 1].forEach((i, k) => {
      svg += `<text x="${X(i)}" y="${yA}" fill="var(--ink-3)" font-size="10" font-family="var(--mono)" text-anchor="${["start", "middle", "end"][k]}">${bars[i][0]}</text>`;
    });
    // crosshair layer
    svg += `<line id="xh" x1="0" x2="0" y1="0" y2="${H - 16}" stroke="var(--accent)" stroke-width="1" opacity="0"/><rect id="hit" x="${padL}" y="0" width="${iw}" height="${H - 16}" fill="transparent"/>`;
    svg += `</svg>`;
    el.innerHTML = svg;

    const hit = el.querySelector("#hit"), xh = el.querySelector("#xh"), root = el.querySelector("svg");
    hit.addEventListener("mousemove", (e) => {
      const pt = root.getBoundingClientRect(), scale = W / pt.width;
      const i = Math.max(0, Math.min(bars.length - 1, Math.floor(((e.clientX - pt.left) * scale - padL) / step)));
      const b = bars[i];
      xh.setAttribute("x1", X(i)); xh.setAttribute("x2", X(i)); xh.setAttribute("opacity", 0.6);
      const f = (k, v, d = 2) => v == null ? "" : `<br><span class=k>${k}</span> ${typeof v === "number" ? v.toFixed(d) : v}`;
      showTip(`<b>${b[0]}</b>${forming && i === bars.length - 1 ? " · forming" : ""}${f("open", b[1])}${f("high", b[2])}${f("low", b[3])}${f("close", b[4])}${f("vol", b[5] ? (b[5] / 1e6).toFixed(2) + "M" : null)}${f("SMA50", ov.sma50?.[i])}${f("SMA200", ov.sma200?.[i])}${f("RSI", ov.rsi?.[i], 1)}${f("MACD", ov.macdHist?.[i], 3)}`, e.clientX, e.clientY);
    });
    hit.addEventListener("mouseleave", () => { xh.setAttribute("opacity", 0); hideTip(); });
  }

  // ── render: lens + relative strength + method ──────────────────────
  function renderLens() {
    const L = state.live.lens, showE = L.basis === "portfolio";
    $("lens-note").textContent = `${L.basisNote}. Trailing ${L.window}-day correlation of daily returns, lowest first: the top rows move least with the portfolio. Blue bars move against it; orange bars move with it.`;
    const bar = (v) => {
      if (v == null) return "—";
      const w = 200, mid = w / 2, len = Math.abs(v) * (mid - 2), x = v >= 0 ? mid : mid - len;
      return `<svg viewBox="0 0 ${w} 16" preserveAspectRatio="none" aria-hidden="true"><rect x="2" y="7" width="${w - 4}" height="2" fill="var(--hair)"/><rect x="${x}" y="3" width="${Math.max(1.5, len)}" height="10" rx="2" fill="${v >= 0 ? "var(--neg)" : "var(--pos)"}"/><line x1="${mid}" x2="${mid}" y1="0" y2="16" stroke="var(--ink-3)"/></svg>`;
    };
    const head = `<div class="lens-row head"><span>Ticker</span><span>Correlation −1 … 0 … +1</span><span class="num">${showE ? "Portfolio" : "Basis"}</span><span class="num">${showE ? "Brokerage" : "—"}</span><span class="num comp-c">Composite</span></div>`;
    $("lens").innerHTML = head + L.rows.map((r) => {
      const t = state.live.tickers[r.symbol] || {};
      return `<div class="lens-row" data-sym="${esc(r.symbol)}" tabindex="0" data-tip="${esc(`${esc(r.symbol)}<br><span class=k>vs basis</span> ${r.total ?? "—"}<br><span class=k>vs SPY</span> ${r.spy ?? "—"}${showE ? `<br><span class=k>vs sleeve</span> ${r.sleeve ?? "—"}` : ""}`)}">
        <span><span class="sym">${esc(r.symbol)}</span><span class="note">${esc(t.note || "")}</span></span>${bar(r.total)}
        <span class="num">${r.total == null ? "—" : r.total.toFixed(2)}</span><span class="num">${showE && r.sleeve != null ? r.sleeve.toFixed(2) : "—"}</span>
        <span class="num comp-c">${fmtSigned(r.composite, 1)}</span></div>`;
    }).join("");
  }
  function renderRS() {
    const rows = visible().filter((t) => t.symbol !== "SPY");
    const cells = (v) => `<div class="c" style="background:${mixPolar(v, 0.2)}">${v == null ? "—" : fmtSigned(v * 100, 1)}</div>`;
    $("rs").innerHTML = `<div class="h">TICKER</div><div class="h">1M</div><div class="h">3M</div><div class="h">6M</div><div class="h">1Y</div>` +
      rows.map((t) => `<div class="t" data-sym="${t.symbol}">${t.symbol}</div>${cells(t.vsSpy.m1)}${cells(t.vsSpy.m3)}${cells(t.vsSpy.m6)}${cells(t.vsSpy.y1)}`).join("");
  }
  function renderMethod() {
    const m = state.live.meta, p = m.profile;
    $("method").innerHTML = `
      <h3>Composite</h3><p>The iscore engine scores each ticker on five dimensions — trend, momentum, volatility, volume and market — each on ±2, and sums them with equal weights to a composite on ±10. The same engine has a walk-forward backtest (2019–2025) behind its rules. ${esc(m.breadthNote)}</p>
      <h3>The rule (A)</h3><p>${esc(p.name)} profile: <b>Enter</b> when the composite reaches +${p.enter}. <b>Trim</b> 25% after ${p.trimWeeks} consecutive weekly closes at or below ${p.trim}. <b>Exit</b> after ${p.exitWeeks} weekly closes at or below ${p.exit}. Otherwise <b>Hold</b>. A ◷ marks a rule one step from firing. During the session the composite includes the day's still-forming bar and is marked provisional; the weekly rules use completed weeks only.</p>
      <h3>Because (X, Y, Z)</h3><p>The three dimensions that moved the composite most, each explained through the indicator that pushed it that way, with its number. iscore scores some readings contrarian: a deeply oversold RSI counts as bullish momentum.</p>
      <h3>Measured sentiment</h3><p>Counts, not opinions. Analysts: rating changes and price-target moves over 90 days. Insiders: open-market purchases and sales on SEC Form 4 over 6 months — grants, exercises and tax sales excluded; purchases count as a signal, sales mostly do not. Short interest: change vs the prior month beyond ±10%. Options: put/call volume above 1.2 or below 0.6. Each is marked as confirming or contradicting the rule's direction and <b>never changes the rule</b>. Refreshed daily${m.sentimentAt ? ` (last ${ago(m.sentimentAt)})` : ""}.</p>
      <h3>Regime</h3><p>${esc(state.live.regime.rule)} The four tests are listed with the call; none of them feed the composite.</p>
      <h3>Diversifier lens</h3><p>Candidates chosen to fill what a US-heavy, tech-tilted portfolio with core bonds lacks: non-US equity, real assets, trend and tail hedges, inflation protection, defensive sectors. Ranked by how little they move with the portfolio. Low correlation is a reason to look, not a reason to buy.</p>
      <h3>Data</h3><p>${esc(m.quoteNote)} Mutual funds price once a day after the close. Refreshed every 15 minutes in US market hours and every 4 hours otherwise.${m.missing.length ? ` No usable history: ${esc(m.missing.join(", "))}.` : ""}</p>`;
    $("foot-note").textContent = `Generated ${new Date(m.generated).toLocaleString()} · sentiment ${m.sentimentAt ? new Date(m.sentimentAt).toLocaleString() : "unavailable"}.`;
  }

  function renderAll(prev) {
    renderStrip(); renderRegime(); renderChips(); renderBoard(prev); renderLens(); renderRS(); renderMethod();
    if (!state.selected) {
      let fromHash = "";
      try { fromHash = decodeURIComponent(location.hash.slice(1)).toUpperCase(); } catch { /* malformed hash */ }
      state.selected = state.live.tickers[fromHash] ? fromHash : null;
    }
    const sel = state.selected;
    const before = prev && sel ? JSON.stringify(prev.tickers[sel]) : null;
    if (sel && (!prev || before !== JSON.stringify(state.live.tickers[sel]))) renderDetail();
  }

  // ── interaction ─────────────────────────────────────────────────
  function select(sym, scroll) {
    if (!state.live.tickers[sym]) return;
    state.selected = sym;
    history.replaceState(null, "", `#${sym}`);
    document.querySelectorAll("#rows tr.t").forEach((tr) => tr.setAttribute("aria-selected", tr.dataset.sym === sym));
    renderDetail();
    if (scroll) $("detail").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }
  document.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (chip) { state.section = chip.dataset.sec; renderChips(); renderBoard(); renderRS(); return; }
    const rng = e.target.closest("[data-range]");
    if (rng) { state.range = +rng.dataset.range; renderDetail(); return; }
    const sym = e.target.closest("[data-sym]");
    if (sym) select(sym.dataset.sym, !sym.closest("#rows"));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const sym = e.target.closest?.("[data-sym]");
    if (sym && (sym.tagName === "TR" || sym.classList.contains("lens-row"))) { e.preventDefault(); select(sym.dataset.sym, true); }
  });
  $("q").addEventListener("input", (e) => { state.q = e.target.value; renderBoard(); renderRS(); });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; renderBoard(); });
  $("refresh").addEventListener("click", loadLive);
  let resizeT;
  addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => state.selected && state.history && drawChart(state.live.tickers[state.selected], state.history.tickers[state.selected]), 150); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loadLive(); });

  loadLive();
  setInterval(loadLive, POLL_MS);
  setInterval(updateClock, 30 * 1000);
})();
