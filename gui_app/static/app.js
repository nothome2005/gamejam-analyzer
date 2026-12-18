/* GameJam.io — Authentic itch.io-styled GUI Controller for Game Jam Analyzer */
(() => {
  "use strict";

  const VALID_GENRES = [
    "Action", "Adventure", "Horror", "Platformer", "Puzzle",
    "RPG", "Roguelike", "Simulation", "Strategy", "Visual Novel",
  ];

  const CRITERIA = [
    ["gameplay_score", "Gameplay"],
    ["theme_score", "Theme Relevance"],
    ["visual_score", "Graphics & Art"],
    ["audio_score", "Audio & SFX"],
    ["code_quality", "Code Quality"],
  ];

  const GENRE_PALETTES = {
    Platformer: ["#fa5c5c", "#7c2d12", "#fde047"],
    Puzzle: ["#0ea5e9", "#1e3a8a", "#bae6fd"],
    Horror: ["#991b1b", "#18181b", "#f87171"],
    Action: ["#ea580c", "#3b0764", "#fdba74"],
    Adventure: ["#0d9488", "#134e4a", "#99f6e4"],
    RPG: ["#7c3aed", "#1e1b4b", "#f5d0fe"],
    Roguelike: ["#dc2626", "#27272a", "#fca5a5"],
    Simulation: ["#16a34a", "#14532d", "#bbf7d0"],
    Strategy: ["#2563eb", "#0f172a", "#93c5fd"],
    "Visual Novel": ["#ec4899", "#4a044e", "#fbcfe8"],
  };

  const DRAFT_KEY = "gja_itch_submission_draft_v1";
  const THEME_KEY = "gja_itch_theme_v1";
  const LLM_PREFS_KEY = "gja_itch_llm_prefs_v1";

  const state = {
    view: "catalog",
    scanMode: "url",
    role: "Organizer",
    catGenre: "",
    catEngine: "",
    subGenres: ["Platformer", "Puzzle"],
    evalScores: { gameplay_score: 4, theme_score: 4, visual_score: 4, audio_score: 4, code_quality: 4 },
    lastScan: null,
    jams: [],
    presets: {},
    llm: {
      provider: "auto",
      model: "gemini-4-hydrogen",
      base_url: "http://127.0.0.1:11434/v1",
      temperature: 0.1,
      follow_subpages: true,
      api_key: "",
    },
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(message, kind = "info") {
    const box = $("#toast-container");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    box.append(el);
    setTimeout(() => el.remove(), 4600);
  }

  function formatApiError(data, status) {
    if (!data) return `HTTP ${status}`;
    if (typeof data === "string") return data;
    const parts = [data.title || `HTTP ${status}`, data.detail || ""].filter(Boolean);
    if (Array.isArray(data.invalid_params) && data.invalid_params.length) {
      parts.push(data.invalid_params.map((p) => `${p.name}: ${p.reason}`).join("; "));
    }
    return parts.join(" — ");
  }

  async function api(path, options = {}) {
    const headers = Object.assign(
      { "Content-Type": "application/json", "X-User-Role": state.role },
      options.headers || {}
    );
    const resp = await fetch(path, { ...options, headers });
    let data = null;
    const ct = resp.headers.get("content-type") || "";
    if (resp.status !== 204 && ct.includes("json")) data = await resp.json();
    else if (resp.status !== 204) data = await resp.text();
    return { ok: resp.ok, status: resp.status, data };
  }

  async function upstream(method, path, body = null) {
    const opts = { method };
    if (body !== null) opts.body = JSON.stringify(body);
    return api(`/api/upstream/${path.replace(/^\//, "")}`, opts);
  }

  function futureSchedule() {
    const now = new Date();
    now.setUTCMinutes(0, 0, 0);
    const s = new Date(now.getTime() + 24 * 3600_000);
    const sub = new Date(s.getTime() + 72 * 3600_000);
    const rev = new Date(sub.getTime() + 48 * 3600_000);
    return [s.toISOString(), sub.toISOString(), rev.toISOString()];
  }

  /* Procedural crisp indie SVG game cover matching itch.io 315×220 cards */
  function makeCoverSvg(title, genre, engine) {
    const [c1, c2, c3] = GENRE_PALETTES[genre] || ["#fa5c5c", "#1e293b", "#fde68a"];
    let hash = 0;
    for (let i = 0; i < title.length; i++) hash = (hash * 31 + title.charCodeAt(i)) | 0;
    const ox = Math.abs(hash) % 70;
    const oy = Math.abs(hash >> 3) % 45;
    const shortTitle = esc(title.slice(0, 22));
    const safeId = `g${Math.abs(hash)}`;
    return `
      <svg viewBox="0 0 315 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${shortTitle}">
        <defs>
          <linearGradient id="${safeId}" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="${c1}"/>
            <stop offset="100%" stop-color="${c2}"/>
          </linearGradient>
        </defs>
        <rect width="315" height="220" fill="url(#${safeId})"/>
        <circle cx="${230 - ox * 0.4}" cy="${55 + oy * 0.4}" r="42" fill="${c3}" fill-opacity="0.28"/>
        <polygon points="0,220 ${75 + ox},132 ${170 + ox * 0.3},185 ${250 - ox * 0.5},115 315,175 315,220" fill="#000" fill-opacity="0.22"/>
        <rect x="18" y="162" width="44" height="6" rx="2" fill="${c3}" fill-opacity="0.85"/>
        <text x="18" y="138" font-family="Lato, Segoe UI, sans-serif" font-size="22" font-weight="900" fill="#FFFFFF" letter-spacing="-0.4">${shortTitle}</text>
        <text x="18" y="196" font-family="Consolas, monospace" font-size="11" font-weight="700" fill="#FFFFFF" fill-opacity="0.85">${esc((engine || "INDIE").toUpperCase())}</text>
      </svg>`;
  }

  // ── Status & Navigation ──────────────────────────────────────────
  async function refreshStatus() {
    const pill = $("#api-status-pill");
    const txt = $("#api-status-text");
    try {
      const { ok, data } = await api("/api/gui/status");
      if (ok && data.upstream_ok) {
        pill.className = "api-dot-wrap ok";
        const mode = data.api_mode === "embedded" ? "Embedded" : "API";
        txt.textContent = `${mode} OK (${data.upstream?.latency_ms ?? 0}ms)`;
      } else {
        pill.className = "api-dot-wrap err";
        txt.textContent = "API Offline";
      }
      $("#set-api-url").value = data?.api_url || "http://127.0.0.1:8000";
      $("#set-embedded").checked = data?.api_mode === "embedded";
      $("#set-embedded").disabled = !data?.embedded_available;
    } catch {
      pill.className = "api-dot-wrap err";
      txt.textContent = "Offline";
    }
    updateProviderBadge();
  }

  function updateProviderBadge() {
    const labels = {
      auto: "Provider: Auto",
      ollama: `Ollama: ${state.llm.model}`,
      lmstudio: `LM Studio: ${state.llm.model}`,
      llamacpp: `llama.cpp: ${state.llm.model}`,
      basalt: `Basalt: ${state.llm.model}`,
      openai_compat: `OpenAI-Compat: ${state.llm.model}`,
      gemini: `Gemini: ${state.llm.model || "gemini-4-hydrogen"}`,
      heuristic: "Heuristic (offline)",
    };
    $("#scanner-provider-badge").textContent = labels[state.llm.provider] || "Provider: Auto";
  }

  function loadLlmPrefs() {
    try {
      const saved = JSON.parse(localStorage.getItem(LLM_PREFS_KEY) || "null");
      if (saved && typeof saved === "object") {
        state.llm.provider = saved.provider || "auto";
        state.llm.model = saved.model || "gemini-4-hydrogen";
        state.llm.base_url = saved.base_url || "http://127.0.0.1:11434/v1";
        state.llm.temperature = Number(saved.temperature ?? 0.1);
        state.llm.follow_subpages = saved.follow_subpages !== false;
      }
    } catch { /* ignore */ }
  }

  function saveLlmPrefs() {
    try {
      // Never persist API keys to localStorage
      localStorage.setItem(LLM_PREFS_KEY, JSON.stringify({
        provider: state.llm.provider,
        model: state.llm.model,
        base_url: state.llm.base_url,
        temperature: state.llm.temperature,
        follow_subpages: state.llm.follow_subpages,
      }));
    } catch { /* ignore */ }
  }

  async function loadPresets() {
    const { ok, data } = await api("/api/gui/llm/presets");
    if (!ok || !data) return;
    state.presets = data;
    const wrap = $("#llm-preset-buttons");
    wrap.innerHTML = Object.entries(data).map(([key, p]) =>
      `<button type="button" class="preset-btn ${state.llm.provider === key ? "active" : ""}" data-preset="${esc(key)}">${esc(p.label)}</button>`
    ).join("");
    wrap.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = state.presets[btn.dataset.preset];
        if (!p) return;
        $("#set-llm-provider").value = p.provider;
        if (p.base_url) $("#set-llm-base").value = p.base_url;
        if (p.default_model) $("#set-llm-model").value = p.default_model;
        $("#llm-preset-hint").textContent = p.hint || "";
        wrap.querySelectorAll(".preset-btn").forEach((x) => x.classList.toggle("active", x === btn));
      });
    });
  }

  function switchView(name) {
    state.view = name;
    $$(".view").forEach((v) => {
      const active = v.id === `view-${name}`;
      v.classList.toggle("active", active);
      v.hidden = !active;
    });
    $$(".nav-link").forEach((btn) => {
      if (btn.dataset.view === name) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });

    if (name === "catalog") loadCatalog();
    if (name === "jams") loadJams();
    if (name === "teams") loadJams().then(loadTeams);
    if (name === "submit") loadJams();
    if (name === "jury") loadJams().then(loadJurySubmissions);
    if (name === "leaderboard") loadJams().then(loadLeaderboardAndAnalytics);
    if (name === "history") { loadHistory(); loadActivity(); }
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  // ── 1. Browse Games (itch.io Storefront) ─────────────────────────
  function renderFacetMenus() {
    const genreWrap = $("#cat-genre-chips");
    genreWrap.innerHTML = [`<button type="button" class="facet-btn ${state.catGenre === "" ? "active" : ""}" data-g="">All genres</button>`]
      .concat(VALID_GENRES.map((g) => `<button type="button" class="facet-btn ${state.catGenre === g ? "active" : ""}" data-g="${esc(g)}">${esc(g)}</button>`))
      .join("");
    genreWrap.querySelectorAll(".facet-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.catGenre = b.dataset.g;
        renderFacetMenus();
        loadCatalog();
      });
    });

    $("#cat-engine-list").querySelectorAll(".facet-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.engine === state.catEngine);
    });

    const subWrap = $("#sub-genre-chips");
    subWrap.innerHTML = VALID_GENRES.map(
      (g) => `<button type="button" class="genre-chip ${state.subGenres.includes(g) ? "active" : ""}" data-sg="${esc(g)}">${esc(g)}</button>`
    ).join("");
    subWrap.querySelectorAll(".genre-chip").forEach((b) => {
      b.addEventListener("click", () => {
        const g = b.dataset.sg;
        if (state.subGenres.includes(g)) state.subGenres = state.subGenres.filter((x) => x !== g);
        else if (state.subGenres.length < 3) state.subGenres.push(g);
        else toast("Можна обрати не більше 3 жанрів (REQ-F-011).", "warn");
        renderFacetMenus();
        saveDraft();
      });
    });
  }

  async function loadCatalog() {
    const params = new URLSearchParams({ page: "1", page_size: "50" });
    if (state.catGenre) params.set("genre", state.catGenre);
    if (state.catEngine) params.set("engine", state.catEngine);
    const { ok, data, status } = await upstream("GET", `catalog/projects?${params.toString()}`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }

    const q = $("#cat-search").value.trim().toLowerCase();
    const items = (Array.isArray(data) ? data : []).filter((p) =>
      !q || (p.title || p.project_name || "").toLowerCase().includes(q) || (p.team_id || "").toLowerCase().includes(q)
    );
    $("#cat-count").textContent = `(${items.length} ${items.length === 1 ? "result" : "results"})`;

    const tagsBar = $("#cat-active-tags");
    const activeChips = [];
    if (state.catEngine) activeChips.push(`<span class="tag-pill tag-coral">Engine: ${esc(state.catEngine)}</span>`);
    if (state.catGenre) activeChips.push(`<span class="tag-pill tag-coral">Genre: ${esc(state.catGenre)}</span>`);
    if (activeChips.length) {
      tagsBar.hidden = false;
      tagsBar.innerHTML = activeChips.join(" ") + ` <button type="button" class="link-btn" id="clear-cat-filters">Clear filters</button>`;
      $("#clear-cat-filters").addEventListener("click", () => {
        state.catGenre = ""; state.catEngine = ""; $("#cat-search").value = "";
        renderFacetMenus(); loadCatalog();
      });
    } else tagsBar.hidden = true;

    const grid = $("#cat-grid");
    if (!items.length) {
      grid.innerHTML = `
        <div class="empty-box" style="grid-column:1/-1;">
          <div class="empty-emoji">🕹️</div>
          <strong>No games yet</strong>
          <p>Натисни <strong>«+ Load Demo Jam»</strong> ліворуч або імпортуй джем за посиланням у вкладці <strong>AI Scanner</strong>.</p>
        </div>`;
      return;
    }

    grid.innerHTML = items.map((p) => {
      const title = p.title || p.project_name || "Untitled Game";
      const primaryGenre = (p.genres || [])[0] || "";
      const genreTags = (p.genres || []).map((g) => `<span class="genre-flag coral">${esc(g)}</span>`).join(" ");
      return `
        <article class="game-cell">
          <div class="game-thumb">
            ${makeCoverSvg(title, primaryGenre, p.engine)}
            ${p.build_size_mb ? `<span class="game-thumb-badge">${p.build_size_mb} MB</span>` : ""}
          </div>
          <span class="game-cell-title">${esc(title)}</span>
          <div class="game-cell-author">${esc(p.engine || "Indie")} • <code>${esc(p.team_id)}</code></div>
          <div class="game-cell-foot">
            <div style="display:flex;gap:4px;flex-wrap:wrap;">${genreTags || '<span class="genre-flag">Indie</span>'}</div>
            ${p.build_url ? `<a class="play-link" href="${esc(p.build_url)}" target="_blank" rel="noopener">Play ↗</a>` : ""}
          </div>
        </article>`;
    }).join("");
  }

  // ── 2. Jams ──────────────────────────────────────────────────────
  function populateJamSelects() {
    const html = state.jams.length
      ? state.jams.map((j) => `<option value="${esc(j.id)}">${esc(j.title)} (${esc(j.status)})</option>`).join("")
      : `<option value="">— No jams yet —</option>`;
    ["#teams-jam-select", "#sub-jam-select", "#jury-jam-select", "#lb-jam-select"].forEach((sel) => {
      const el = $(sel);
      const prev = el.value;
      el.innerHTML = html;
      if (prev && state.jams.some((j) => j.id === prev)) el.value = prev;
    });
  }

  function bannerClass(status) {
    if (status === "Active") return "active-jam";
    if (status === "Under Review") return "review-jam";
    if (status === "Completed") return "done-jam";
    return "";
  }

  async function loadJams() {
    const filter = $("#jams-status-filter").value;
    const qs = filter ? `?status=${encodeURIComponent(filter)}` : "";
    const { ok, data, status } = await upstream("GET", `jams${qs}`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    state.jams = Array.isArray(data) ? data : [];
    populateJamSelects();

    const list = $("#jams-list");
    if (!state.jams.length) {
      list.innerHTML = `
        <div class="paper-card empty-box" style="grid-column:1/-1;">
          <div class="empty-emoji">🏆</div>
          <strong>No game jams hosted yet</strong>
          <p>Створи джем кнопкою <strong>«+ Host a Jam»</strong> або автоматично розпарси посилання через <strong>AI Scanner</strong>.</p>
        </div>`;
      return;
    }

    list.innerHTML = state.jams.map((j) => `
      <article class="jam-card">
        <div class="jam-banner ${bannerClass(j.status)}">
          <span class="jam-status-pill">${esc(j.status)}</span>
          <h3>${esc(j.title)}</h3>
          <p>Theme: ${esc(j.theme)}</p>
        </div>
        <div class="jam-body">
          <div class="jam-dates">
            ID: <code>${esc(j.id)}</code><br/>
            Start: <code>${esc(j.start_time)}</code><br/>
            Submission DL: <code>${esc(j.submission_deadline)}</code><br/>
            Review DL: <code>${esc(j.review_deadline)}</code>
          </div>
          <div class="row-actions" style="margin-top:auto;">
            ${["Active", "Under Review", "Completed"].map((st) =>
              `<button type="button" class="btn btn-sm ${j.status === st ? "btn-coral" : "btn-outline"} jam-status-btn" data-id="${esc(j.id)}" data-st="${esc(st)}">→ ${esc(st)}</button>`
            ).join("")}
          </div>
        </div>
      </article>`).join("");

    list.querySelectorAll(".jam-status-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const { ok: uok, data: ud, status: ust } = await upstream("PATCH", `jams/${b.dataset.id}/status`, { status: b.dataset.st });
        if (!uok) { toast(formatApiError(ud, ust), "err"); return; }
        toast(`Status changed to ${b.dataset.st}.`, "ok");
        await loadJams();
      });
    });
  }

  // ── 3. AI Scanner ────────────────────────────────────────────────
  function setScanMode(mode) {
    state.scanMode = mode;
    $$("[data-scan-mode]").forEach((b) => {
      const isActive = b.dataset.scanMode === mode;
      b.classList.toggle("active", isActive);
      b.setAttribute("aria-pressed", String(isActive));
    });
    $("#scan-mode-url").hidden = mode !== "url";
    $("#scan-mode-batch").hidden = mode !== "batch";
    $("#scan-mode-raw").hidden = mode !== "raw";
  }

  function renderScanResult(res) {
    state.lastScan = res;
    $("#scan-empty").hidden = true;
    $("#batch-results-wrap").hidden = true;
    $("#import-form").hidden = false;

    const pct = Math.round((res.confidence_score || 0) * 100);
    const cb = $("#confidence-badge");
    cb.textContent = `Confidence: ${pct}%`;
    cb.className = `tag-pill ${pct >= 75 ? "tag-green" : pct >= 55 ? "tag-warn" : "tag-danger"}`;

    const warnBox = $("#scan-warnings");
    if (res.warnings && res.warnings.length) {
      warnBox.hidden = false;
      warnBox.innerHTML = res.warnings.map((w) => `• ${esc(w)}`).join("<br>");
    } else warnBox.hidden = true;

    $("#res-source").textContent = res.source_url;
    $("#res-provider").textContent = `${res.provider_used} (${res.model_used})`;
    $("#res-links").textContent = String(res.links_found || 0);

    $("#imp-title").value = res.title || "";
    $("#imp-theme").value = res.theme || "";
    $("#imp-penalty").value = res.penalty_per_hour_percent ?? 5.0;
    $("#imp-start").value = res.start_time || "";
    $("#imp-sub-dl").value = res.submission_deadline || "";
    $("#imp-rev-dl").value = res.review_deadline || "";

    $("#res-genres").innerHTML = (res.recommended_genres || []).length
      ? res.recommended_genres.map((g) => `<span class="tag-pill tag-coral">${esc(g)}</span>`).join("")
      : `<span class="hint">None detected</span>`;
    $("#res-engines").innerHTML = (res.engines_mentioned || []).length
      ? res.engines_mentioned.map((e) => `<span class="tag-pill">${esc(e)}</span>`).join("")
      : `<span class="hint">None mentioned</span>`;

    const sumParts = [];
    if (res.description) sumParts.push(`<strong>Description:</strong> ${esc(res.description)}`);
    if (res.rules_summary) sumParts.push(`<strong>Rules:</strong> ${esc(res.rules_summary)}`);
    if (res.prize_info) sumParts.push(`<strong>Prizes:</strong> ${esc(res.prize_info)}`);
    const sumBox = $("#res-summary-box");
    if (sumParts.length) { sumBox.hidden = false; sumBox.innerHTML = sumParts.join("<br>"); }
    else sumBox.hidden = true;

    const projWrap = $("#res-projects-wrap");
    const projList = $("#res-projects-list");
    if (res.detected_projects && res.detected_projects.length) {
      projWrap.hidden = false;
      projList.innerHTML = res.detected_projects.map((p, i) => `
        <label class="proj-row">
          <span style="display:flex;align-items:center;gap:8px;min-width:0;">
            <input type="checkbox" class="proj-check" data-idx="${i}" checked style="width:auto;accent-color:#fa5c5c;" />
            <span><strong>${esc(p.title)}</strong> <span class="hint">(${esc(p.team_name)} • ${esc(p.engine)})</span></span>
          </span>
          <span class="tag-pill">${esc((p.genres || []).join(", ") || "Indie")}</span>
        </label>`).join("");
    } else {
      projWrap.hidden = true;
      projList.innerHTML = "";
    }
  }

  async function handleScanSubmit(ev) {
    ev.preventDefault();
    const btns = ["#btn-run-scan", "#btn-run-batch", "#btn-run-raw"].map((s) => $(s)).filter(Boolean);
    btns.forEach((b) => { b.disabled = true; });

    try {
      if (state.scanMode === "batch") {
        const urls = $("#scan-batch-input").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        if (!urls.length) { toast("Додайте хоча б одну URL-адресу.", "warn"); return; }
        const { ok, data, status } = await api("/api/gui/scan/batch", {
          method: "POST", body: JSON.stringify({ urls, llm: state.llm }),
        });
        if (!ok) { toast(formatApiError(data, status), "err"); return; }
        $("#scan-empty").hidden = true;
        $("#import-form").hidden = true;
        const wrap = $("#batch-results-wrap");
        wrap.hidden = false;
        wrap.innerHTML = `<h3>Batch Results (${data.total})</h3>` + data.results.map((r) => r.ok
          ? `<div class="proj-row" style="margin-bottom:6px;">
              <span><strong>${esc(r.result.title)}</strong> <span class="hint">${esc(r.url)}</span></span>
              <button type="button" class="btn btn-sm btn-outline batch-open" data-scan="${esc(r.result.scan_id)}">Open</button>
             </div>`
          : `<div class="notice notice-danger" style="margin-bottom:6px;"><strong>${esc(r.url)}</strong>: ${esc(r.error)}</div>`
        ).join("");
        wrap.querySelectorAll(".batch-open").forEach((b) => {
          b.addEventListener("click", () => {
            const match = data.results.find((x) => x.ok && x.result.scan_id === b.dataset.scan);
            if (match) renderScanResult(match.result);
          });
        });
        toast(`Batch done: ${data.results.filter((x) => x.ok).length}/${data.total} succeeded.`, "ok");
        return;
      }

      const followSub = $("#scan-follow-subpages")?.checked !== false;
      const payload = {
        follow_subpages: followSub,
        llm: { ...state.llm, follow_subpages: followSub },
      };
      if (state.scanMode === "url") {
        payload.url = $("#scan-url-input").value.trim();
        if (!payload.url) { toast("Введіть URL сторінки джему.", "warn"); return; }
      } else {
        payload.raw_text = $("#scan-raw-input").value;
        if (!payload.raw_text.trim()) { toast("Вставте текст або HTML для аналізу.", "warn"); return; }
      }
      const { ok, data, status } = await api("/api/gui/scan", { method: "POST", body: JSON.stringify(payload) });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      renderScanResult(data);
      toast(`Parsed successfully (${data.provider_used}).`, "ok");
    } finally {
      btns.forEach((b) => { b.disabled = false; });
    }
  }

  async function handleImportSubmit(ev) {
    ev.preventDefault();
    const checkedIndices = $$(".proj-check:checked").map((el) => Number(el.dataset.idx));
    const projects = ($("#imp-with-projects").checked && state.lastScan?.detected_projects)
      ? state.lastScan.detected_projects.filter((_, i) => checkedIndices.includes(i))
      : [];
    const payload = {
      scan_id: state.lastScan?.scan_id || null,
      title: $("#imp-title").value.trim(),
      theme: $("#imp-theme").value.trim(),
      start_time: $("#imp-start").value.trim(),
      submission_deadline: $("#imp-sub-dl").value.trim(),
      review_deadline: $("#imp-rev-dl").value.trim(),
      penalty_per_hour_percent: Number($("#imp-penalty").value || 5),
      activate_immediately: $("#imp-activate").checked,
      import_projects: projects.length > 0,
      projects,
    };
    const { ok, data, status } = await api("/api/gui/import", { method: "POST", body: JSON.stringify(payload) });
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    const count = data.imported_projects?.length || 0;
    toast(`Imported «${data.jam.title}» (${data.jam.id})${count ? ` + ${count} projects` : ""}!`, "ok");
    await loadJams();
  }

  // ── 4. Submit & SHA-256 ──────────────────────────────────────────
  function saveDraft() {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({
      team_id: $("#sub-team-id").value,
      title: $("#sub-title").value,
      engine: $("#sub-engine").value,
      git_url: $("#sub-git-url").value,
      commit_hash: $("#sub-commit").value,
      sha256_checksum: $("#sub-sha").value,
      build_url: $("#sub-build-url").value,
      build_size_mb: $("#sub-size").value,
      genres: state.subGenres,
    }));
    $("#draft-status").textContent = `Draft saved ${new Date().toLocaleTimeString()}`;
  }

  function loadDraft() {
    try {
      const d = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null");
      if (!d) return;
      if (d.team_id) $("#sub-team-id").value = d.team_id;
      if (d.title) $("#sub-title").value = d.title;
      if (d.engine) $("#sub-engine").value = d.engine;
      if (d.git_url) $("#sub-git-url").value = d.git_url;
      if (d.commit_hash) $("#sub-commit").value = d.commit_hash;
      if (d.sha256_checksum) $("#sub-sha").value = d.sha256_checksum;
      if (d.build_url) $("#sub-build-url").value = d.build_url;
      if (d.build_size_mb) $("#sub-size").value = d.build_size_mb;
      if (Array.isArray(d.genres)) state.subGenres = d.genres.slice(0, 3);
      updateSizeMeter();
    } catch { /* ignore */ }
  }

  function updateSizeMeter() {
    const val = Number($("#sub-size").value || 0);
    const fill = $("#size-meter-fill");
    fill.style.width = `${Math.min(100, Math.round((val / 500) * 100))}%`;
    fill.classList.toggle("over", val > 500);
  }

  async function computeSha256(buf) {
    const digest = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
  }

  // ── 5. Teams ─────────────────────────────────────────────────────
  async function loadTeams() {
    const jid = $("#teams-jam-select").value;
    const list = $("#teams-list");
    if (!jid) { list.innerHTML = `<div class="empty-box">Select or create a jam first.</div>`; return; }
    const { ok, data, status } = await upstream("GET", `jams/${jid}/teams`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    if (!data.length) { list.innerHTML = `<div class="empty-box">No teams registered in this jam yet.</div>`; return; }
    list.innerHTML = data.map((t) => {
      const members = (t.members || []).map((m) => `
        <div class="proj-row">
          <span><strong>${esc(m.name || m.username || m.user_id)}</strong> <span class="hint">(${esc(m.specialization)} • <code>${esc(m.user_id)}</code>)</span></span>
          <button type="button" class="btn btn-sm btn-danger rm-member" data-tid="${esc(t.id)}" data-uid="${esc(m.user_id)}">Remove</button>
        </div>`).join("");
      return `
        <div class="sub-card">
          <div class="paper-head compact">
            <h3>${esc(t.name)}</h3>
            <span class="tag-pill tag-coral">Invite: ${esc(t.invite_code || "—")}</span>
          </div>
          <div class="hint">Team: <code>${esc(t.id)}</code> • Captain: <code>${esc(t.captain_id)}</code></div>
          <div class="list-stack">${members}</div>
          <div class="row-actions"><button type="button" class="btn btn-sm btn-outline use-team-btn" data-tid="${esc(t.id)}" data-inv="${esc(t.invite_code || "")}">Use in forms</button></div>
        </div>`;
    }).join("");

    list.querySelectorAll(".use-team-btn").forEach((b) => {
      b.addEventListener("click", () => {
        $("#mem-team-id").value = b.dataset.tid;
        $("#mem-invite").value = b.dataset.inv;
        $("#sub-team-id").value = b.dataset.tid;
        toast(`Selected team ${b.dataset.tid}.`, "info");
      });
    });
    list.querySelectorAll(".rm-member").forEach((b) => {
      b.addEventListener("click", async () => {
        const { ok: dok, data: dd, status: ds } = await upstream("DELETE", `teams/${b.dataset.tid}/members/${b.dataset.uid}`);
        if (!dok) { toast(formatApiError(dd, ds), "err"); return; }
        toast(`Removed ${b.dataset.uid}.`, "ok");
        loadTeams();
      });
    });
  }

  // ── 6. Jury ──────────────────────────────────────────────────────
  function renderCriteria() {
    const wrap = $("#criteria-controls");
    wrap.innerHTML = CRITERIA.map(([key, label]) => `
      <div class="criterion-row">
        <span>${esc(label)}</span>
        <div class="score-group">
          ${[1, 2, 3, 4, 5].map((n) => `<button type="button" class="score-btn ${state.evalScores[key] === n ? "active" : ""}" data-k="${key}" data-v="${n}">${n}</button>`).join("")}
        </div>
      </div>`).join("");
    wrap.querySelectorAll(".score-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.evalScores[b.dataset.k] = Number(b.dataset.v);
        renderCriteria();
      });
    });
    const avg = CRITERIA.reduce((acc, [k]) => acc + state.evalScores[k], 0) / CRITERIA.length;
    $("#eval-avg-preview").textContent = `${avg.toFixed(2)} ★`;
  }

  async function loadJurySubmissions() {
    const jid = $("#jury-jam-select").value;
    const alertBox = $("#jury-rbac-alert");
    const list = $("#jury-subs-list");
    alertBox.hidden = true;
    if (!jid) { list.innerHTML = `<div class="empty-box">Select a jam.</div>`; return; }
    const { ok, data, status } = await upstream("GET", `jams/${jid}/submissions`);
    if (!ok) {
      if (status === 403) {
        alertBox.hidden = false;
        alertBox.innerHTML = `<strong>HTTP 403 Forbidden (Under Review):</strong> ${esc(formatApiError(data, status))} Перемкніть роль на <code>Judge</code> або <code>Organizer</code> у верхньому меню.`;
        list.innerHTML = "";
        return;
      }
      toast(formatApiError(data, status), "err");
      return;
    }
    if (!data.length) { list.innerHTML = `<div class="empty-box">No submissions yet.</div>`; return; }
    list.innerHTML = data.map((s) => `
      <div class="sub-card">
        <div class="paper-head compact">
          <h3>${esc(s.title || s.project_name)}</h3>
          ${s.is_late ? `<span class="tag-pill tag-warn">Late +${s.late_minutes}m</span>` : `<span class="tag-pill tag-green">On time</span>`}
        </div>
        <div class="hint">${esc(s.engine)} • <code>${esc(s.id)}</code></div>
        <div class="tag-row">${(s.genres || []).map((g) => `<span class="genre-flag coral">${esc(g)}</span>`).join("")}</div>
        <div class="row-actions">
          <button type="button" class="btn btn-sm btn-coral select-eval-btn" data-sid="${esc(s.id)}">Rate Game</button>
          <button type="button" class="btn btn-sm btn-outline view-evals-btn" data-sid="${esc(s.id)}">View Ratings</button>
        </div>
      </div>`).join("");

    list.querySelectorAll(".select-eval-btn").forEach((b) => {
      b.addEventListener("click", () => { $("#eval-sub-id").value = b.dataset.sid; });
    });
    list.querySelectorAll(".view-evals-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const res = await upstream("GET", `submissions/${b.dataset.sid}/evaluations`);
        const box = $("#eval-existing-list");
        if (!res.ok) { box.innerHTML = `<div class="notice notice-danger">${esc(formatApiError(res.data, res.status))}</div>`; return; }
        box.innerHTML = res.data.length
          ? res.data.map((e) => `<div class="proj-row"><span><strong>${esc(e.judge_id)}</strong>: ${esc(e.comment || "No comment")}</span><span class="tag-pill tag-green">${Number(e.average_score || 0).toFixed(2)} ★</span></div>`).join("")
          : `<div class="hint">No ratings yet.</div>`;
      });
    });
  }

  // ── 7. Leaderboards & SVG Charts ─────────────────────────────────
  function renderBarChart(container, rows, labelKey, color) {
    if (!rows || !rows.length) { container.innerHTML = `<div class="empty-box">No analytics data yet.</div>`; return; }
    const maxCount = Math.max(...rows.map((r) => r.count), 1);
    const h = Math.max(120, rows.length * 36 + 16);
    const bars = rows.map((r, i) => {
      const y = 12 + i * 36;
      const bw = Math.max(8, Math.round((r.count / maxCount) * 240));
      return `
        <text x="108" y="${y + 15}" text-anchor="end" fill="var(--chart-label, #222222)" font-size="12" font-weight="700">${esc(r[labelKey])}</text>
        <rect x="118" y="${y}" width="240" height="22" rx="3" fill="var(--chart-track, #efefef)"/>
        <rect x="118" y="${y}" width="${bw}" height="22" rx="3" fill="${color}"/>
        <text x="366" y="${y + 15}" fill="var(--chart-val, #606060)" font-size="11.5" font-family="Consolas, monospace">${r.count} (${r.percentage}%)</text>`;
    }).join("");
    container.innerHTML = `<svg viewBox="0 0 460 ${h}" width="100%" role="img" aria-label="Distribution chart">${bars}</svg>`;
  }

  async function loadLeaderboardAndAnalytics() {
    const jid = $("#lb-jam-select").value;
    const [engRes, genRes] = await Promise.all([
      upstream("GET", "analytics/engines"),
      upstream("GET", "analytics/genres"),
    ]);
    renderBarChart($("#chart-engines"), engRes.ok ? engRes.data : [], "engine", "#1d9a8b");
    renderBarChart($("#chart-genres"), genRes.ok ? genRes.data : [], "genre", "#fa5c5c");

    const tbody = $("#lb-tbody");
    const kpis = $("#lb-kpis");
    if (!jid) { tbody.innerHTML = `<tr><td colspan="8" class="hint">Select a jam.</td></tr>`; kpis.innerHTML = ""; return; }
    const { ok, data, status } = await upstream("GET", `jams/${jid}/leaderboard`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    const rows = Array.isArray(data) ? data : [];
    const avg = rows.length ? (rows.reduce((a, r) => a + r.final_score, 0) / rows.length).toFixed(2) : "0.00";
    const late = rows.filter((r) => (r.penalty_points || 0) > 0).length;
    kpis.innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Submissions</div><div class="kpi-val">${rows.length}</div></div>
      <div class="kpi-card"><div class="kpi-label">Average Score</div><div class="kpi-val">${avg}</div></div>
      <div class="kpi-card"><div class="kpi-label">Late (Soft DL)</div><div class="kpi-val">${late}</div></div>
      <div class="kpi-card"><div class="kpi-label">Top Entry</div><div class="kpi-val" style="font-size:15px;">${esc(rows[0]?.title || "—")}</div></div>`;
    tbody.innerHTML = rows.length
      ? rows.map((r) => `
          <tr>
            <td><span class="rank-medal ${r.rank === 1 ? "rank-1" : ""}">#${r.rank}</span></td>
            <td><strong>${esc(r.title || r.project_name)}</strong></td>
            <td><code>${esc(r.team_id)}</code></td>
            <td>${Number(r.gameplay_score).toFixed(2)}</td>
            <td>${Number(r.theme_score).toFixed(2)}</td>
            <td>${Number(r.raw_score).toFixed(2)}</td>
            <td>${Number(r.penalty_points).toFixed(2)}</td>
            <td><strong>${Number(r.final_score).toFixed(2)}</strong></td>
          </tr>`).join("")
      : `<tr><td colspan="8" class="hint">No submissions in this jam yet.</td></tr>`;
  }

  // ── 8. History & Activity ────────────────────────────────────────
  async function loadHistory() {
    const { ok, data } = await api("/api/gui/history");
    const tbody = $("#history-tbody");
    if (!ok || !data.length) { tbody.innerHTML = `<tr><td colspan="5" class="hint">No AI scans saved yet.</td></tr>`; return; }
    tbody.innerHTML = data.map((s) => `
      <tr>
        <td><strong>${esc(s.title)}</strong><br/><span class="hint">${esc(s.source_url)}</span></td>
        <td><span class="tag-pill">${esc(s.provider_used)}</span></td>
        <td>${Math.round(s.confidence_score * 100)}%</td>
        <td>${s.imported_jam_id ? `<span class="tag-pill tag-green">→ ${esc(s.imported_jam_id)}</span>` : `<span class="tag-pill">Draft</span>`}</td>
        <td>
          <div class="row-actions">
            <button type="button" class="btn btn-sm btn-outline open-hist" data-id="${esc(s.scan_id)}">Open</button>
            <button type="button" class="btn btn-sm btn-danger del-hist" data-id="${esc(s.scan_id)}">✕</button>
          </div>
        </td>
      </tr>`).join("");
    tbody.querySelectorAll(".open-hist").forEach((b) => {
      b.addEventListener("click", () => {
        const item = data.find((x) => x.scan_id === b.dataset.id);
        if (item) { switchView("scanner"); renderScanResult(item); }
      });
    });
    tbody.querySelectorAll(".del-hist").forEach((b) => {
      b.addEventListener("click", async () => {
        await api(`/api/gui/history/${b.dataset.id}`, { method: "DELETE" });
        loadHistory();
      });
    });
  }

  async function loadActivity() {
    const { ok, data } = await api("/api/gui/activity");
    const box = $("#activity-list");
    if (!ok || !data.length) { box.innerHTML = `<div class="hint">No API calls yet.</div>`; return; }
    box.innerHTML = data.map((a) => {
      const cls = a.status_code >= 400 ? "tag-danger" : a.status_code >= 300 ? "tag-warn" : "tag-green";
      return `
        <div class="act-row">
          <span class="tag-pill">${esc(a.method)}</span>
          <span class="act-path" title="${esc(a.path)}">${esc(a.path)}</span>
          <span class="tag-pill ${cls}">${a.status_code}</span>
          <span class="hint">${a.latency_ms}ms</span>
        </div>`;
    }).join("");
  }

  function applyTheme(theme) {
    const mode = theme === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = mode;
    const btn = $("#btn-theme");
    if (btn) btn.textContent = mode === "dark" ? "☀" : "☾";
    try { localStorage.setItem(THEME_KEY, mode); } catch { /* ignore */ }
  }

  // ── Init & Event Bindings ────────────────────────────────────────
  function init() {
    let savedTheme = "light";
    try {
      savedTheme = localStorage.getItem(THEME_KEY) || (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    } catch { /* ignore */ }
    applyTheme(savedTheme);

    loadLlmPrefs();
    renderFacetMenus();
    renderCriteria();
    loadDraft();
    loadPresets();

    $("#btn-theme").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next);
    });

    $$(".nav-link").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#brand-home").addEventListener("click", (e) => { e.preventDefault(); switchView("catalog"); });
    $("#btn-goto-scanner").addEventListener("click", () => switchView("scanner"));
    $("#btn-jams-to-scan").addEventListener("click", () => switchView("scanner"));

    $("#cat-engine-list").querySelectorAll(".facet-btn").forEach((b) => {
      b.addEventListener("click", () => {
        state.catEngine = b.dataset.engine;
        renderFacetMenus();
        loadCatalog();
      });
    });

    $("#role-select").addEventListener("change", (e) => {
      state.role = e.target.value;
      toast(`Role switched to ${state.role}`, "info");
      if (state.view === "jury") loadJurySubmissions();
    });

    // Settings dialog
    const settingsDlg = $("#settings-dialog");
    $("#btn-open-settings").addEventListener("click", () => {
      $("#set-llm-provider").value = state.llm.provider;
      $("#set-llm-model").value = state.llm.model;
      $("#set-llm-base").value = state.llm.base_url;
      $("#set-llm-temp").value = state.llm.temperature;
      $("#set-llm-subpages").checked = state.llm.follow_subpages;
      $("#llm-probe-status").hidden = true;
      settingsDlg.showModal();
    });
    $("#btn-close-settings").addEventListener("click", () => settingsDlg.close());
    $("#btn-probe-llm").addEventListener("click", async () => {
      const btn = $("#btn-probe-llm");
      const box = $("#llm-probe-status");
      btn.disabled = true;
      box.hidden = false;
      box.className = "notice";
      box.textContent = "Checking server & loading models...";
      const { ok, data } = await api("/api/gui/llm/probe", {
        method: "POST",
        body: JSON.stringify({
          provider: $("#set-llm-provider").value,
          base_url: $("#set-llm-base").value.trim(),
          api_key: $("#set-llm-key").value.trim() || null,
        }),
      });
      btn.disabled = false;
      if (ok && data.online) {
        const models = data.models || [];
        $("#llm-models-datalist").innerHTML = models.map((m) => `<option value="${esc(m)}"></option>`).join("");
        if (models.length && !$("#set-llm-model").value) $("#set-llm-model").value = models[0];
        else if (models.length && ["local-model", "local-gguf", "default"].includes($("#set-llm-model").value)) {
          $("#set-llm-model").value = models[0];
        }
        box.className = "notice notice-ok";
        box.textContent = `✓ Online (${data.latency_ms}ms) • ${models.length} model(s): ${models.slice(0, 4).join(", ") || "none listed"}`;
      } else {
        box.className = "notice notice-danger";
        box.textContent = `✕ Offline: ${data?.error || "Connection failed"} (${data?.endpoint_used || ""})`;
      }
    });
    $("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      state.llm = {
        provider: $("#set-llm-provider").value,
        model: $("#set-llm-model").value.trim() || "gemini-4-hydrogen",
        base_url: $("#set-llm-base").value.trim() || "http://127.0.0.1:11434/v1",
        temperature: Number($("#set-llm-temp").value ?? 0.1),
        follow_subpages: $("#set-llm-subpages").checked,
        api_key: $("#set-llm-key").value.trim() || "",
      };
      $("#scan-follow-subpages").checked = state.llm.follow_subpages;
      saveLlmPrefs();
      await api("/api/gui/settings/connection", {
        method: "POST",
        body: JSON.stringify({
          api_url: $("#set-api-url").value.trim(),
          use_embedded: $("#set-embedded").checked,
        }),
      });
      settingsDlg.close();
      await refreshStatus();
      toast("Settings saved.", "ok");
    });

    // Auto-fill Submit Game from URL via LLM
    $("#btn-autofill-proj").addEventListener("click", async () => {
      const url = $("#proj-autofill-url").value.trim();
      if (!url) return toast("Paste a game itch.io or GitHub URL first.", "warn");
      const btn = $("#btn-autofill-proj");
      btn.disabled = true;
      btn.textContent = "⏳ Scanning...";
      const { ok, data, status } = await api("/api/gui/scan-project", {
        method: "POST",
        body: JSON.stringify({ url, llm: state.llm }),
      });
      btn.disabled = false;
      btn.textContent = "✦ Auto-Fill";
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      if (data.title) $("#sub-title").value = data.title;
      if (data.engine) $("#sub-engine").value = data.engine;
      if (data.git_url) $("#sub-git-url").value = data.git_url;
      if (data.build_url) $("#sub-build-url").value = data.build_url;
      if (data.build_size_mb) $("#sub-size").value = data.build_size_mb;
      if (Array.isArray(data.genres) && data.genres.length) {
        state.subGenres = data.genres.slice(0, 3);
        renderFacetMenus();
      }
      updateSizeMeter();
      saveDraft();
      toast(`Auto-filled «${data.title}» (${data.provider_used})!`, "ok");
    });

    // Host a Jam dialog
    const njDlg = $("#new-jam-dialog");
    $("#btn-new-jam").addEventListener("click", () => {
      const [s, sub, rev] = futureSchedule();
      $("#nj-start").value = s;
      $("#nj-sub").value = sub;
      $("#nj-rev").value = rev;
      njDlg.showModal();
    });
    $("#btn-cancel-new-jam").addEventListener("click", () => njDlg.close());
    $("#new-jam-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const { ok, data, status } = await upstream("POST", "jams", {
        title: $("#nj-title").value.trim(),
        theme: $("#nj-theme").value.trim(),
        start_time: $("#nj-start").value.trim(),
        submission_deadline: $("#nj-sub").value.trim(),
        review_deadline: $("#nj-rev").value.trim(),
        penalty_per_hour_percent: Number($("#nj-penalty").value || 5),
      });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      njDlg.close();
      toast(`Hosted «${data.title}»!`, "ok");
      loadJams();
    });

    // AI Scanner
    $$("[data-scan-mode]").forEach((b) => b.addEventListener("click", () => setScanMode(b.dataset.scanMode)));
    $("#scan-form").addEventListener("submit", handleScanSubmit);
    $("#import-form").addEventListener("submit", handleImportSubmit);
    $("#btn-fill-sample-scan").addEventListener("click", () => {
      setScanMode("raw");
      $("#scan-raw-input").value = `<html><head><title>Arctic Code Jam 2027 - itch.io</title>
<meta property="og:description" content="48-hour indie game jam about surviving deep winter using Godot or Unity."></head>
<body>
<h1>Arctic Code Jam 2027</h1>
<p>Theme: Frozen Echoes</p>
<p>Start: 2027-01-15T10:00:00Z</p>
<p>Submission Deadline: 2027-01-17T10:00:00Z</p>
<p>Judging Deadline: 2027-01-20T18:00:00Z</p>
<p>Late penalty: 5% per hour after deadline. Max build size 500 MB.</p>
<p>Prize pool: $1,500 + indie publisher showcase!</p>
<p>Popular engines: Godot 4.3, Unity, Unreal Engine 5. Genres: Platformer, Puzzle, Horror.</p>
<a href="https://pixelcrafters.itch.io/ice-beacon">Ice Beacon</a>
<a href="https://github.com/aurora-devs/frost-signal">Frost Signal Repo</a>
</body></html>`;
      toast("Sample HTML loaded — click Parse Text / HTML.", "info");
    });

    // Demo Seed
    $("#btn-demo-seed").addEventListener("click", async () => {
      const btn = $("#btn-demo-seed");
      btn.disabled = true;
      const { ok, data, status } = await api("/api/gui/demo-seed", { method: "POST" });
      btn.disabled = false;
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      toast(`Loaded «${data.jam.title}» (${data.submissions_created} games)!`, "ok");
      await loadJams();
      loadCatalog();
    });

    // Browse filters
    $("#cat-refresh").addEventListener("click", loadCatalog);
    $("#cat-search").addEventListener("input", loadCatalog);
    $("#jams-status-filter").addEventListener("change", loadJams);

    // Teams
    $("#teams-jam-select").addEventListener("change", loadTeams);
    $("#create-team-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const jid = $("#teams-jam-select").value;
      if (!jid) return toast("Select a jam first.", "warn");
      const { ok, data, status } = await upstream("POST", `jams/${jid}/teams`, {
        name: $("#team-name").value.trim(),
        captain: {
          user_id: $("#cap-id").value.trim(),
          name: $("#cap-name").value.trim() || $("#cap-id").value.trim(),
          specialization: $("#cap-spec").value,
        },
      });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      $("#mem-team-id").value = data.id;
      $("#mem-invite").value = data.invite_code || "";
      $("#sub-team-id").value = data.id;
      toast(`Team «${data.name}» created (${data.id}).`, "ok");
      loadTeams();
    });
    $("#add-member-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const tid = $("#mem-team-id").value.trim();
      const { ok, data, status } = await upstream("POST", `teams/${tid}/members`, {
        invite_code: $("#mem-invite").value.trim() || null,
        member: {
          user_id: $("#mem-user-id").value.trim(),
          name: $("#mem-user-id").value.trim(),
          specialization: $("#mem-spec").value,
        },
      });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      toast("Member added.", "ok");
      loadTeams();
    });

    // Submit & SHA-256
    $("#submit-project-form").addEventListener("input", () => { updateSizeMeter(); saveDraft(); });
    $("#btn-clear-draft").addEventListener("click", () => {
      localStorage.removeItem(DRAFT_KEY);
      $("#submit-project-form").reset();
      state.subGenres = [];
      renderFacetMenus();
      updateSizeMeter();
      toast("Draft cleared.", "info");
    });
    $("#btn-gen-sha").addEventListener("click", async () => {
      const file = $("#hash-file-input").files[0];
      const buf = file ? await file.arrayBuffer() : new TextEncoder().encode($("#hash-text-input").value || "gamejam-release-v1");
      const hex = await computeSha256(buf);
      $("#hash-output").textContent = hex;
      $("#sub-sha").value = hex;
      $("#ver-sha").value = hex;
      saveDraft();
      toast("SHA-256 computed & filled.", "ok");
    });
    $("#submit-project-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const jid = $("#sub-jam-select").value;
      if (!jid) return toast("Select a jam.", "warn");
      const { ok, data, status } = await upstream("POST", `jams/${jid}/submissions`, {
        team_id: $("#sub-team-id").value.trim(),
        title: $("#sub-title").value.trim(),
        engine: $("#sub-engine").value.trim(),
        git_url: $("#sub-git-url").value.trim(),
        commit_hash: $("#sub-commit").value.trim(),
        sha256_checksum: $("#sub-sha").value.trim(),
        build_url: $("#sub-build-url").value.trim() || "https://itch.io",
        build_size_mb: Number($("#sub-size").value || 0),
        genres: state.subGenres,
      });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      $("#ver-sub-id").value = data.id;
      toast(`Submitted «${data.title}» (${data.id})${data.is_late ? " [Late]" : ""}!`, "ok");
    });
    $("#verify-hash-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const sid = $("#ver-sub-id").value.trim();
      const { ok, data, status } = await upstream("POST", `submissions/${sid}/verify-hash`, {
        provided_sha256: $("#ver-sha").value.trim(),
      });
      const box = $("#verify-result");
      box.hidden = false;
      if (!ok) { box.className = "notice notice-danger"; box.textContent = formatApiError(data, status); return; }
      box.className = `notice ${data.is_valid ? "notice-ok" : "notice-danger"}`;
      box.textContent = data.is_valid ? "✓ SHA-256 matches — build integrity verified." : "✕ Checksum mismatch!";
    });

    // Jury
    $("#jury-jam-select").addEventListener("change", loadJurySubmissions);
    $("#jury-refresh").addEventListener("click", loadJurySubmissions);
    $("#eval-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const sid = $("#eval-sub-id").value.trim();
      if (!sid) return toast("Select a submission first.", "warn");
      const { ok, data, status } = await upstream("POST", `submissions/${sid}/evaluations`, {
        judge_id: $("#eval-judge-id").value.trim(),
        ...state.evalScores,
        originality_score: state.evalScores.theme_score,
        feedback_comment: $("#eval-comment").value.trim(),
      });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      toast(`Rating saved (${Number(data.average_score || 0).toFixed(2)} ★).`, "ok");
      $("#eval-comment").value = "";
    });

    // Leaderboards & History
    $("#lb-jam-select").addEventListener("change", loadLeaderboardAndAnalytics);
    $("#lb-refresh").addEventListener("click", loadLeaderboardAndAnalytics);
    $("#lb-export-csv").addEventListener("click", () => {
      const jid = $("#lb-jam-select").value;
      if (jid) window.location.href = `/api/gui/export/leaderboard/${encodeURIComponent(jid)}`;
    });
    $("#hist-export-csv").addEventListener("click", () => { window.location.href = "/api/gui/export/history"; });
    $("#act-refresh").addEventListener("click", loadActivity);

    // Sync ARIA invalid state
    const announcer = $("#live-announcer");
    document.addEventListener("blur", (e) => {
      const el = e.target;
      if (!el.matches?.("input, select, textarea")) return;
      const invalid = el.matches(":user-invalid");
      el.setAttribute("aria-invalid", invalid ? "true" : "false");
      if (invalid && el.dataset.error) {
        const msg = document.getElementById(el.dataset.error)?.textContent?.trim();
        if (msg) announcer.textContent = msg;
      }
    }, true);

    refreshStatus();
    loadJams().then(loadCatalog);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
