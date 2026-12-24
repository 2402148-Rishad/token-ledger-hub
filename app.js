(() => {
  "use strict";

  const RATES_KEY = "tokenHub.apiRates.v1";
  const BUDGET_KEY = "tokenHub.monthlyBudget.v1";
  const LONG_CTX_THRESHOLD = 272000;
  const DEFAULT_SESSION_LIMIT = 50;

  const PROV_META = {
    antigravity: { name: "Antigravity", short: "AG", dot: "ed-dot--ag", sw: "swatch--ag", colorVar: "--prov-ag" },
    codex: { name: "Codex", short: "CX", dot: "ed-dot--cx", sw: "swatch--cx", colorVar: "--prov-cx" },
    claude: { name: "Claude Code", short: "CL", dot: "ed-dot--cl", sw: "swatch--cl", colorVar: "--prov-cl" },
  };

  // Published Dec 2026 standard API rates (USD per 1M tokens).
  // Matches exact verified rates across all three sibling ledgers.
  const DEFAULT_RATES = [
    // Antigravity
    { key: "ag:gemini-4-carbon", provider: "antigravity", prefix: "gemini-4-carbon", label: "Gemini 4 Carbon", input: 4.0, cw_5m: 0, cw_1h: 0, cached: 0.2, output: 20.0, hasCw: false },
    { key: "ag:gemini-4-neon", provider: "antigravity", prefix: "gemini-4-neon", label: "Gemini 4 Neon", input: 3.0, cw_5m: 0, cw_1h: 0, cached: 0.15, output: 15.0, hasCw: false },
    { key: "ag:gemini-4-hydrogen", provider: "antigravity", prefix: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen", input: 1.5, cw_5m: 0, cw_1h: 0, cached: 0.075, output: 7.5, hasCw: false },
    { key: "ag:gemini-helium", provider: "antigravity", prefix: "gemini-helium", label: "Gemini Helium", input: 1.5, cw_5m: 0, cw_1h: 0, cached: 0.075, output: 7.5, hasCw: false },
    { key: "ag:claude-opus-5-5", provider: "antigravity", prefix: "claude-opus-5-5", label: "Claude Opus 5.5 (AG)", input: 4.0, cw_5m: 0, cw_1h: 0, cached: 0.2, output: 20.0, hasCw: false },
    { key: "ag:claude-sonnet-5-5", provider: "antigravity", prefix: "claude-sonnet-5-5", label: "Claude Sonnet 5.5 (AG)", input: 2.0, cw_5m: 0, cw_1h: 0, cached: 0.1, output: 10.0, hasCw: false },
    { key: "ag:unknown", provider: "antigravity", prefix: "__unmapped__", label: "AG unknown", input: null, cw_5m: null, cw_1h: null, cached: null, output: null, hasCw: false },
    // Codex
    { key: "cx:gpt-6.3-astra", provider: "codex", prefix: "gpt-6.3-astra", label: "GPT-6.3 Astra", input: 8.0, cw_5m: 0, cw_1h: 0, cached: 0.4, output: 40.0, hasCw: false },
    { key: "cx:gpt-6.2-astra", provider: "codex", prefix: "gpt-6.2-astra", label: "GPT-6.2 Astra", input: 8.0, cw_5m: 0, cw_1h: 0, cached: 0.4, output: 40.0, hasCw: false },
    { key: "cx:gpt-6.2-sol", provider: "codex", prefix: "gpt-6.2-sol", label: "GPT-6.2 Sol", input: 2.0, cw_5m: 0, cw_1h: 0, cached: 0.1, output: 10.0, hasCw: false },
    { key: "cx:gpt-6.1-sol", provider: "codex", prefix: "gpt-6.1-sol", label: "GPT-6.1 Sol", input: 2.0, cw_5m: 0, cw_1h: 0, cached: 0.1, output: 10.0, hasCw: false },
    { key: "cx:gpt-6.1-terra", provider: "codex", prefix: "gpt-6.1-terra", label: "GPT-6.1 Terra", input: 1.0, cw_5m: 0, cw_1h: 0, cached: 0.05, output: 5.0, hasCw: false },
    { key: "cx:codex-auto-review", provider: "codex", prefix: "codex-auto-review", label: "Codex Auto Review", input: null, cw_5m: null, cw_1h: null, cached: null, output: null, hasCw: false },
    // Claude Code
    { key: "cl:claude-fable-5-2", provider: "claude", prefix: "claude-fable-5-2", label: "Claude Fable 5.2", input: 8.0, cw_5m: 10.0, cw_1h: 16.0, cached: 0.2, output: 40.0, hasCw: true },
    { key: "cl:claude-opus-5-5", provider: "claude", prefix: "claude-opus-5-5", label: "Claude Opus 5.5", input: 4.0, cw_5m: 5.0, cw_1h: 8.0, cached: 0.2, output: 20.0, hasCw: true },
    { key: "cl:claude-sonnet-5-5", provider: "claude", prefix: "claude-sonnet-5-5", label: "Claude Sonnet 5.5", input: 2.0, cw_5m: 2.5, cw_1h: 4.0, cached: 0.1, output: 10.0, hasCw: true },
    { key: "cl:claude-haiku-5-5", provider: "claude", prefix: "claude-haiku-5-5", label: "Claude Haiku 5.5", input: 0.1, cw_5m: 0.125, cw_1h: 0.2, cached: 0.01, output: 0.5, hasCw: true },
  ];

  function loadJson(key, fb) {
    try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fb; } catch { return fb; }
  }
  function saveJson(key, val) {
    try {
      if (val === null || (typeof val === "object" && Object.keys(val).length === 0)) localStorage.removeItem(key);
      else localStorage.setItem(key, JSON.stringify(val));
    } catch {}
  }

  function initialViewFromUrl() {
    const p = location.pathname.replace(/\/+$/, "").slice(1);
    if (["antigravity", "codex", "claude"].includes(p)) return p;
    const qp = new URLSearchParams(location.search).get("view");
    if (["all", "antigravity", "codex", "claude"].includes(qp)) return qp;
    return "all";
  }

  function localTzLabel() {
    const offsetMin = -new Date().getTimezoneOffset();
    if (offsetMin === 0) return "UTC";
    const sign = offsetMin >= 0 ? "+" : "-";
    const abs = Math.abs(offsetMin);
    const hrs = Math.floor(abs / 60), mins = abs % 60;
    return mins === 0 ? `UTC${sign}${hrs}` : `UTC${sign}${hrs}:${String(mins).padStart(2, "0")}`;
  }

  const TZ = localTzLabel();

  const state = {
    view: initialViewFromUrl(),
    range: "all",
    search: "",
    modelFilter: "",
    convFilter: "",
    activeTab: "convs",
    chartWin: "60m",
    chartMode: "tokens",
    convSort: { key: "lastTs", dir: "desc" },
    modelSort: { key: "cost", dir: "desc" },
    dailySort: { key: "day", dir: "desc" },
    receiptSort: "recent",
    showAllConvs: false,
    hoverSeries: null,
    hoverBin: -1,
    lastBins: [],
    chartGeom: null,

    events: [],
    byUid: new Map(),
    sources: {},
    codexRateLimits: null,
    claudeCostMeta: null,
    claudeSessionMeta: new Map(),
    freshUids: new Set(),
    hasConnectedOnce: false,

    rateOverrides: loadJson(RATES_KEY, {}),
    monthlyBudget: (() => { const v = localStorage.getItem(BUDGET_KEY); return v && Number(v) > 0 ? Number(v) : null; })(),
  };

  const el = Object.fromEntries([
    "brandTitle", "editionMeta", "exportBtn", "exportMenu", "btnExportCsv", "btnExportJson", "btnCopyMd",
    "helpBtn", "helpModal", "closeHelpBtn", "statusPill", "statusText", "toast",
    "searchInput", "modelFilter", "convFilter", "clearFiltersBtn",
    "cardCost", "leadCostLabel", "valCost", "subCost", "valTotal", "subTotal",
    "budgetWrap", "budgetLabel", "budgetPct", "budgetFill",
    "valRate", "subRate", "valCacheHit", "subCacheHit", "valAvg", "subAvg",
    "pulseExtraKey", "valExtra", "subExtra", "pulseLinesItem", "valAdded", "valRemoved",
    "providerStrip", "quotaStrip", "q1Label", "q1Pct", "q1Fill", "q1Meta", "q2Label", "q2Pct", "q2Fill", "q2Meta",
    "flowMeta", "flowInsight", "flowStage", "flowSvg", "flowLegend",
    "chartTitle", "chartMeta", "modeTokens", "modeCost", "chartWrap", "usageChart", "chartTooltip",
    "ledgerTools", "sortSelect",
    "countConvs", "countModels", "countDaily", "countRates",
    "convHead", "convBody", "convFootInfo", "toggleAllConvsBtn",
    "modelHead", "modelBody", "dailyHead", "dailyBody",
    "recordsGrid", "providerTableBody",
    "budgetInput", "ratesStatus", "resetRatesBtn", "ratesBody",
    "receiptScope", "receiptCount", "receiptSort", "feedBody", "receiptTotal", "receiptSteps", "receiptTokens", "receiptBarcode",
    "sourcesSummary", "lastSync",
  ].map((id) => [id, document.getElementById(id)]));

  function readToken(n, fb) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim() || fb; }
  function getPalette() {
    return {
      input: readToken("--series-input", "#c93b1a"),
      cwrite: readToken("--series-cwrite", "#8a6d1f"),
      cached: readToken("--series-cached", "#68665f"),
      output: readToken("--series-output", "#1a664d"),
      inputSoft: readToken("--series-input-soft", "rgba(201,59,26,0.14)"),
      cwriteSoft: readToken("--series-cwrite-soft", "rgba(138,109,31,0.15)"),
      cachedSoft: readToken("--series-cached-soft", "rgba(104,102,95,0.14)"),
      outputSoft: readToken("--series-output-soft", "rgba(26,102,77,0.14)"),
      ag: readToken("--prov-ag", "#c93b1a"),
      cx: readToken("--prov-cx", "#1b4d8f"),
      cl: readToken("--prov-cl", "#1d5f6a"),
      ink: readToken("--ink", "#151614"),
      muted: readToken("--muted", "#5c5e58"),
      rule: readToken("--rule", "#c9c5bc"),
      ruleSoft: readToken("--rule-soft", "#dbd7ce"),
      mono: readToken("--font-mono", "ui-monospace, monospace"),
      display: readToken("--font-display", "Georgia, serif"),
    };
  }

  function esc(s) { return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"); }
  function fmtNum(n) { return Number(n || 0).toLocaleString(); }
  function fmtCompact(n) {
    if (n >= 1e9) return (n / 1e9).toFixed(2).replace(/\.?0+$/, "") + "B";
    if (n >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
    if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1).replace(/\.0$/, "") + "k";
    return String(Math.round(n));
  }
  function fmtPct(p, t) {
    if (!t) return "0%";
    const v = (p / t) * 100;
    if (v > 0 && v < 0.05) return "<0.1%";
    return v.toFixed(1).replace(/\.0$/, "") + "%";
  }
  function fmtUsd(a) {
    if (!Number.isFinite(a) || a === 0) return "$0.00";
    if (a < 0.0001) return "<$0.0001";
    if (a < 1) return "$" + a.toFixed(4);
    return "$" + a.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function fmtUsdPlain(a) {
    if (!Number.isFinite(a) || a === 0) return "$0.00";
    if (a < 0.01) return "$" + a.toFixed(4);
    return "$" + a.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function fmtUsdAxis(a) {
    if (a === 0) return "$0";
    if (a < 0.01) return "$" + a.toFixed(3);
    if (a < 1) return "$" + a.toFixed(2);
    return "$" + a.toFixed(a >= 10 ? 0 : 1);
  }
  function fmtClock(ts) { return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }); }
  function fmtHHMM(ts) { return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }); }
  function fmtDayKey(ts) {
    const d = new Date(ts * 1000);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }
  function fmtDateTime(ts) { const d = new Date(ts * 1000); return `${d.toLocaleDateString([], { month: "short", day: "numeric" })}, ${fmtClock(ts)} ${TZ}`; }
  function fmtRelative(ts, now) {
    const diff = Math.max(0, now - ts);
    if (diff < 5) return "just now";
    if (diff < 60) return `${Math.floor(diff)}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
    return new Date(ts * 1000).toLocaleDateString([], { month: "short", day: "numeric" });
  }
  function fmtDuration(ms) {
    const s = Math.max(0, Math.round((ms || 0) / 1000));
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m`;
    return `${Math.floor(m / 60)}h ${m % 60}m`;
  }
  function fmtReset(ts) {
    if (!ts) return "unknown";
    const d = new Date(ts * 1000), now = Date.now() / 1000;
    if (ts <= now) return `reset passed (${d.toLocaleDateString([], { month: "short", day: "numeric" })} ${fmtHHMM(ts)} ${TZ})`;
    const diff = ts - now, h = Math.floor(diff / 3600), m = Math.floor((diff % 3600) / 60);
    const rel = h >= 24 ? `${Math.floor(h / 24)}d ${h % 24}h` : `${h}h ${m}m`;
    return `resets in ${rel} (${d.toLocaleDateString([], { month: "short", day: "numeric" })} ${fmtHHMM(ts)} ${TZ})`;
  }

  let toastTimer = null;
  function showToast(msg) {
    el.toast.textContent = msg;
    el.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.toast.hidden = true; }, 2200);
  }

  function findRateEntry(provider, model) {
    const m = String(model || "").toLowerCase();
    for (const r of DEFAULT_RATES) {
      if (r.provider === provider && r.prefix !== "__unmapped__" && (m === r.prefix || m.startsWith(r.prefix))) return r;
    }
    if (provider === "antigravity") return DEFAULT_RATES.find((r) => r.key === "ag:unknown");
    if (provider === "codex") return DEFAULT_RATES.find((r) => r.key === "cx:codex-auto-review");
    return null;
  }

  function getEffectiveRate(entry) {
    if (!entry) return null;
    const ov = state.rateOverrides[entry.key];
    if (!ov) return { input: entry.input, cw_5m: entry.cw_5m, cw_1h: entry.cw_1h, cached: entry.cached, output: entry.output };
    return {
      input: ov.input === undefined ? entry.input : ov.input,
      cw_5m: ov.cw_5m === undefined ? entry.cw_5m : ov.cw_5m,
      cw_1h: ov.cw_1h === undefined ? entry.cw_1h : ov.cw_1h,
      cached: ov.cached === undefined ? entry.cached : ov.cached,
      output: ov.output === undefined ? entry.output : ov.output,
    };
  }

  function costOf(ev) {
    const entry = findRateEntry(ev.provider, ev.model);
    const r = getEffectiveRate(entry);
    if (!r || (r.input === null && r.cached === null && r.output === null)) {
      return { priced: false, longCtx: false, input: 0, cw5: 0, cw1h: 0, cwrite: 0, cached: 0, output: 0, total: 0, key: entry ? entry.key : null };
    }
    const longCtx = ev.provider === "codex" && ev.total_input > LONG_CTX_THRESHOLD;
    const inM = longCtx ? 2.0 : 1.0;
    const outM = longCtx ? 1.5 : 1.0;
    const cIn = (ev.input / 1e6) * (Number(r.input) || 0) * inM;
    const c5 = ((ev.cw_5m || 0) / 1e6) * (Number(r.cw_5m) || 0);
    const c1 = ((ev.cw_1h || 0) / 1e6) * (Number(r.cw_1h) || 0);
    const cCa = (ev.cached / 1e6) * (Number(r.cached) || 0) * inM;
    const cOut = (ev.output / 1e6) * (Number(r.output) || 0) * outM;
    return { priced: true, longCtx, input: cIn, cw5: c5, cw1h: c1, cwrite: c5 + c1, cached: cCa, output: cOut, total: cIn + c5 + c1 + cCa + cOut, key: entry.key };
  }

  function hasCustomRates() { return Object.keys(state.rateOverrides).length > 0; }
  function rangeCutoff(nowSec) {
    if (state.range === "1h") return nowSec - 3600;
    if (state.range === "24h") return nowSec - 86400;
    if (state.range === "7d") return nowSec - 7 * 86400;
    if (state.range === "30d") return nowSec - 30 * 86400;
    return 0;
  }

  function viewScopedEvents(nowSec) {
    const cut = rangeCutoff(nowSec);
    const q = state.search.trim().toLowerCase();
    return state.events.filter((ev) => {
      if (state.view !== "all" && ev.provider !== state.view) return false;
      if (cut > 0 && ev.ts < cut) return false;
      if (state.modelFilter && ev.model !== state.modelFilter) return false;
      if (q) {
        const hay = `${ev.label} ${ev.conv} ${ev.model} ${ev.provider}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function fullyFilteredEvents(nowSec) {
    const base = viewScopedEvents(nowSec);
    if (!state.convFilter) return base;
    return base.filter((ev) => `${ev.provider}:${ev.conv}` === state.convFilter);
  }

  function hasActiveFilters() {
    return state.range !== "all" || Boolean(state.search.trim()) || Boolean(state.modelFilter) || Boolean(state.convFilter);
  }

  function setView(nextView, pushUrl = true) {
    state.view = nextView;
    state.convFilter = "";
    state.modelFilter = "";
    state.showAllConvs = false;
    document.documentElement.setAttribute("data-view", nextView);
    document.querySelectorAll("[data-view-btn]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-view-btn") === nextView));
    });
    const titles = {
      all: "Token Ledger Hub",
      antigravity: "Antigravity Ledger",
      codex: "Codex Ledger",
      claude: "Claude Code Ledger",
    };
    el.brandTitle.textContent = titles[nextView];
    document.title = titles[nextView];

    // Pick a helpful chart window automatically if 60m is quiet for Codex/Claude.
    const now = Date.now() / 1000;
    const recentExists = state.events.some((e) => (nextView === "all" || e.provider === nextView) && e.ts >= now - 3600);
    if (!recentExists && (nextView === "codex" || nextView === "claude") && state.chartWin === "60m") {
      state.chartWin = "30d";
      syncWinButtons();
    } else if (recentExists && (nextView === "all" || nextView === "antigravity") && state.chartWin === "30d" && state.range === "all") {
      // Keep user choice otherwise
    }

    if (pushUrl) {
      const url = new URL(location.href);
      if (nextView === "all") url.searchParams.delete("view");
      else url.searchParams.set("view", nextView);
      history.replaceState(null, "", url);
    }
    renderAll(false);
  }

  function syncWinButtons() {
    document.querySelectorAll("[data-win]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-win") === state.chartWin));
    });
  }

  function syncRangeButtons() {
    document.querySelectorAll("[data-range]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-range") === state.range));
    });
  }

  function renderFilterDropdowns(baseEvents, allConvs) {
    const models = [...new Set(state.events.filter((e) => state.view === "all" || e.provider === state.view).map((e) => e.model))].sort();
    const mSig = `${state.modelFilter}|${models.join(",")}`;
    if (el.modelFilter.dataset.sig !== mSig) {
      el.modelFilter.innerHTML = `<option value="">All models (${models.length})</option>` + models.map((m) => `<option value="${esc(m)}"${m === state.modelFilter ? " selected" : ""}>${esc(m)}</option>`).join("");
      el.modelFilter.dataset.sig = mSig;
    }

    const cSig = `${state.convFilter}|${allConvs.map((c) => c.cid).join(",")}`;
    if (el.convFilter.dataset.sig !== cSig) {
      el.convFilter.innerHTML = `<option value="">All sessions (${allConvs.length})</option>` + allConvs.slice(0, 150).map((c) => `<option value="${esc(c.cid)}"${c.cid === state.convFilter ? " selected" : ""}>${state.view === "all" ? `[${PROV_META[c.provider].short}] ` : ""}${esc(c.label)}</option>`).join("");
      el.convFilter.dataset.sig = cSig;
    }
    el.clearFiltersBtn.hidden = !hasActiveFilters();
  }

  function aggByConv(events) {
    const map = new Map();
    for (const ev of events) {
      const cid = `${ev.provider}:${ev.conv}`;
      let c = map.get(cid);
      if (!c) {
        c = { cid, provider: ev.provider, conv: ev.conv, label: ev.label, models: [], mSet: new Set(), steps: 0, input: 0, cwrite: 0, cached: 0, output: 0, sub_out: 0, total: 0, cost: 0, unpriced: 0, lastTs: ev.ts };
        map.set(cid, c);
      }
      const ec = costOf(ev);
      c.steps += 1; c.input += ev.input; c.cwrite += (ev.cw_5m || 0) + (ev.cw_1h || 0); c.cached += ev.cached; c.output += ev.output; c.sub_out += ev.sub_out || 0; c.total += ev.total;
      if (ec.priced) c.cost += ec.total; else c.unpriced += 1;
      if (ev.ts > c.lastTs) c.lastTs = ev.ts;
      if (!c.mSet.has(ev.model)) { c.mSet.add(ev.model); c.models.push(ev.model); }
    }
    return [...map.values()].map((c) => {
      const totIn = c.input + c.cwrite + c.cached;
      c.cachePct = totIn > 0 ? (c.cached / totIn) * 100 : 0;
      const pricedCalls = Math.max(0, c.steps - c.unpriced);
      c.avgCost = pricedCalls > 0 ? c.cost / pricedCalls : 0;
      return c;
    });
  }

  function aggByModel(events) {
    const map = new Map();
    for (const ev of events) {
      const mk = `${ev.provider}:${ev.model}`;
      let m = map.get(mk);
      if (!m) {
        m = { mk, provider: ev.provider, model: ev.model, steps: 0, input: 0, cw_5m: 0, cw_1h: 0, cached: 0, output: 0, sub_out: 0, total: 0, cost: 0, unpriced: 0 };
        map.set(mk, m);
      }
      const ec = costOf(ev);
      m.steps += 1; m.input += ev.input; m.cw_5m += ev.cw_5m || 0; m.cw_1h += ev.cw_1h || 0; m.cached += ev.cached; m.output += ev.output; m.sub_out += ev.sub_out || 0; m.total += ev.total;
      if (ec.priced) m.cost += ec.total; else m.unpriced += 1;
    }
    return [...map.values()].map((m) => {
      const cwrite = m.cw_5m + m.cw_1h;
      const totIn = m.input + cwrite + m.cached;
      m.cwrite = cwrite;
      m.cachePct = totIn > 0 ? (m.cached / totIn) * 100 : 0;
      m.per1m = m.total > 0 ? (m.cost / m.total) * 1e6 : 0;
      return m;
    });
  }

  function aggByDay(events) {
    const map = new Map();
    for (const ev of events) {
      const day = fmtDayKey(ev.ts);
      let d = map.get(day);
      if (!d) { d = { day, steps: 0, input: 0, cwrite: 0, cached: 0, output: 0, total: 0, cost: 0, byProv: { antigravity: 0, codex: 0, claude: 0 } }; map.set(day, d); }
      const ec = costOf(ev);
      d.steps += 1; d.input += ev.input; d.cwrite += (ev.cw_5m || 0) + (ev.cw_1h || 0); d.cached += ev.cached; d.output += ev.output; d.total += ev.total;
      if (ec.priced) { d.cost += ec.total; d.byProv[ev.provider] += ec.total; }
      else d.byProv[ev.provider] += 0;
    }
    return [...map.values()].map((d) => {
      const dom = Object.entries(d.byProv).sort((a, b) => b[1] - a[1])[0];
      d.dominant = dom ? dom[0] : "antigravity";
      return d;
    });
  }

  function aggByProvider(events) {
    const map = {
      antigravity: { provider: "antigravity", sessions: new Set(), steps: 0, input: 0, cwrite: 0, cached: 0, output: 0, total: 0, cost: 0, unpriced: 0 },
      codex: { provider: "codex", sessions: new Set(), steps: 0, input: 0, cwrite: 0, cached: 0, output: 0, total: 0, cost: 0, unpriced: 0 },
      claude: { provider: "claude", sessions: new Set(), steps: 0, input: 0, cwrite: 0, cached: 0, output: 0, total: 0, cost: 0, unpriced: 0 },
    };
    for (const ev of events) {
      const p = map[ev.provider]; if (!p) continue;
      const ec = costOf(ev);
      p.sessions.add(ev.conv); p.steps += 1; p.input += ev.input; p.cwrite += (ev.cw_5m || 0) + (ev.cw_1h || 0); p.cached += ev.cached; p.output += ev.output; p.total += ev.total;
      if (ec.priced) p.cost += ec.total; else p.unpriced += 1;
    }
    return ["antigravity", "codex", "claude"].map((k) => {
      const p = map[k];
      const totIn = p.input + p.cwrite + p.cached;
      const priced = Math.max(0, p.steps - p.unpriced);
      return {
        provider: k, sessions: p.sessions.size, steps: p.steps, total: p.total, cost: p.cost, unpriced: p.unpriced,
        cachePct: totIn > 0 ? (p.cached / totIn) * 100 : 0,
        avgCost: priced > 0 ? p.cost / priced : 0,
        per1m: p.total > 0 ? (p.cost / p.total) * 1e6 : 0,
      };
    });
  }

  function sortList(list, sortObj) {
    const dir = sortObj.dir === "asc" ? 1 : -1;
    const k = sortObj.key;
    return [...list].sort((a, b) => {
      const va = a[k], vb = b[k];
      if (typeof va === "string" || typeof vb === "string") return String(va || "").localeCompare(String(vb || "")) * dir;
      return ((Number(va) || 0) - (Number(vb) || 0)) * dir;
    });
  }

  function renderBarcode(seed) {
    const bars = []; let x = 2; let h = 2166136261;
    for (let i = 0; i < seed.length; i++) { h ^= seed.charCodeAt(i); h = Math.imul(h, 16777619); }
    let rng = h >>> 0;
    while (x < 304) {
      rng = (Math.imul(rng, 1664525) + 1013904223) >>> 0;
      const w = (rng & 3) === 0 ? 3 : ((rng & 1) ? 2 : 1);
      const gap = ((rng >>> 4) & 3) === 0 ? 3 : 2;
      bars.push(`<rect x="${x}" y="0" width="${w}" height="18" fill="var(--ink)"/>`);
      x += w + gap;
    }
    el.receiptBarcode.innerHTML = bars.join("");
  }

  function renderLead(events, allEventsView, nowSec, flash) {
    let input = 0, cwrite = 0, cached = 0, output = 0, subOut = 0, total = 0;
    let cIn = 0, cCw = 0, cCa = 0, cOut = 0, cTot = 0, unpriced = 0, longCtx = 0;
    let last60 = 0, calls60 = 0, cost60 = 0;
    const cut60 = nowSec - 60;

    for (const ev of events) {
      const ec = costOf(ev);
      input += ev.input; cwrite += (ev.cw_5m || 0) + (ev.cw_1h || 0); cached += ev.cached; output += ev.output; subOut += ev.sub_out || 0; total += ev.total;
      if (ec.priced) { cIn += ec.input; cCw += ec.cwrite; cCa += ec.cached; cOut += ec.output; cTot += ec.total; if (ec.longCtx) longCtx += 1; }
      else unpriced += 1;
      if (ev.ts >= cut60) { last60 += ev.total; calls60 += 1; if (ec.priced) cost60 += ec.total; }
    }

    const sessionsCount = new Set(events.map((e) => `${e.provider}:${e.conv}`)).size;
    el.editionMeta.textContent = state.view === "all"
      ? `3 providers, ${fmtNum(sessionsCount)} sessions, ${fmtNum(events.length)} calls`
      : `${PROV_META[state.view].name}, ${fmtNum(sessionsCount)} sessions, ${fmtNum(events.length)} calls`;
    el.leadCostLabel.textContent = state.view === "all" ? "Combined API spend" : `${PROV_META[state.view].name} API spend`;
    el.valCost.textContent = fmtUsdPlain(cTot);

    const bits = [hasCustomRates() ? "Custom rates" : "Dec 2026 published rates"];
    if (longCtx > 0) bits.push(`${longCtx} long-ctx (272k+)`);
    if (unpriced > 0) bits.push(`${unpriced} unpriced excluded`);
    el.subCost.textContent = bits.join(", ");

    el.valTotal.textContent = fmtNum(total);
    el.subTotal.textContent = `${fmtNum(events.length)} exact call${events.length === 1 ? "" : "s"}`;

    // Optional budget progress bar (scoped to last 30 days / current filtered view)
    if (state.monthlyBudget && state.monthlyBudget > 0) {
      const pct = (cTot / state.monthlyBudget) * 100;
      el.budgetWrap.hidden = false;
      el.budgetLabel.textContent = `Budget ${fmtUsdPlain(cTot)} of ${fmtUsdPlain(state.monthlyBudget)}`;
      el.budgetPct.textContent = `${pct.toFixed(1)}%`;
      el.budgetFill.style.width = `${Math.min(100, pct)}%`;
      el.budgetFill.className = "budget-fill" + (pct >= 90 ? " is-alert" : pct >= 70 ? " is-warn" : "");
    } else {
      el.budgetWrap.hidden = true;
    }

    el.valRate.textContent = `${fmtNum(last60)} tok/min`;
    el.subRate.textContent = calls60 > 0 ? `${fmtUsdPlain(cost60 * 60)}/hr pace` : "idle";

    const totIn = input + cwrite + cached;
    el.valCacheHit.textContent = fmtPct(cached, totIn);
    el.subCacheHit.textContent = `${fmtCompact(cached)} cached`;

    const pricedCount = Math.max(0, events.length - unpriced);
    el.valAvg.textContent = pricedCount > 0 ? fmtUsd(cTot / pricedCount) : "$0.00";
    el.subAvg.textContent = events.length > 0 ? `${fmtCompact(Math.round(total / events.length))} tok` : "0 tok";

    if (state.view === "claude" && state.claudeCostMeta) {
      el.pulseExtraKey.textContent = "Thinking";
      el.valExtra.textContent = fmtCompact(subOut);
      el.subExtra.textContent = `${fmtPct(subOut, output)} of out`;
      el.pulseLinesItem.hidden = false;
      const cm = state.convFilter ? state.claudeSessionMeta.get(state.convFilter.split(":")[1]) : state.claudeCostMeta;
      el.valAdded.textContent = `+${fmtNum(cm ? cm.lines_added : 0)}`;
      el.valRemoved.textContent = `-${fmtNum(cm ? cm.lines_removed : 0)}`;
    } else if (state.view === "codex") {
      el.pulseExtraKey.textContent = "Reasoning";
      el.valExtra.textContent = fmtCompact(subOut);
      el.subExtra.textContent = `${fmtPct(subOut, output)} of out`;
      el.pulseLinesItem.hidden = true;
    } else {
      el.pulseExtraKey.textContent = "Blended";
      el.valExtra.textContent = total > 0 ? fmtUsdPlain((cTot / total) * 1e6) : "$0.00";
      el.subExtra.textContent = "per 1M tok";
      el.pulseLinesItem.hidden = true;
    }

    // Combined provider quick-jump cards
    if (state.view === "all") {
      el.providerStrip.hidden = false;
      const provs = aggByProvider(allEventsView);
      const grandCost = provs.reduce((s, p) => s + p.cost, 0);
      el.providerStrip.innerHTML = provs.map((p) => {
        const pm = PROV_META[p.provider];
        const share = grandCost > 0 ? (p.cost / grandCost) * 100 : 0;
        return `<button type="button" class="prov-card" data-jump="${p.provider}" title="Open ${pm.name} ledger">
          <div class="prov-head"><span class="prov-name"><span class="ed-dot ${pm.dot}" aria-hidden="true"></span>${pm.name}</span><span class="prov-share">${share.toFixed(1)}%</span></div>
          <div class="prov-usd">${esc(fmtUsdPlain(p.cost))}</div>
          <div class="prov-sub">${fmtCompact(p.total)} tok, ${fmtNum(p.steps)} calls</div>
          <div class="prov-bar"><div class="prov-bar-fill" style="width:${share.toFixed(1)}%;background:var(${pm.colorVar})"></div></div>
        </button>`;
      }).join("");
    } else {
      el.providerStrip.hidden = true;
    }

    // Codex quota strip (Codex view only, clean & contextual)
    if (state.view === "codex" && state.codexRateLimits && (state.codexRateLimits.primary || state.codexRateLimits.secondary)) {
      el.quotaStrip.hidden = false;
      const rl = state.codexRateLimits, plan = rl.plan_type ? ` (${rl.plan_type})` : "";
      const stamp = rl.recorded_at ? `logged ${new Date(rl.recorded_at * 1000).toLocaleDateString([], { month: "short", day: "numeric" })} ${fmtHHMM(rl.recorded_at)} ${TZ}` : "";
      const setQ = (o, lbl, pctEl, fill, meta) => {
        if (!o) { lbl.textContent = "Quota"; pctEl.textContent = "n/a"; fill.style.width = "0%"; meta.textContent = "Unavailable"; return; }
        const pct = Math.max(0, Math.min(100, Number(o.used_percent || 0)));
        lbl.textContent = (o.window_minutes === 300 ? "5-hour quota" : o.window_minutes === 10080 ? "Weekly quota" : `${o.window_minutes}m quota`) + plan;
        pctEl.textContent = `${pct.toFixed(pct % 1 === 0 ? 0 : 1)}% used`;
        pctEl.className = "quota-pct" + (pct >= 90 ? " is-alert" : pct >= 70 ? " is-warn" : "");
        fill.style.width = `${pct}%`;
        fill.className = "quota-fill" + (pct >= 90 ? " is-alert" : pct >= 70 ? " is-warn" : "");
        meta.textContent = `${fmtReset(o.resets_at)}, ${stamp}`;
      };
      setQ(rl.primary, el.q1Label, el.q1Pct, el.q1Fill, el.q1Meta);
      setQ(rl.secondary, el.q2Label, el.q2Pct, el.q2Fill, el.q2Meta);
    } else {
      el.quotaStrip.hidden = true;
    }

    // Alluvial flow (4-band when cache writes exist, 3-band otherwise)
    const showCw = cwrite > 0 || state.view === "claude" || state.view === "all";
    const seriesData = [
      { key: "input", label: "Input", t: input, u: cIn, sw: "swatch--input", col: "--series-input", soft: "--series-input-soft" },
      ...(showCw ? [{ key: "cwrite", label: "Cache write", t: cwrite, u: cCw, sw: "swatch--cwrite", col: "--series-cwrite", soft: "--series-cwrite-soft" }] : []),
      { key: "cached", label: "Cache read", t: cached, u: cCa, sw: "swatch--cached", col: "--series-cached", soft: "--series-cached-soft" },
      { key: "output", label: "Output", t: output, u: cOut, sw: "swatch--output", col: "--series-output", soft: "--series-output-soft" },
    ];
    el.flowLegend.style.gridTemplateColumns = "";
    el.flowLegend.innerHTML = seriesData.map((s) => {
      const tShare = total > 0 ? s.t / total : 0;
      const uShare = cTot > 0 ? s.u / cTot : 0;
      const mult = (tShare > 0 && uShare > 0) ? (uShare / tShare >= 1 ? `${(uShare / tShare).toFixed(1)}x share` : `${(tShare / uShare).toFixed(1)}x off`) : "n/a";
      return `<button type="button" class="flow-leg-item${state.hoverSeries === s.key ? " is-active" : ""}" data-series="${s.key}">
        <div class="flow-leg-head"><span class="flow-leg-name"><span class="swatch ${s.sw}" aria-hidden="true"></span>${s.label}</span><span class="flow-mult">${mult}</span></div>
        <div class="flow-leg-metrics"><span>${fmtCompact(s.t)} (${fmtPct(s.t, total)})</span><span class="sub-usd">${esc(fmtUsdPlain(s.u))} (${fmtPct(s.u, cTot)})</span></div>
      </button>`;
    }).join("");
    if (seriesData.length === 3 && window.innerWidth > 780) el.flowLegend.style.gridTemplateColumns = "repeat(3, minmax(0, 1fr))";

    if (total > 0 && cTot > 0) {
      el.flowInsight.innerHTML = showCw && cwrite > 0
        ? `<strong>Cache read</strong> carries <strong>${esc(fmtPct(cached, total))}</strong> of tokens for <strong>${esc(fmtPct(cCa, cTot))}</strong> of spend, while <strong>cache writes</strong> are just <strong>${esc(fmtPct(cwrite, total))}</strong> of tokens yet <strong>${esc(fmtPct(cCw, cTot))}</strong> of the bill and <strong>output</strong> expands from <strong>${esc(fmtPct(output, total))}</strong> to <strong>${esc(fmtPct(cOut, cTot))}</strong>.`
        : `<strong>Cache read</strong> holds <strong>${esc(fmtPct(cached, total))}</strong> of token volume yet <strong>${esc(fmtPct(cCa, cTot))}</strong> of spend, while <strong>output</strong> expands from <strong>${esc(fmtPct(output, total))}</strong> of tokens to <strong>${esc(fmtPct(cOut, cTot))}</strong> of the bill.`;
    } else {
      el.flowInsight.textContent = "No priced calls match the active filters.";
    }
    drawAlluvial(seriesData, total, cTot);

    // Receipt footer
    el.receiptTotal.textContent = fmtUsdPlain(cTot);
    el.receiptSteps.textContent = `${fmtNum(events.length)} call${events.length === 1 ? "" : "s"}`;
    el.receiptTokens.textContent = `${fmtCompact(total)} tok`;
    renderBarcode(`${state.view}:${events.length}:${total}:${Math.round(cTot * 100)}`);

    if (flash) el.cardCost.classList.remove("flash"), void el.cardCost.offsetWidth, el.cardCost.classList.add("flash");
  }

  function drawAlluvial(series, tokTotal, usdTotal) {
    const p = getPalette();
    const W = 820, topY = 30, botY = 224, gap = 7, n = series.length;
    const usableH = botY - topY - gap * (n - 1);
    const leftX = 160, rightX = 660, barW = 24;

    const stack = (vals, sum) => {
      if (sum <= 0) { const h = usableH / n; return series.map((_, i) => ({ y0: topY + i * (h + gap), y1: topY + i * (h + gap) + h })); }
      const raw = vals.map((v) => (v > 0 ? Math.max(7, (v / sum) * usableH) : 0));
      const scale = usableH / raw.reduce((a, b) => a + b, 0);
      const hs = raw.map((h) => h * scale);
      const out = []; let y = topY;
      for (let i = 0; i < n; i++) { out.push({ y0: y, y1: y + hs[i] }); y += hs[i] + gap; }
      return out;
    };
    const spread = (cs, mg = 15) => { const ys = [...cs]; for (let i = 1; i < ys.length; i++) if (ys[i] - ys[i - 1] < mg) ys[i] = ys[i - 1] + mg; return ys; };

    const lS = stack(series.map((s) => s.t), tokTotal);
    const rS = stack(series.map((s) => s.u), usdTotal);
    const lY = spread(lS.map((b) => (b.y0 + b.y1) / 2));
    const rY = spread(rS.map((b) => (b.y0 + b.y1) / 2));

    const parts = [
      `<text x="${leftX + barW}" y="16" text-anchor="end" fill="${p.muted}" font-family="${p.mono}" font-size="11.5">TOKENS (${esc(fmtCompact(tokTotal))})</text>`,
      `<text x="${rightX - barW}" y="16" text-anchor="start" fill="${p.muted}" font-family="${p.mono}" font-size="11.5">API SPEND (${esc(fmtUsdPlain(usdTotal))})</text>`,
      `<line x1="${W / 2}" y1="${topY}" x2="${W / 2}" y2="${botY}" stroke="${p.ruleSoft}" stroke-width="1" stroke-dasharray="3 4"/>`,
    ];

    const cx1 = leftX + barW + 165, cx2 = rightX - barW - 165;
    series.forEach((s, i) => {
      const col = readToken(s.col, p.ink), soft = readToken(s.soft, p.cachedSoft);
      const l = lS[i], r = rS[i], lh = l.y1 - l.y0, rh = r.y1 - r.y0;
      if (lh <= 0.1 && rh <= 0.1) return;
      const d = `M ${leftX + barW} ${l.y0.toFixed(1)} C ${cx1} ${l.y0.toFixed(1)}, ${cx2} ${r.y0.toFixed(1)}, ${rightX - barW} ${r.y0.toFixed(1)} L ${rightX - barW} ${r.y1.toFixed(1)} C ${cx2} ${r.y1.toFixed(1)}, ${cx1} ${l.y1.toFixed(1)}, ${leftX + barW} ${l.y1.toFixed(1)} Z`;
      parts.push(`<path class="flow-ribbon${state.hoverSeries === s.key ? " is-active" : ""}" data-series="${s.key}" d="${d}" fill="${soft}" stroke="${col}" stroke-opacity="0.48" stroke-width="1"/>`);
    });
    series.forEach((s, i) => {
      const col = readToken(s.col, p.ink), l = lS[i], r = rS[i], lh = Math.max(0, l.y1 - l.y0), rh = Math.max(0, r.y1 - r.y0);
      const cls = `flow-bar${state.hoverSeries === s.key ? " is-active" : ""}`;
      parts.push(`<rect class="${cls}" data-series="${s.key}" x="${leftX}" y="${l.y0.toFixed(1)}" width="${barW}" height="${lh.toFixed(1)}" fill="${col}"/>`);
      parts.push(`<rect class="${cls}" data-series="${s.key}" x="${rightX - barW}" y="${r.y0.toFixed(1)}" width="${barW}" height="${rh.toFixed(1)}" fill="${col}"/>`);
      if (lh > 0.1) {
        parts.push(`<text x="${leftX - 10}" y="${lY[i].toFixed(1)}" dominant-baseline="middle" text-anchor="end" fill="${p.ink}" font-family="${p.mono}" font-size="11.5" font-weight="500">${esc(fmtPct(s.t, tokTotal))}</text>`);
        parts.push(`<text x="${leftX - 58}" y="${lY[i].toFixed(1)}" dominant-baseline="middle" text-anchor="end" fill="${p.muted}" font-family="${p.display}" font-size="13">${esc(s.label)}</text>`);
      }
      if (rh > 0.1) {
        parts.push(`<text x="${rightX + 10}" y="${rY[i].toFixed(1)}" dominant-baseline="middle" text-anchor="start" fill="${p.ink}" font-family="${p.mono}" font-size="11.5" font-weight="500">${esc(fmtPct(s.u, usdTotal))}</text>`);
        parts.push(`<text x="${rightX + 62}" y="${rY[i].toFixed(1)}" dominant-baseline="middle" text-anchor="start" fill="${p.muted}" font-family="${p.mono}" font-size="11.5">${esc(fmtUsdPlain(s.u))}</text>`);
      }
    });
    el.flowSvg.innerHTML = parts.join("");
  }

  function setHoverSeries(key) {
    state.hoverSeries = key;
    el.flowStage.classList.toggle("has-hover", Boolean(key));
    el.flowSvg.querySelectorAll("[data-series]").forEach((n) => n.classList.toggle("is-active", n.getAttribute("data-series") === key));
    el.flowLegend.querySelectorAll("[data-series]").forEach((b) => b.classList.toggle("is-active", b.getAttribute("data-series") === key));
  }

  function drawSeismograph(events, nowSec) {
    const canvas = el.usageChart, rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const p = getPalette(), dpr = window.devicePixelRatio || 1;
    const w = Math.round(rect.width), h = Math.round(rect.height);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const win = state.chartWin;
    const bucketCount = win === "60m" ? 60 : win === "24h" ? 24 : 30;
    const stepSec = win === "60m" ? 60 : win === "24h" ? 3600 : 86400;
    let startTs;
    if (win === "30d") {
      const d = new Date(nowSec * 1000); d.setHours(0, 0, 0, 0);
      startTs = d.getTime() / 1000 - (bucketCount - 1) * 86400;
    } else {
      startTs = Math.floor(nowSec / stepSec) * stepSec - (bucketCount - 1) * stepSec;
    }

    const bins = Array.from({ length: bucketCount }, (_, i) => ({
      ts: startTs + i * stepSec, total: 0, cost: 0, steps: 0,
      byProv: { antigravity: 0, codex: 0, claude: 0 },
      byProvCost: { antigravity: 0, codex: 0, claude: 0 },
      input: 0, cwrite: 0, cached: 0, output: 0,
    }));

    const isCost = state.chartMode === "cost";
    let winTok = 0, winCost = 0, maxVal = 0;
    for (const ev of events) {
      let idx;
      if (win === "30d") {
        const d = new Date(ev.ts * 1000); d.setHours(0, 0, 0, 0);
        idx = Math.round((d.getTime() / 1000 - startTs) / 86400);
      } else {
        idx = Math.floor((ev.ts - startTs) / stepSec);
      }
      if (idx < 0 || idx >= bucketCount) continue;
      const b = bins[idx], ec = costOf(ev);
      b.total += ev.total; b.steps += 1; b.input += ev.input; b.cwrite += (ev.cw_5m || 0) + (ev.cw_1h || 0); b.cached += ev.cached; b.output += ev.output;
      b.byProv[ev.provider] += ev.total;
      if (ec.priced) { b.cost += ec.total; b.byProvCost[ev.provider] += ec.total; winCost += ec.total; }
      winTok += ev.total;
      const v = isCost ? b.cost : b.total;
      if (v > maxVal) maxVal = v;
    }

    state.lastBins = bins;
    const winLabel = win === "60m" ? "Last 60 min" : win === "24h" ? "Last 24 hours" : "Last 30 days";
    const unit = win === "60m" ? "/min" : win === "24h" ? "/hr" : "/day";
    el.chartTitle.textContent = `Burn seismograph (${win})`;
    el.chartMeta.textContent = winTok > 0
      ? (isCost ? `${winLabel} (${TZ}): ${fmtUsdPlain(winCost)}, peak ${fmtUsdPlain(maxVal)}${unit}` : `${winLabel} (${TZ}): ${fmtCompact(winTok)} tok, peak ${fmtCompact(maxVal)}${unit}`)
      : `${winLabel} (${TZ}): idle`;

    const pad = { top: 14, right: 10, bottom: 26, left: 54 };
    const plotW = Math.max(10, w - pad.left - pad.right), plotH = Math.max(10, h - pad.top - pad.bottom);
    const raw = maxVal > 0 ? maxVal * 1.15 : (isCost ? 1 : 1000);
    const mag = Math.pow(10, Math.floor(Math.log10(raw))), nr = raw / mag;
    const yMax = (nr <= 1 ? 1 : nr <= 2 ? 2 : nr <= 5 ? 5 : 10) * mag;
    const slotW = plotW / bucketCount, baseY = pad.top + plotH;
    state.chartGeom = { pad, plotW, plotH, slotW, w, h, bucketCount, win };

    ctx.font = `11px ${p.mono}`; ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (let i = 0; i <= 4; i++) {
      const f = i / 4, y = pad.top + plotH - f * plotH;
      ctx.strokeStyle = i === 0 ? p.ink : p.ruleSoft; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pad.left, Math.round(y) + 0.5); ctx.lineTo(w - pad.right, Math.round(y) + 0.5); ctx.stroke();
      ctx.fillStyle = p.muted; ctx.fillText(isCost ? fmtUsdAxis(yMax * f) : fmtCompact(yMax * f), pad.left - 8, y);
    }

    if (state.hoverBin >= 0 && state.hoverBin < bucketCount) {
      const hx = pad.left + state.hoverBin * slotW + slotW * 0.5;
      ctx.strokeStyle = p.input; ctx.lineWidth = 1; ctx.globalAlpha = 0.35;
      ctx.beginPath(); ctx.moveTo(Math.round(hx) + 0.5, pad.top); ctx.lineTo(Math.round(hx) + 0.5, baseY); ctx.stroke();
      ctx.globalAlpha = 1;
    }

    // Envelope wash for crisp trend reading
    ctx.beginPath();
    bins.forEach((b, i) => {
      const cx = pad.left + i * slotW + slotW * 0.5;
      const cy = baseY - ((isCost ? b.cost : b.total) / yMax) * plotH;
      if (i === 0) ctx.moveTo(cx, baseY);
      ctx.lineTo(cx, cy);
    });
    ctx.lineTo(pad.left + (bucketCount - 1) * slotW + slotW * 0.5, baseY);
    ctx.closePath();
    ctx.fillStyle = p.cachedSoft; ctx.globalAlpha = 0.5; ctx.fill(); ctx.globalAlpha = 1;

    bins.forEach((b, i) => {
      const v = isCost ? b.cost : b.total, cx = pad.left + i * slotW + slotW * 0.5;
      if (v <= 0) { ctx.fillStyle = p.rule; ctx.fillRect(cx - 0.5, baseY - 2, 1, 2); return; }
      const cy = baseY - Math.max(2, (v / yMax) * plotH), isH = state.hoverBin === i;
      let dot = p.ink;
      if (state.view === "all") {
        const src = isCost ? b.byProvCost : b.byProv;
        const top = Object.entries(src).sort((a, b2) => b2[1] - a[1])[0][0];
        dot = top === "antigravity" ? p.ag : top === "codex" ? p.cx : p.cl;
      } else {
        if (b.cwrite > b.total * 0.08) dot = p.cwrite;
        else if (b.input > b.total * 0.14) dot = p.input;
        else dot = p.output;
      }
      ctx.strokeStyle = isH ? p.ink : p.muted; ctx.lineWidth = isH ? 2 : 1.5;
      ctx.beginPath(); ctx.moveTo(cx, baseY); ctx.lineTo(cx, cy); ctx.stroke();
      ctx.fillStyle = dot; ctx.beginPath(); ctx.arc(cx, cy, isH ? 5 : 3.2, 0, Math.PI * 2); ctx.fill();
    });

    const stride = win === "60m" ? 10 : win === "24h" ? 4 : 5;
    ctx.textBaseline = "top"; ctx.fillStyle = p.muted;
    bins.forEach((b, i) => {
      if (i % stride === 0 || i === bucketCount - 1) {
        const cx = pad.left + i * slotW + slotW * 0.5;
        ctx.textAlign = i === bucketCount - 1 ? "right" : i === 0 ? "left" : "center";
        const lbl = win === "30d"
          ? new Date(b.ts * 1000).toLocaleDateString([], { month: "short", day: "numeric" })
          : (i === bucketCount - 1 ? `${fmtHHMM(b.ts)} ${TZ}` : fmtHHMM(b.ts));
        ctx.fillText(lbl, i === bucketCount - 1 ? w - pad.right : i === 0 ? pad.left : cx, baseY + 8);
      }
    });

    if (winTok === 0) {
      ctx.font = `14px ${p.display}`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillStyle = p.muted;
      ctx.fillText(`Quiet ${win}. Switch to 30d above to see full history.`, pad.left + plotW / 2, pad.top + plotH / 2 - 8);
    }
  }

  function makeSortableHeader(cols, sortObj, target) {
    return `<tr>${cols.map((c) => {
      if (!c.key) return `<th${c.num ? ' class="num"' : ""}>${esc(c.label)}</th>`;
      const isSorted = sortObj.key === c.key;
      const ind = isSorted ? `<span class="sort-ind">${sortObj.dir === "asc" ? "↑" : "↓"}</span>` : "";
      return `<th class="sortable${c.num ? " num" : ""}${isSorted ? " is-sorted" : ""}" data-sort-target="${target}" data-sort-key="${c.key}" tabindex="0">${esc(c.label)}${ind}</th>`;
    }).join("")}</tr>`;
  }

  function renderSessionsTable(convs, nowSec) {
    el.countConvs.textContent = String(convs.length);
    const cols = [
      { key: "label", label: "Session" },
      ...(state.view === "all" ? [{ key: "provider", label: "Provider" }] : []),
      { key: null, label: "Models" },
      { key: "steps", label: "Calls", num: true },
      { key: "total", label: "Tokens", num: true },
      { key: "cachePct", label: "Cache %", num: true },
      { key: "avgCost", label: "$/call", num: true },
      { key: "cost", label: "Cost", num: true },
      { key: "lastTs", label: "Last", num: true },
    ];
    el.convHead.innerHTML = makeSortableHeader(cols, state.convSort, "conv");

    const sorted = sortList(convs, state.convSort);
    const shown = state.showAllConvs ? sorted : sorted.slice(0, DEFAULT_SESSION_LIMIT);
    el.convFootInfo.textContent = `Showing ${shown.length} of ${sorted.length} session${sorted.length === 1 ? "" : "s"}`;
    el.toggleAllConvsBtn.hidden = sorted.length <= DEFAULT_SESSION_LIMIT;
    el.toggleAllConvsBtn.textContent = state.showAllConvs ? "Show top 50" : `Show all (${sorted.length})`;

    if (shown.length === 0) {
      el.convBody.innerHTML = `<tr><td colspan="${cols.length}" class="empty">No sessions match your active filters.</td></tr>`;
      return;
    }

    el.convBody.innerHTML = shown.map((c) => {
      const sel = state.convFilter === c.cid;
      const pm = PROV_META[c.provider];
      const costText = c.unpriced === c.steps ? "Unpriced" : fmtUsdPlain(c.cost);
      return `<tr class="clickable${sel ? " selected" : ""}" data-cid="${esc(c.cid)}" tabindex="0">
        <td class="conv-cell"><div class="conv-title-line"><span class="active-sq" aria-hidden="true"></span><span class="conv-label" title="${esc(c.label)}">${esc(c.label)}</span></div><span class="conv-id">${esc(c.conv.slice(0, 8))}</span></td>
        ${state.view === "all" ? `<td><span class="prov-badge"><span class="ed-dot ${pm.dot}" aria-hidden="true"></span>${pm.short}</span></td>` : ""}
        <td><div class="model-tags">${c.models.slice(0, 3).map((m) => `<span class="tag">${esc(m)}</span>`).join("")}</div></td>
        <td class="num">${fmtNum(c.steps)}</td>
        <td class="num num-strong">${fmtCompact(c.total)}</td>
        <td class="num">${c.cachePct.toFixed(1)}%</td>
        <td class="num">${esc(c.unpriced === c.steps ? "n/a" : fmtUsd(c.avgCost))}</td>
        <td class="num num-strong">${esc(costText)}</td>
        <td class="num" title="${esc(fmtDateTime(c.lastTs))}">${esc(fmtRelative(c.lastTs, nowSec))}</td>
      </tr>`;
    }).join("");
  }

  function renderModelsTable(events) {
    const list = sortList(aggByModel(events), state.modelSort);
    el.countModels.textContent = String(list.length);
    const cols = [
      { key: "model", label: "Model" },
      ...(state.view === "all" ? [{ key: "provider", label: "Provider" }] : []),
      { key: "steps", label: "Calls", num: true },
      { key: "total", label: "Tokens", num: true },
      { key: "cachePct", label: "Cache %", num: true },
      { key: "per1m", label: "$/1M", num: true },
      { key: "cost", label: "Cost", num: true },
    ];
    el.modelHead.innerHTML = makeSortableHeader(cols, state.modelSort, "model");
    if (list.length === 0) { el.modelBody.innerHTML = `<tr><td colspan="${cols.length}" class="empty">No models in selection.</td></tr>`; return; }
    el.modelBody.innerHTML = list.map((m) => {
      const pm = PROV_META[m.provider];
      const iP = m.total ? (m.input / m.total) * 100 : 0;
      const wP = m.total ? (m.cwrite / m.total) * 100 : 0;
      const cP = m.total ? (m.cached / m.total) * 100 : 0;
      const oP = m.total ? (m.output / m.total) * 100 : 0;
      return `<tr class="clickable" data-model-pick="${esc(m.model)}" title="Filter to ${esc(m.model)}">
        <td><span class="tag">${esc(m.model)}</span><div class="share-bar"><div class="seg-i" style="width:${iP.toFixed(1)}%"></div><div class="seg-w" style="width:${wP.toFixed(1)}%"></div><div class="seg-c" style="width:${cP.toFixed(1)}%"></div><div class="seg-o" style="width:${oP.toFixed(1)}%"></div></div></td>
        ${state.view === "all" ? `<td><span class="prov-badge"><span class="ed-dot ${pm.dot}" aria-hidden="true"></span>${pm.short}</span></td>` : ""}
        <td class="num">${fmtNum(m.steps)}</td>
        <td class="num">${fmtCompact(m.total)}</td>
        <td class="num">${m.cachePct.toFixed(1)}%</td>
        <td class="num">${esc(m.unpriced === m.steps ? "n/a" : fmtUsdPlain(m.per1m))}</td>
        <td class="num num-strong">${esc(m.unpriced === m.steps ? "Unpriced" : fmtUsdPlain(m.cost))}</td>
      </tr>`;
    }).join("");
  }

  function renderDailyTable(events) {
    const days = sortList(aggByDay(events), state.dailySort);
    el.countDaily.textContent = String(days.length);
    const maxCost = Math.max(0.01, ...days.map((d) => d.cost));
    const cols = [
      { key: "day", label: "Date" },
      { key: null, label: "Relative" },
      { key: "dominant", label: "Top source" },
      { key: "steps", label: "Calls", num: true },
      { key: "total", label: "Tokens", num: true },
      { key: "cost", label: "Cost", num: true },
    ];
    el.dailyHead.innerHTML = makeSortableHeader(cols, state.dailySort, "daily");
    if (days.length === 0) { el.dailyBody.innerHTML = `<tr><td colspan="6" class="empty">No daily history in selection.</td></tr>`; return; }
    el.dailyBody.innerHTML = days.map((d) => {
      const pm = PROV_META[d.dominant], w = Math.max(2, (d.cost / maxCost) * 100);
      return `<tr>
        <td class="num" style="text-align:left">${esc(d.day)}</td>
        <td><div class="day-bar-wrap"><div class="day-bar-fill" style="width:${w.toFixed(1)}%;background:var(${pm.colorVar})"></div></div></td>
        <td><span class="prov-badge"><span class="ed-dot ${pm.dot}" aria-hidden="true"></span>${pm.name}</span></td>
        <td class="num">${fmtNum(d.steps)}</td>
        <td class="num">${fmtCompact(d.total)}</td>
        <td class="num num-strong">${esc(fmtUsdPlain(d.cost))}</td>
      </tr>`;
    }).join("");
  }

  function renderStatsTab(events) {
    let priciestEv = null, priciestCost = -1, largestEv = null;
    for (const ev of events) {
      const ec = costOf(ev);
      if (ec.priced && ec.total > priciestCost) { priciestCost = ec.total; priciestEv = ev; }
      if (!largestEv || ev.total > largestEv.total) largestEv = ev;
    }
    const convs = aggByConv(events);
    const topConv = [...convs].sort((a, b) => b.cost - a.cost)[0];
    el.recordsGrid.innerHTML = `
      <div class="record-box"><div class="record-k">Priciest single call</div><div class="record-v">${priciestEv ? esc(fmtUsd(priciestCost)) : "$0.00"}</div><div class="record-sub">${priciestEv ? esc(`${priciestEv.model} · ${priciestEv.label}`) : "None"}</div></div>
      <div class="record-box"><div class="record-k">Largest single call</div><div class="record-v">${largestEv ? esc(fmtCompact(largestEv.total) + " tok") : "0 tok"}</div><div class="record-sub">${largestEv ? esc(`${largestEv.model} · ${largestEv.label}`) : "None"}</div></div>
      <div class="record-box"><div class="record-k">Most expensive session</div><div class="record-v">${topConv ? esc(fmtUsdPlain(topConv.cost)) : "$0.00"}</div><div class="record-sub">${topConv ? esc(topConv.label) : "None"}</div></div>`;

    const provs = aggByProvider(state.events.filter((e) => rangeCutoff(Date.now() / 1000) === 0 || e.ts >= rangeCutoff(Date.now() / 1000)));
    el.providerTableBody.innerHTML = provs.map((p) => {
      const pm = PROV_META[p.provider];
      return `<tr class="clickable" data-jump="${p.provider}">
        <td><span class="prov-badge"><span class="ed-dot ${pm.dot}" aria-hidden="true"></span>${pm.name}</span></td>
        <td class="num">${fmtNum(p.sessions)}</td>
        <td class="num">${fmtNum(p.steps)}</td>
        <td class="num">${fmtCompact(p.total)}</td>
        <td class="num">${p.cachePct.toFixed(1)}%</td>
        <td class="num">${esc(fmtUsd(p.avgCost))}</td>
        <td class="num">${esc(fmtUsdPlain(p.per1m))}</td>
        <td class="num num-strong">${esc(fmtUsdPlain(p.cost))}</td>
      </tr>`;
    }).join("");
  }

  function renderRatesTab(events) {
    const relevant = DEFAULT_RATES.filter((r) => state.view === "all" || r.provider === state.view);
    el.countRates.textContent = String(relevant.length);
    const sums = new Map(DEFAULT_RATES.map((r) => [r.key, { steps: 0, cost: 0 }]));
    for (const ev of events) {
      const ec = costOf(ev);
      if (ec.key && sums.has(ec.key)) { const s = sums.get(ec.key); s.steps += 1; s.cost += ec.total; }
    }
    el.ratesStatus.textContent = hasCustomRates() ? "Custom overrides saved" : "Standard defaults";
    el.resetRatesBtn.disabled = !hasCustomRates();
    if (document.activeElement !== el.budgetInput) {
      el.budgetInput.value = state.monthlyBudget === null ? "" : String(state.monthlyBudget);
    }

    const active = document.activeElement;
    if (active && el.ratesBody.contains(active) && active.tagName === "INPUT") {
      relevant.forEach((f) => {
        const cell = el.ratesBody.querySelector(`[data-rcost="${f.key}"]`);
        if (!cell) return;
        const r = getEffectiveRate(f), unp = r.input === null && r.cached === null && r.output === null;
        cell.textContent = unp ? "Excluded" : fmtUsdPlain(sums.get(f.key).cost);
        cell.className = unp ? "num num-unpriced" : "num num-strong";
      });
      return;
    }

    el.ratesBody.innerHTML = relevant.map((f) => {
      const pm = PROV_META[f.provider], r = getEffectiveRate(f), s = sums.get(f.key);
      const unp = r.input === null && r.cached === null && r.output === null;
      const inp = (field, disabled) => disabled
        ? `<span class="rate-pattern">n/a</span>`
        : `<input class="rate-input" type="number" min="0" step="0.001" placeholder="none" aria-label="${esc(f.label)} ${field} rate" data-rkey="${esc(f.key)}" data-rfield="${field}" value="${r[field] === null ? "" : esc(r[field])}">`;
      return `<tr>
        <td><span class="rate-family"><span class="ed-dot ${pm.dot}" style="display:inline-block;margin-right:6px" aria-hidden="true"></span>${esc(f.label)}</span><span class="rate-pattern">${fmtNum(s.steps)} call${s.steps === 1 ? "" : "s"}</span></td>
        <td class="num">${inp("input", false)}</td>
        <td class="num">${inp("cw_5m", !f.hasCw)}</td>
        <td class="num">${inp("cw_1h", !f.hasCw)}</td>
        <td class="num">${inp("cached", false)}</td>
        <td class="num">${inp("output", false)}</td>
        <td class="${unp ? "num num-unpriced" : "num num-strong"}" data-rcost="${esc(f.key)}">${unp ? "Excluded" : esc(fmtUsdPlain(s.cost))}</td>
      </tr>`;
    }).join("");
  }

  function renderReceipt(events) {
    const scopeText = state.convFilter
      ? (events[0] ? events[0].label : "Filtered session")
      : (state.view === "all" ? "All providers" : PROV_META[state.view].name);
    el.receiptScope.textContent = scopeText + (state.range !== "all" ? ` (${state.range})` : "");

    let pool = events.map((ev) => ({ ev, ec: costOf(ev) }));
    if (state.receiptSort === "cost") pool.sort((a, b) => (b.ec.priced ? b.ec.total : -1) - (a.ec.priced ? a.ec.total : -1));
    else if (state.receiptSort === "tokens") pool.sort((a, b) => b.ev.total - a.ev.total);
    else pool.sort((a, b) => b.ev.ts - a.ev.ts);

    const top = pool.slice(0, 40);
    el.receiptCount.textContent = `${state.receiptSort === "recent" ? "Latest" : "Top"} ${top.length} call${top.length === 1 ? "" : "s"}`;
    if (top.length === 0) { el.feedBody.innerHTML = `<div class="empty">No calls match your active filters.</div>`; return; }

    el.feedBody.innerHTML = top.map(({ ev, ec }) => {
      const pm = PROV_META[ev.provider];
      const cwTot = (ev.cw_5m || 0) + (ev.cw_1h || 0);
      const cwLine = cwTot > 0 ? `<div class="slip-line"><span>cw</span><span class="tok">${fmtNum(cwTot)}</span><span class="usd">${esc(ec.priced ? fmtUsd(ec.cwrite) : "unpr.")}</span></div>` : "";
      const subLine = ev.sub_out > 0 ? `<div class="slip-line slip-line--sub"><span>${esc(ev.sub_out_kind)}</span><span class="tok">${fmtNum(ev.sub_out)}</span><span class="usd">in out</span></div>` : "";
      const cliff = ec.longCtx ? `<span class="cliff-tag">272k+</span>` : "";
      return `<button type="button" class="slip${state.freshUids.has(ev.uid) ? " is-new" : ""}" data-cid="${esc(ev.provider + ":" + ev.conv)}" title="Isolate ${esc(ev.label)}">
        <div class="slip-head"><span class="slip-head-left"><span class="ed-dot ${pm.dot}" aria-hidden="true"></span>#${ev.step}${cliff}</span><span class="slip-time">${esc(fmtClock(ev.ts))}</span></div>
        <div class="slip-conv">${esc(ev.label)}</div>
        <div class="slip-model">${esc(ev.model)}</div>
        <div class="slip-line"><span>in</span><span class="tok">${fmtNum(ev.input)}</span><span class="usd">${esc(ec.priced ? fmtUsd(ec.input) : "unpr.")}</span></div>
        ${cwLine}
        <div class="slip-line"><span>cache</span><span class="tok">${fmtNum(ev.cached)}</span><span class="usd">${esc(ec.priced ? fmtUsd(ec.cached) : "unpr.")}</span></div>
        <div class="slip-line"><span>out</span><span class="tok">${fmtNum(ev.output)}</span><span class="usd">${esc(ec.priced ? fmtUsd(ec.output) : "unpr.")}</span></div>
        ${subLine}
        <div class="slip-total"><span>${fmtNum(ev.total)} tok</span><span>${esc(ec.priced ? fmtUsd(ec.total) : "Unpriced")}</span></div>
      </button>`;
    }).join("");

    if (state.freshUids.size > 0) {
      const clear = [...state.freshUids];
      setTimeout(() => clear.forEach((u) => state.freshUids.delete(u)), 1400);
    }
  }

  function renderFooter(nowSec) {
    const parts = Object.entries(state.sources).map(([k, s]) => `${PROV_META[k].short} ${s.exists ? s.calls : "off"}`);
    el.sourcesSummary.textContent = parts.length ? `Sources: ${parts.join(", ")}` : "Sources loading";
    el.lastSync.textContent = `Synced ${fmtClock(nowSec)} ${TZ}`;
  }

  function renderAll(flash = false) {
    const nowSec = Date.now() / 1000;
    const base = viewScopedEvents(nowSec);
    const allConvs = aggByConv(base);
    renderFilterDropdowns(base, allConvs);
    const evs = fullyFilteredEvents(nowSec);

    renderLead(evs, base, nowSec, flash);
    drawSeismograph(evs, nowSec);
    renderReceipt(evs);
    renderSessionsTable(allConvs, nowSec);
    renderModelsTable(evs);
    renderDailyTable(evs);
    renderStatsTab(evs);
    renderRatesTab(evs);
    renderFooter(nowSec);
  }

  function switchTab(key) {
    state.activeTab = key;
    const tabs = ["convs", "models", "daily", "stats", "rates"];
    tabs.forEach((k) => {
      const btn = document.querySelector(`[data-tab="${k}"]`);
      const panel = document.getElementById("panel" + k[0].toUpperCase() + k.slice(1));
      const act = k === key;
      btn.setAttribute("aria-selected", String(act));
      btn.tabIndex = act ? 0 : -1;
      panel.hidden = !act;
    });
    el.sortSelect.hidden = key !== "convs";
  }

  function mergeEvent(ev) {
    if (!ev || !ev.uid) return false;
    const prev = state.byUid.get(ev.uid);
    if (!prev) {
      state.byUid.set(ev.uid, ev);
      state.events.push(ev);
      const len = state.events.length;
      if (len >= 2 && state.events[len - 2].ts > ev.ts) {
        state.events.sort((a, b) => a.ts - b.ts || a.provider.localeCompare(b.provider) || a.step - b.step);
      }
      return true;
    }
    if (ev.output > prev.output || ev.total > prev.total) { Object.assign(prev, ev); return true; }
    return false;
  }

  async function fetchSnapshot() {
    const res = await fetch("/api/snapshot", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.sources = data.sources || state.sources;
    state.codexRateLimits = data.codex_rate_limits || state.codexRateLimits;
    state.claudeCostMeta = data.claude_cost_meta || state.claudeCostMeta;
    if (data.claude_session_cost_states) {
      Object.entries(data.claude_session_cost_states).forEach(([k, v]) => state.claudeSessionMeta.set(k, v));
    }
    if (Array.isArray(data.events)) data.events.forEach(mergeEvent);
    document.documentElement.setAttribute("data-view", state.view);
    document.querySelectorAll("[data-view-btn]").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-view-btn") === state.view)));
    const titles = { all: "Token Ledger Hub", antigravity: "Antigravity Ledger", codex: "Codex Ledger", claude: "Claude Code Ledger" };
    el.brandTitle.textContent = titles[state.view];
    document.title = titles[state.view];
    const now = Date.now() / 1000;
    if (!state.events.some((e) => (state.view === "all" || e.provider === state.view) && e.ts >= now - 3600) && state.view !== "antigravity") {
      state.chartWin = "30d"; syncWinButtons();
    }
    renderAll(false);
  }

  function connectStream() {
    const es = new EventSource("/api/stream");
    es.onopen = async () => {
      el.statusPill.classList.add("connected"); el.statusText.textContent = "Live";
      if (state.hasConnectedOnce) { try { await fetchSnapshot(); } catch {} }
      state.hasConnectedOnce = true;
    };
    es.onmessage = (msg) => {
      if (!msg.data) return;
      let ev; try { ev = JSON.parse(msg.data); } catch { return; }
      if (mergeEvent(ev)) {
        const match = state.view === "all" || ev.provider === state.view;
        if (match) state.freshUids.add(ev.uid);
        renderAll(match);
      }
    };
    es.onerror = () => { el.statusPill.classList.remove("connected"); el.statusText.textContent = "Reconnecting"; };
  }

  function downloadFile(name, content, type) {
    const blob = new Blob([content], { type });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  }

  function exportCsv() {
    const evs = fullyFilteredEvents(Date.now() / 1000);
    const hdr = ["timestamp_utc", "provider", "session_id", "session_label", "step", "model", "input_uncached", "cw_5m", "cw_1h", "cache_read", "output", "sub_out", "total", "usd_cost"];
    const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [hdr.join(",")];
    for (const ev of evs) {
      const ec = costOf(ev);
      lines.push([new Date(ev.ts * 1000).toISOString(), ev.provider, ev.conv, q(ev.label), ev.step, q(ev.model), ev.input, ev.cw_5m || 0, ev.cw_1h || 0, ev.cached, ev.output, ev.sub_out || 0, ev.total, ec.priced ? ec.total.toFixed(6) : ""].join(","));
    }
    downloadFile(`token-ledger-${state.view}-${fmtDayKey(Date.now() / 1000)}.csv`, lines.join("\n"), "text/csv;charset=utf-8");
    showToast(`Exported ${evs.length} rows to CSV`);
  }

  function exportJson() {
    const now = Date.now() / 1000, evs = fullyFilteredEvents(now);
    const summary = {
      exported_at: new Date().toISOString(),
      view: state.view,
      range: state.range,
      calls: evs.length,
      providers: aggByProvider(evs),
      models: aggByModel(evs),
      daily: aggByDay(evs),
      sessions: aggByConv(evs).map(({ mSet, ...rest }) => rest),
    };
    downloadFile(`token-ledger-summary-${state.view}-${fmtDayKey(now)}.json`, JSON.stringify(summary, null, 2), "application/json");
    showToast("Downloaded JSON summary");
  }

  async function copyMarkdown() {
    const now = Date.now() / 1000, evs = fullyFilteredEvents(now);
    const provs = aggByProvider(evs);
    const totCost = provs.reduce((s, p) => s + p.cost, 0);
    const totTok = provs.reduce((s, p) => s + p.total, 0);
    const md = [
      `## Token Ledger Report (${state.view}, ${state.range})`,
      `- **Total API equivalent:** $${totCost.toFixed(2)} USD`,
      `- **Total tokens:** ${fmtNum(totTok)} across ${fmtNum(evs.length)} calls`,
      "",
      "| Provider | Calls | Tokens | Cache % | Cost (USD) |",
      "| --- | ---: | ---: | ---: | ---: |",
      ...provs.filter((p) => p.steps > 0).map((p) => `| ${PROV_META[p.provider].name} | ${fmtNum(p.steps)} | ${fmtCompact(p.total)} | ${p.cachePct.toFixed(1)}% | $${p.cost.toFixed(2)} |`),
    ].join("\n");
    try { await navigator.clipboard.writeText(md); showToast("Copied Markdown report"); }
    catch { showToast("Clipboard blocked by browser"); }
  }

  function resetAllFilters() {
    state.range = "all"; state.search = ""; state.modelFilter = ""; state.convFilter = "";
    el.searchInput.value = "";
    syncRangeButtons();
    renderAll(false);
  }

  // Event wiring
  document.querySelectorAll("[data-view-btn]").forEach((b) => b.addEventListener("click", () => setView(b.getAttribute("data-view-btn"))));
  document.querySelectorAll("[data-range]").forEach((b) => b.addEventListener("click", () => {
    state.range = b.getAttribute("data-range");
    syncRangeButtons();
    renderAll(false);
  }));
  document.querySelectorAll("[data-win]").forEach((b) => b.addEventListener("click", () => {
    state.chartWin = b.getAttribute("data-win");
    syncWinButtons();
    drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000);
  }));
  el.modeTokens.addEventListener("click", () => { state.chartMode = "tokens"; el.modeTokens.setAttribute("aria-pressed", "true"); el.modeCost.setAttribute("aria-pressed", "false"); drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000); });
  el.modeCost.addEventListener("click", () => { state.chartMode = "cost"; el.modeTokens.setAttribute("aria-pressed", "false"); el.modeCost.setAttribute("aria-pressed", "true"); drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000); });

  let searchTimer = null;
  el.searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.search = el.searchInput.value; renderAll(false); }, 90);
  });
  el.modelFilter.addEventListener("change", (e) => { state.modelFilter = e.target.value; renderAll(false); });
  el.convFilter.addEventListener("change", (e) => { state.convFilter = e.target.value; renderAll(false); });
  el.clearFiltersBtn.addEventListener("click", resetAllFilters);

  el.sortSelect.addEventListener("change", (e) => {
    const [key, dir] = e.target.value.split(":");
    state.convSort = { key, dir };
    renderSessionsTable(aggByConv(viewScopedEvents(Date.now() / 1000)), Date.now() / 1000);
  });
  el.receiptSort.addEventListener("change", (e) => {
    state.receiptSort = e.target.value;
    renderReceipt(fullyFilteredEvents(Date.now() / 1000));
  });
  el.toggleAllConvsBtn.addEventListener("click", () => {
    state.showAllConvs = !state.showAllConvs;
    renderSessionsTable(aggByConv(viewScopedEvents(Date.now() / 1000)), Date.now() / 1000);
  });

  document.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => switchTab(b.getAttribute("data-tab"))));

  // Column sorting click + keyboard
  document.addEventListener("click", (e) => {
    const th = e.target.closest("th[data-sort-target]");
    if (th) {
      const target = th.getAttribute("data-sort-target"), key = th.getAttribute("data-sort-key");
      const obj = target === "conv" ? state.convSort : target === "model" ? state.modelSort : state.dailySort;
      if (obj.key === key) obj.dir = obj.dir === "asc" ? "desc" : "asc";
      else { obj.key = key; obj.dir = key === "label" || key === "model" ? "asc" : "desc"; }
      const now = Date.now() / 1000;
      if (target === "conv") {
        const opt = `${obj.key}:${obj.dir}`;
        if ([...el.sortSelect.options].some((o) => o.value === opt)) el.sortSelect.value = opt;
        renderSessionsTable(aggByConv(viewScopedEvents(now)), now);
      }
      else if (target === "model") renderModelsTable(fullyFilteredEvents(now));
      else renderDailyTable(fullyFilteredEvents(now));
      return;
    }

    const jump = e.target.closest("[data-jump]");
    if (jump) { setView(jump.getAttribute("data-jump")); return; }

    const mPick = e.target.closest("tr[data-model-pick]");
    if (mPick) { const m = mPick.getAttribute("data-model-pick"); state.modelFilter = state.modelFilter === m ? "" : m; renderAll(false); return; }

    const row = e.target.closest("[data-cid]");
    if (row) { const cid = row.getAttribute("data-cid"); state.convFilter = state.convFilter === cid ? "" : cid; renderAll(false); return; }

    if (!e.target.closest(".export-wrap")) { el.exportMenu.hidden = true; el.exportBtn.setAttribute("aria-expanded", "false"); }
  });

  el.flowSvg.addEventListener("pointerover", (e) => { const t = e.target.closest("[data-series]"); setHoverSeries(t ? t.getAttribute("data-series") : null); });
  el.flowSvg.addEventListener("pointerleave", () => setHoverSeries(null));
  el.flowLegend.addEventListener("pointerover", (e) => { const t = e.target.closest("[data-series]"); if (t) setHoverSeries(t.getAttribute("data-series")); });
  el.flowLegend.addEventListener("pointerleave", () => setHoverSeries(null));

  el.exportBtn.addEventListener("click", () => {
    const open = el.exportMenu.hidden;
    el.exportMenu.hidden = !open; el.exportBtn.setAttribute("aria-expanded", String(open));
  });
  el.btnExportCsv.addEventListener("click", () => { el.exportMenu.hidden = true; exportCsv(); });
  el.btnExportJson.addEventListener("click", () => { el.exportMenu.hidden = true; exportJson(); });
  el.btnCopyMd.addEventListener("click", () => { el.exportMenu.hidden = true; copyMarkdown(); });

  el.helpBtn.addEventListener("click", () => { el.helpModal.hidden = false; });
  el.closeHelpBtn.addEventListener("click", () => { el.helpModal.hidden = true; });
  el.helpModal.addEventListener("click", (e) => { if (e.target === el.helpModal) el.helpModal.hidden = true; });

  el.resetRatesBtn.addEventListener("click", () => {
    state.rateOverrides = {}; saveJson(RATES_KEY, {});
    state.monthlyBudget = null; localStorage.removeItem(BUDGET_KEY);
    renderAll(false);
    showToast("Rates & budget reset to defaults");
  });

  el.budgetInput.addEventListener("input", () => {
    const v = el.budgetInput.value.trim();
    const num = Number(v);
    if (v === "" || !Number.isFinite(num) || num <= 0) { state.monthlyBudget = null; localStorage.removeItem(BUDGET_KEY); }
    else { state.monthlyBudget = num; localStorage.setItem(BUDGET_KEY, String(num)); }
    renderLead(fullyFilteredEvents(Date.now() / 1000), viewScopedEvents(Date.now() / 1000), Date.now() / 1000, false);
  });

  el.ratesBody.addEventListener("input", (e) => {
    const inp = e.target.closest("input[data-rkey][data-rfield]"); if (!inp) return;
    const rk = inp.getAttribute("data-rkey"), rf = inp.getAttribute("data-rfield"), raw = inp.value.trim();
    const base = DEFAULT_RATES.find((r) => r.key === rk); if (!base) return;
    let parsed = null;
    if (raw !== "") { const num = Number(raw); if (!Number.isFinite(num) || num < 0) return; parsed = num; }
    const next = Object.assign({}, state.rateOverrides[rk] || {});
    if (parsed === base[rf]) delete next[rf]; else next[rf] = parsed;
    if (Object.keys(next).length === 0) delete state.rateOverrides[rk]; else state.rateOverrides[rk] = next;
    saveJson(RATES_KEY, state.rateOverrides);
    renderAll(false);
  });

  // Seismograph hover tooltip
  el.usageChart.addEventListener("mousemove", (e) => {
    const g = state.chartGeom; if (!g) return;
    const rect = el.usageChart.getBoundingClientRect(), x = e.clientX - rect.left, y = e.clientY - rect.top;
    if (x < g.pad.left || x > g.w - g.pad.right || y < g.pad.top || y > g.pad.top + g.plotH) {
      if (state.hoverBin !== -1) { state.hoverBin = -1; el.chartTooltip.style.display = "none"; drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000); }
      return;
    }
    const idx = Math.min(g.bucketCount - 1, Math.max(0, Math.floor((x - g.pad.left) / g.slotW)));
    const b = state.lastBins[idx]; if (!b) return;
    if (state.hoverBin !== idx) { state.hoverBin = idx; drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000); }
    const label = g.win === "30d" ? fmtDayKey(b.ts) : `${fmtHHMM(b.ts)} ${TZ}`;
    el.chartTooltip.innerHTML = `
      <div class="tt-head"><span>${esc(label)}</span><span class="tt-muted">${b.steps} call${b.steps === 1 ? "" : "s"}</span></div>
      ${state.view === "all"
        ? `<div class="tt-row"><span class="tt-k"><span class="swatch swatch--ag"></span>Antigravity</span><span>${fmtCompact(b.byProv.antigravity)} (${esc(fmtUsdPlain(b.byProvCost.antigravity))})</span></div>
           <div class="tt-row"><span class="tt-k"><span class="swatch swatch--cx"></span>Codex</span><span>${fmtCompact(b.byProv.codex)} (${esc(fmtUsdPlain(b.byProvCost.codex))})</span></div>
           <div class="tt-row"><span class="tt-k"><span class="swatch swatch--cl"></span>Claude Code</span><span>${fmtCompact(b.byProv.claude)} (${esc(fmtUsdPlain(b.byProvCost.claude))})</span></div>`
        : `<div class="tt-row"><span class="tt-k"><span class="swatch swatch--input"></span>Input</span><span>${fmtCompact(b.input)}</span></div>
           ${b.cwrite > 0 ? `<div class="tt-row"><span class="tt-k"><span class="swatch swatch--cwrite"></span>C. write</span><span>${fmtCompact(b.cwrite)}</span></div>` : ""}
           <div class="tt-row"><span class="tt-k"><span class="swatch swatch--cached"></span>C. read</span><span>${fmtCompact(b.cached)}</span></div>
           <div class="tt-row"><span class="tt-k"><span class="swatch swatch--output"></span>Output</span><span>${fmtCompact(b.output)}</span></div>`}
      <div class="tt-row tt-total"><span>Total</span><span>${fmtCompact(b.total)} / ${esc(fmtUsdPlain(b.cost))}</span></div>`;
    el.chartTooltip.style.display = "block";
    const tw = el.chartTooltip.offsetWidth || 226, th = el.chartTooltip.offsetHeight || 132, wr = el.chartWrap.getBoundingClientRect();
    let left = e.clientX - wr.left + 14; if (left + tw > wr.width - 8) left = e.clientX - wr.left - tw - 14;
    el.chartTooltip.style.left = `${Math.max(8, left)}px`;
    el.chartTooltip.style.top = `${Math.max(8, Math.min(wr.height - th - 8, e.clientY - wr.top - th / 2))}px`;
  });
  el.usageChart.addEventListener("mouseleave", () => { state.hoverBin = -1; el.chartTooltip.style.display = "none"; drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000); });

  // Global keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    const tag = (document.activeElement && document.activeElement.tagName) || "";
    const inField = tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA";
    if (e.key === "Escape") { el.exportMenu.hidden = true; el.helpModal.hidden = true; if (inField) document.activeElement.blur(); return; }
    if (inField || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "1") setView("all");
    else if (e.key === "2") setView("antigravity");
    else if (e.key === "3") setView("codex");
    else if (e.key === "4") setView("claude");
    else if (e.key === "/") { e.preventDefault(); el.searchInput.focus(); }
    else if (e.key.toLowerCase() === "r") resetAllFilters();
    else if (e.key.toLowerCase() === "e") exportCsv();
    else if (e.key === "?") el.helpModal.hidden = !el.helpModal.hidden;
  });

  if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000)).observe(el.chartWrap);
  else window.addEventListener("resize", () => drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => drawSeismograph(fullyFilteredEvents(Date.now() / 1000), Date.now() / 1000));

  setInterval(() => {
    const now = Date.now() / 1000;
    drawSeismograph(fullyFilteredEvents(now), now);
    renderFooter(now);
    if (state.activeTab === "convs") renderSessionsTable(aggByConv(viewScopedEvents(now)), now);
  }, 5000);

  fetchSnapshot().catch((err) => { console.error("Snapshot failed:", err); el.statusText.textContent = "Snapshot failed"; }).finally(connectStream);
})();
