/* Game Jam Analyzer Studio — Vanilla ES Module GUI Controller */
(() => {
  "use strict";

  const VALID_GENRES = [
    "Action", "Adventure", "Horror", "Platformer", "Puzzle",
    "RPG", "Roguelike", "Simulation", "Strategy", "Visual Novel",
  ];

  const CRITERIA = [
    ["gameplay_score", "Gameplay (Геймплей)"],
    ["theme_score", "Theme Relevance (Тема)"],
    ["visual_score", "Graphics (Візуал)"],
    ["audio_score", "Audio (Звук)"],
    ["code_quality", "Code Quality (Код Git)"],
  ];

  const VIEW_META = {
    scanner: ["AI-сканер ігрових джемів", "Вставте посилання — ШІ автоматично розпарсить правила, дати, жанри та проєкти"],
    catalog: ["Публічний каталог проєктів", "Фільтрація за 10 нормативними жанрами, ігровими рушіями та пошуком"],
    jams: ["Ігрові джеми та життєвий цикл", "Created → Active → Under Review → Completed із контролем UTC дедлайнів"],
    teams: ["Команди та контроль членства", "Реєстрація команд, інвайт-коди та перевірка інваріанта AC-F-002 (HTTP 409)"],
    submit: ["Подання проєкту та SHA-256", "Автозбереження чернетки, Web Crypto генератор хешу, ліміт 500 МБ та Soft Deadline"],
    jury: ["Кабінет члена журі (RBAC)", "5-бальне оцінювання та тест ізоляції доступу HTTP 403 під час Under Review"],
    leaderboard: ["Лідерборд та аналітика", "Детермінований рейтинг зі штрафами, графіки рушіїв і жанрів, експорт CSV"],
    history: ["Історія AI-сканувань та аудит API", "Локальна БД SQLite + живий журнал запитів із латентністю"],
  };

  const DRAFT_KEY = "gja_studio_submission_draft_v1";

  const state = {
    view: "scanner",
    scanMode: "url",
    role: "Organizer",
    catGenre: "",
    subGenres: ["Platformer", "Puzzle"],
    evalScores: { gameplay_score: 4, theme_score: 4, visual_score: 4, audio_score: 4, code_quality: 4 },
    lastScan: null,
    jams: [],
    llm: {
      provider: "auto",
      model: "gemini-4-hydrogen",
      base_url: "http://127.0.0.1:11434/v1",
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
    setTimeout(() => el.remove(), 4800);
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
    if (resp.status !== 204 && ct.includes("json")) {
      data = await resp.json();
    } else if (resp.status !== 204) {
      data = await resp.text();
    }
    return { ok: resp.ok, status: resp.status, data };
  }

  async function upstream(method, path, body = null) {
    const clean = path.replace(/^\//, "");
    const opts = { method };
    if (body !== null) opts.body = JSON.stringify(body);
    return api(`/api/upstream/${clean}`, opts);
  }

  function futureSchedule() {
    const now = new Date();
    now.setUTCMinutes(0, 0, 0);
    const s = new Date(now.getTime() + 24 * 3600_000);
    const sub = new Date(s.getTime() + 72 * 3600_000);
    const rev = new Date(sub.getTime() + 48 * 3600_000);
    return [s.toISOString(), sub.toISOString(), rev.toISOString()];
  }

  // ── Status & Navigation ──────────────────────────────────────────
  async function refreshStatus() {
    const pill = $("#api-status-pill");
    const txt = $("#api-status-text");
    try {
      const { ok, data } = await api("/api/gui/status");
      if (ok && data.upstream_ok) {
        pill.className = "status-pill ok";
        const ms = data.upstream?.latency_ms ?? 0;
        const mode = data.api_mode === "embedded" ? "Embedded" : "External";
        txt.textContent = `API OK • ${mode} (${ms} ms)`;
      } else {
        pill.className = "status-pill err";
        txt.textContent = "API недоступний";
      }
      $("#set-api-url").value = data?.api_url || "http://127.0.0.1:8000";
      $("#set-embedded").checked = data?.api_mode === "embedded";
      $("#set-embedded").disabled = !data?.embedded_available;
    } catch {
      pill.className = "status-pill err";
      txt.textContent = "Помилка зв'язку";
    }
    updateProviderBadge();
  }

  function updateProviderBadge() {
    const labels = {
      auto: "Provider: Auto",
      gemini: `Gemini (${state.llm.model || "gemini-4-hydrogen"})`,
      openai_compat: `Ollama/OpenAI (${state.llm.model || "local"})`,
      heuristic: "Heuristic (offline)",
    };
    $("#scanner-provider-badge").textContent = labels[state.llm.provider] || "Provider: Auto";
  }

  function switchView(name) {
    state.view = name;
    $$(".view").forEach((v) => {
      const active = v.id === `view-${name}`;
      v.classList.toggle("active", active);
      v.hidden = !active;
    });
    $$(".nav-item").forEach((btn) => {
      if (btn.dataset.view === name) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    const [title, subtitle] = VIEW_META[name] || ["Game Jam Studio", ""];
    $("#view-title").textContent = title;
    $("#view-subtitle").textContent = subtitle;
    $("#sidebar").classList.remove("open");

    if (name === "catalog") loadCatalog();
    if (name === "jams") loadJams();
    if (name === "teams") loadJams().then(loadTeams);
    if (name === "submit") loadJams();
    if (name === "jury") loadJams().then(loadJurySubmissions);
    if (name === "leaderboard") loadJams().then(loadLeaderboardAndAnalytics);
    if (name === "history") { loadHistory(); loadActivity(); }
  }

  // ── 1. AI Scanner ────────────────────────────────────────────────
  function setScanMode(mode) {
    state.scanMode = mode;
    $$("[data-scan-mode]").forEach((b) => b.classList.toggle("active", b.dataset.scanMode === mode));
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
    cb.textContent = `Впевненість: ${pct}%`;
    cb.className = `badge ${pct >= 75 ? "badge-ok" : pct >= 55 ? "badge-warn" : "badge-danger"}`;

    const warnBox = $("#scan-warnings");
    if (res.warnings && res.warnings.length) {
      warnBox.hidden = false;
      warnBox.innerHTML = res.warnings.map((w) => `• ${esc(w)}`).join("<br>");
    } else {
      warnBox.hidden = true;
    }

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
      ? res.recommended_genres.map((g) => `<span class="badge badge-pink">${esc(g)}</span>`).join("")
      : `<span class="muted">Не виявлено</span>`;

    $("#res-engines").innerHTML = (res.engines_mentioned || []).length
      ? res.engines_mentioned.map((e) => `<span class="badge badge-info">${esc(e)}</span>`).join("")
      : `<span class="muted">Не згадано</span>`;

    const sumParts = [];
    if (res.description) sumParts.push(`<strong>Опис:</strong> ${esc(res.description)}`);
    if (res.rules_summary) sumParts.push(`<strong>Правила:</strong> ${esc(res.rules_summary)}`);
    if (res.prize_info) sumParts.push(`<strong>Призи:</strong> ${esc(res.prize_info)}`);
    const sumBox = $("#res-summary-box");
    if (sumParts.length) { sumBox.hidden = false; sumBox.innerHTML = sumParts.join("<br>"); }
    else sumBox.hidden = true;

    const projWrap = $("#res-projects-wrap");
    const projList = $("#res-projects-list");
    if (res.detected_projects && res.detected_projects.length) {
      projWrap.hidden = false;
      projList.innerHTML = res.detected_projects
        .map(
          (p, i) => `
          <label class="proj-row">
            <span style="display:flex;align-items:center;gap:8px;min-width:0;">
              <input type="checkbox" class="proj-check" data-idx="${i}" checked style="width:auto;" />
              <span><strong>${esc(p.title)}</strong> <span class="muted">(${esc(p.team_name)} • ${esc(p.engine)})</span></span>
            </span>
            <span class="badge">${esc((p.genres || []).join(", ") || "—")}</span>
          </label>`
        )
        .join("");
    } else {
      projWrap.hidden = true;
      projList.innerHTML = "";
    }
  }

  async function handleScanSubmit(ev) {
    ev.preventDefault();
    const btn = $("#btn-run-scan");
    btn.disabled = true;
    btn.textContent = "⏳ Аналіз...";

    try {
      if (state.scanMode === "batch") {
        const urls = $("#scan-batch-input").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        if (!urls.length) { toast("Додайте хоча б одну URL-адресу.", "warn"); return; }
        const { ok, data, status } = await api("/api/gui/scan/batch", {
          method: "POST",
          body: JSON.stringify({ urls, llm: state.llm }),
        });
        if (!ok) { toast(formatApiError(data, status), "err"); return; }
        $("#scan-empty").hidden = true;
        $("#import-form").hidden = true;
        const wrap = $("#batch-results-wrap");
        wrap.hidden = false;
        wrap.innerHTML = `<h3>Результати пакетного сканування (${data.total})</h3>` +
          data.results.map((r) => r.ok
            ? `<div class="proj-row" style="margin-bottom:6px;">
                <span><strong>${esc(r.result.title)}</strong> <span class="muted">${esc(r.url)}</span></span>
                <button type="button" class="btn btn-sm btn-secondary batch-open" data-scan="${esc(r.result.scan_id)}">Відкрити</button>
               </div>`
            : `<div class="alert alert-danger" style="margin-bottom:6px;"><strong>${esc(r.url)}</strong>: ${esc(r.error)}</div>`
          ).join("");
        wrap.querySelectorAll(".batch-open").forEach((b) => {
          b.addEventListener("click", () => {
            const match = data.results.find((x) => x.ok && x.result.scan_id === b.dataset.scan);
            if (match) renderScanResult(match.result);
          });
        });
        toast(`Пакет завершено: ${data.results.filter((x) => x.ok).length}/${data.total} успішно.`, "ok");
        return;
      }

      const payload = { llm: state.llm };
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
      toast(`Сканування завершено (${data.provider_used}).`, "ok");
    } finally {
      btn.disabled = false;
      btn.textContent = "✦ Просканувати через ШІ";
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
    toast(`Імпортовано джем «${data.jam.title}» (${data.jam.id})${count ? ` + ${count} проєктів` : ""}!`, "ok");
    if (data.project_errors?.length) {
      toast(`Попередження: ${data.project_errors.length} проєктів не імпортувались.`, "warn");
    }
    await loadJams();
  }

  // ── 2. Catalog ───────────────────────────────────────────────────
  function renderGenreChips() {
    const catWrap = $("#cat-genre-chips");
    catWrap.innerHTML = [`<button type="button" class="chip pink ${state.catGenre === "" ? "active" : ""}" data-g="">Усі жанри</button>`]
      .concat(VALID_GENRES.map((g) => `<button type="button" class="chip pink ${state.catGenre === g ? "active" : ""}" data-g="${esc(g)}">${esc(g)}</button>`))
      .join("");
    catWrap.querySelectorAll(".chip").forEach((c) => {
      c.addEventListener("click", () => {
        state.catGenre = c.dataset.g;
        renderGenreChips();
        loadCatalog();
      });
    });

    const subWrap = $("#sub-genre-chips");
    subWrap.innerHTML = VALID_GENRES.map(
      (g) => `<button type="button" class="chip pink ${state.subGenres.includes(g) ? "active" : ""}" data-sg="${esc(g)}">${esc(g)}</button>`
    ).join("");
    subWrap.querySelectorAll(".chip").forEach((c) => {
      c.addEventListener("click", () => {
        const g = c.dataset.sg;
        if (state.subGenres.includes(g)) state.subGenres = state.subGenres.filter((x) => x !== g);
        else if (state.subGenres.length < 3) state.subGenres.push(g);
        else toast("Можна обрати не більше 3 жанрів (REQ-F-011).", "warn");
        renderGenreChips();
        saveDraft();
      });
    });
  }

  async function loadCatalog() {
    const params = new URLSearchParams({ page: "1", page_size: "50" });
    if (state.catGenre) params.set("genre", state.catGenre);
    const eng = $("#cat-engine").value;
    if (eng) params.set("engine", eng);
    const { ok, data, status } = await upstream("GET", `catalog/projects?${params.toString()}`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    const q = $("#cat-search").value.trim().toLowerCase();
    const items = (Array.isArray(data) ? data : []).filter((p) =>
      !q || (p.title || p.project_name || "").toLowerCase().includes(q) || (p.team_id || "").toLowerCase().includes(q)
    );
    $("#cat-count").textContent = `${items.length} проєктів`;
    const grid = $("#cat-grid");
    if (!items.length) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p>Проєктів не знайдено. Натисніть «+ Демо-дані» зліва або імпортуйте джем через AI-сканер.</p></div>`;
      return;
    }
    grid.innerHTML = items.map((p) => {
      const genres = (p.genres || []).map((g) => `<span class="badge badge-pink">${esc(g)}</span>`).join(" ");
      return `
        <article class="item-card">
          <div class="item-card-top">
            <h3>${esc(p.title || p.project_name)}</h3>
            <span class="badge badge-info">${esc(p.engine)}</span>
          </div>
          <div class="item-meta">ID: <code>${esc(p.id || p.submission_id)}</code> • Team: <code>${esc(p.team_id)}</code></div>
          <div class="chip-row">${genres || '<span class="muted">Без жанрів</span>'}</div>
          <div class="row-actions between" style="margin-top:auto;">
            <span class="muted">${p.build_size_mb ? `${p.build_size_mb} МБ` : ""}</span>
            ${p.build_url ? `<a class="btn btn-sm btn-outline" href="${esc(p.build_url)}" target="_blank" rel="noopener">Білд ↗</a>` : ""}
          </div>
        </article>`;
    }).join("");
  }

  // ── 3. Jams ──────────────────────────────────────────────────────
  function populateJamSelects() {
    const html = state.jams.length
      ? state.jams.map((j) => `<option value="${esc(j.id)}">${esc(j.title)} (${esc(j.status)})</option>`).join("")
      : `<option value="">— Немає джемів —</option>`;
    ["#teams-jam-select", "#sub-jam-select", "#jury-jam-select", "#lb-jam-select"].forEach((sel) => {
      const el = $(sel);
      const prev = el.value;
      el.innerHTML = html;
      if (prev && state.jams.some((j) => j.id === prev)) el.value = prev;
    });
  }

  function statusBadge(st) {
    const map = { Active: "badge-ok", "Under Review": "badge-warn", Completed: "badge-info" };
    return `<span class="badge ${map[st] || ""}">${esc(st)}</span>`;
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
      list.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p>Немає зареєстрованих джемів. Створіть вручну, імпортуйте через AI-сканер або додайте демо-дані.</p></div>`;
      return;
    }
    list.innerHTML = state.jams.map((j) => `
      <article class="item-card">
        <div class="item-card-top">
          <div>
            <h3>${esc(j.title)}</h3>
            <div class="item-meta">Тема: <strong>${esc(j.theme)}</strong> • ID: <code>${esc(j.id)}</code></div>
          </div>
          ${statusBadge(j.status)}
        </div>
        <div class="item-meta">
          Start: <code>${esc(j.start_time)}</code><br/>
          Sub deadline: <code>${esc(j.submission_deadline)}</code><br/>
          Review deadline: <code>${esc(j.review_deadline)}</code>
        </div>
        <div class="row-actions">
          ${["Active", "Under Review", "Completed"].map((st) =>
            `<button type="button" class="btn btn-sm ${j.status === st ? "btn-primary" : "btn-outline"} jam-status-btn" data-id="${esc(j.id)}" data-st="${esc(st)}">→ ${esc(st)}</button>`
          ).join("")}
        </div>
      </article>`).join("");

    list.querySelectorAll(".jam-status-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const { ok: uok, data: ud, status: ust } = await upstream("PATCH", `jams/${b.dataset.id}/status`, { status: b.dataset.st });
        if (!uok) { toast(formatApiError(ud, ust), "err"); return; }
        toast(`Статус джему змінено на ${b.dataset.st}.`, "ok");
        await loadJams();
      });
    });
  }

  // ── 4. Teams ─────────────────────────────────────────────────────
  async function loadTeams() {
    const jid = $("#teams-jam-select").value;
    const list = $("#teams-list");
    if (!jid) { list.innerHTML = `<div class="empty-state">Створіть або оберіть джем.</div>`; return; }
    const { ok, data, status } = await upstream("GET", `jams/${jid}/teams`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    if (!data.length) { list.innerHTML = `<div class="empty-state">У цьому джемі ще немає команд.</div>`; return; }
    list.innerHTML = data.map((t) => {
      const members = (t.members || []).map((m) => `
        <div class="proj-row">
          <span><strong>${esc(m.name || m.username || m.user_id)}</strong> <span class="muted">(${esc(m.specialization)} • <code>${esc(m.user_id)}</code>)</span></span>
          <button type="button" class="btn btn-sm btn-danger rm-member" data-tid="${esc(t.id)}" data-uid="${esc(m.user_id)}">✕</button>
        </div>`).join("");
      return `
        <div class="item-card">
          <div class="item-card-top">
            <h3>${esc(t.name)}</h3>
            <span class="badge badge-info">Invite: ${esc(t.invite_code || "—")}</span>
          </div>
          <div class="item-meta">Team ID: <code>${esc(t.id)}</code> • Captain: <code>${esc(t.captain_id)}</code></div>
          <div class="stack-gap">${members}</div>
          <div class="row-actions">
            <button type="button" class="btn btn-sm btn-outline use-team-btn" data-tid="${esc(t.id)}" data-inv="${esc(t.invite_code || "")}">Підставити в форми</button>
          </div>
        </div>`;
    }).join("");

    list.querySelectorAll(".use-team-btn").forEach((b) => {
      b.addEventListener("click", () => {
        $("#mem-team-id").value = b.dataset.tid;
        $("#mem-invite").value = b.dataset.inv;
        $("#sub-team-id").value = b.dataset.tid;
        toast(`Команду ${b.dataset.tid} підставлено у форми.`, "info");
      });
    });
    list.querySelectorAll(".rm-member").forEach((b) => {
      b.addEventListener("click", async () => {
        const { ok: dok, data: dd, status: ds } = await upstream("DELETE", `teams/${b.dataset.tid}/members/${b.dataset.uid}`);
        if (!dok) { toast(formatApiError(dd, ds), "err"); return; }
        toast(`Учасника ${b.dataset.uid} виключено.`, "ok");
        loadTeams();
      });
    });
  }

  // ── 5. Submission & SHA-256 ──────────────────────────────────────
  function saveDraft() {
    const draft = {
      team_id: $("#sub-team-id").value,
      title: $("#sub-title").value,
      engine: $("#sub-engine").value,
      git_url: $("#sub-git-url").value,
      commit_hash: $("#sub-commit").value,
      sha256_checksum: $("#sub-sha").value,
      build_url: $("#sub-build-url").value,
      build_size_mb: $("#sub-size").value,
      genres: state.subGenres,
    };
    localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
    $("#draft-status").textContent = `Чернетка збережена ${new Date().toLocaleTimeString()}`;
  }

  function loadDraft() {
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return;
      const d = JSON.parse(raw);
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
    const pct = Math.min(100, Math.round((val / 500) * 100));
    const fill = $("#size-meter-fill");
    fill.style.width = `${pct}%`;
    fill.classList.toggle("over", val > 500);
  }

  async function computeSha256(buf) {
    const digest = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(digest)).map((b) => b.toString(16).padStart(2, "0")).join("");
  }

  // ── 6. Jury / RBAC ───────────────────────────────────────────────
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
    $("#eval-avg-preview").textContent = `${avg.toFixed(2)} / 5.00`;
  }

  async function loadJurySubmissions() {
    const jid = $("#jury-jam-select").value;
    const alertBox = $("#jury-rbac-alert");
    const list = $("#jury-subs-list");
    alertBox.hidden = true;
    if (!jid) { list.innerHTML = `<div class="empty-state">Оберіть джем.</div>`; return; }

    const { ok, data, status } = await upstream("GET", `jams/${jid}/submissions`);
    if (!ok) {
      if (status === 403) {
        alertBox.hidden = false;
        alertBox.innerHTML = `<strong>HTTP 403 Forbidden (RBAC):</strong> ${esc(formatApiError(data, status))}<br><span class="muted">Перемкніть роль на <code>Judge</code> або <code>Organizer</code> у верхньому меню.</span>`;
        list.innerHTML = "";
        return;
      }
      toast(formatApiError(data, status), "err");
      return;
    }
    if (!data.length) { list.innerHTML = `<div class="empty-state">У цьому джемі ще немає сабмішнів.</div>`; return; }
    list.innerHTML = data.map((s) => `
      <div class="item-card jury-sub-card" data-sid="${esc(s.id)}">
        <div class="item-card-top">
          <h3>${esc(s.title || s.project_name)}</h3>
          ${s.is_late ? `<span class="badge badge-warn">Late +${s.late_minutes}хв</span>` : `<span class="badge badge-ok">On time</span>`}
        </div>
        <div class="item-meta">${esc(s.engine)} • <code>${esc(s.id)}</code></div>
        <div class="chip-row">${(s.genres || []).map((g) => `<span class="badge badge-pink">${esc(g)}</span>`).join("")}</div>
        <div class="row-actions">
          <button type="button" class="btn btn-sm btn-primary select-eval-btn" data-sid="${esc(s.id)}">Оцінити</button>
          <button type="button" class="btn btn-sm btn-outline view-evals-btn" data-sid="${esc(s.id)}">Переглянути оцінки</button>
        </div>
      </div>`).join("");

    list.querySelectorAll(".select-eval-btn").forEach((b) => {
      b.addEventListener("click", () => { $("#eval-sub-id").value = b.dataset.sid; });
    });
    list.querySelectorAll(".view-evals-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const res = await upstream("GET", `submissions/${b.dataset.sid}/evaluations`);
        const box = $("#eval-existing-list");
        if (!res.ok) {
          box.innerHTML = `<div class="alert alert-danger">${esc(formatApiError(res.data, res.status))}</div>`;
          return;
        }
        box.innerHTML = res.data.length
          ? res.data.map((e) => `<div class="proj-row"><span><strong>${esc(e.judge_id)}</strong>: ${esc(e.comment || "Без коментаря")}</span><span class="badge badge-ok">${Number(e.average_score || 0).toFixed(2)} ★</span></div>`).join("")
          : `<div class="muted">Оцінок ще немає.</div>`;
      });
    });
  }

  // ── 7. Leaderboard & SVG Charts ──────────────────────────────────
  function renderBarChart(container, rows, labelKey, color) {
    if (!rows || !rows.length) {
      container.innerHTML = `<div class="empty-state">Немає даних для побудови діаграми.</div>`;
      return;
    }
    const maxCount = Math.max(...rows.map((r) => r.count), 1);
    const h = Math.max(120, rows.length * 36 + 16);
    const bars = rows.map((r, i) => {
      const y = 12 + i * 36;
      const bw = Math.max(6, Math.round((r.count / maxCount) * 240));
      return `
        <text x="108" y="${y + 15}" text-anchor="end" fill="currentColor" font-size="12" font-weight="600">${esc(r[labelKey])}</text>
        <rect x="118" y="${y}" width="240" height="22" rx="5" fill="var(--surface-3)"/>
        <rect x="118" y="${y}" width="${bw}" height="22" rx="5" fill="${color}"/>
        <text x="366" y="${y + 15}" fill="var(--muted)" font-size="11.5" font-family="Consolas, monospace">${r.count} (${r.percentage}%)</text>`;
    }).join("");
    container.innerHTML = `<svg viewBox="0 0 460 ${h}" width="100%" role="img" aria-label="Стовпчикова діаграма">${bars}</svg>`;
  }

  async function loadLeaderboardAndAnalytics() {
    const jid = $("#lb-jam-select").value;
    const [engRes, genRes] = await Promise.all([
      upstream("GET", "analytics/engines"),
      upstream("GET", "analytics/genres"),
    ]);
    renderBarChart($("#chart-engines"), engRes.ok ? engRes.data : [], "engine", "var(--primary)");
    renderBarChart($("#chart-genres"), genRes.ok ? genRes.data : [], "genre", "var(--pink)");

    const tbody = $("#lb-tbody");
    const kpis = $("#lb-kpis");
    if (!jid) { tbody.innerHTML = `<tr><td colspan="8" class="muted">Оберіть джем.</td></tr>`; kpis.innerHTML = ""; return; }

    const { ok, data, status } = await upstream("GET", `jams/${jid}/leaderboard`);
    if (!ok) { toast(formatApiError(data, status), "err"); return; }
    const rows = Array.isArray(data) ? data : [];
    const avgFinal = rows.length ? (rows.reduce((a, r) => a + r.final_score, 0) / rows.length).toFixed(2) : "0.00";
    const lateCount = rows.filter((r) => (r.penalty_points || 0) > 0).length;
    kpis.innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Проєктів</div><div class="kpi-val">${rows.length}</div></div>
      <div class="kpi-card"><div class="kpi-label">Середній бал</div><div class="kpi-val">${avgFinal}</div></div>
      <div class="kpi-card"><div class="kpi-label">Із штрафом (Late)</div><div class="kpi-val">${lateCount}</div></div>
      <div class="kpi-card"><div class="kpi-label">Лідер</div><div class="kpi-val" style="font-size:15px;">${esc(rows[0]?.title || "—")}</div></div>`;

    tbody.innerHTML = rows.length
      ? rows.map((r) => `
          <tr>
            <td><strong>${r.rank}</strong></td>
            <td><strong>${esc(r.title || r.project_name)}</strong></td>
            <td><code>${esc(r.team_id)}</code></td>
            <td>${Number(r.gameplay_score).toFixed(2)}</td>
            <td>${Number(r.theme_score).toFixed(2)}</td>
            <td>${Number(r.raw_score).toFixed(2)}</td>
            <td>${Number(r.penalty_points).toFixed(2)}</td>
            <td><strong>${Number(r.final_score).toFixed(2)}</strong></td>
          </tr>`).join("")
      : `<tr><td colspan="8" class="muted">Ще немає поданих робіт у цьому джемі.</td></tr>`;
  }

  // ── 8. History & Activity ────────────────────────────────────────
  async function loadHistory() {
    const { ok, data } = await api("/api/gui/history");
    const tbody = $("#history-tbody");
    if (!ok || !data.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted">Історія сканувань порожня.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.map((s) => `
      <tr>
        <td><strong>${esc(s.title)}</strong><br/><span class="muted">${esc(s.source_url)}</span></td>
        <td><span class="badge">${esc(s.provider_used)}</span></td>
        <td>${Math.round(s.confidence_score * 100)}%</td>
        <td>${s.imported_jam_id ? `<span class="badge badge-ok">→ ${esc(s.imported_jam_id)}</span>` : `<span class="badge">Draft</span>`}</td>
        <td>
          <div class="row-actions">
            <button type="button" class="btn btn-sm btn-outline open-hist" data-id="${esc(s.scan_id)}">Відкрити</button>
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
    if (!ok || !data.length) { box.innerHTML = `<div class="muted">Ще не було запитів.</div>`; return; }
    box.innerHTML = data.map((a) => {
      const cls = a.status_code >= 400 ? "badge-danger" : a.status_code >= 300 ? "badge-warn" : "badge-ok";
      return `
        <div class="act-row">
          <span class="badge">${esc(a.method)}</span>
          <span class="act-path" title="${esc(a.path)}">${esc(a.path)}</span>
          <span class="badge ${cls}">${a.status_code}</span>
          <span class="muted">${a.latency_ms} ms</span>
        </div>`;
    }).join("");
  }

  // ── Bindings ─────────────────────────────────────────────────────
  function init() {
    renderGenreChips();
    renderCriteria();
    loadDraft();

    $$(".nav-item").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#btn-menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));

    $("#role-select").addEventListener("change", (e) => {
      state.role = e.target.value;
      toast(`Активна роль: ${state.role}`, "info");
      if (state.view === "jury") loadJurySubmissions();
    });

    $("#btn-theme").addEventListener("click", () => {
      const html = document.documentElement;
      html.dataset.theme = html.dataset.theme === "dark" ? "light" : "dark";
    });

    // Settings dialog
    const settingsDlg = $("#settings-dialog");
    $("#btn-open-settings").addEventListener("click", () => settingsDlg.showModal());
    $("#btn-close-settings").addEventListener("click", () => settingsDlg.close());
    $("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      state.llm = {
        provider: $("#set-llm-provider").value,
        model: $("#set-llm-model").value.trim() || "gemini-4-hydrogen",
        base_url: $("#set-llm-base").value.trim() || "http://127.0.0.1:11434/v1",
        api_key: $("#set-llm-key").value.trim() || "",
      };
      await api("/api/gui/settings/connection", {
        method: "POST",
        body: JSON.stringify({
          api_url: $("#set-api-url").value.trim(),
          use_embedded: $("#set-embedded").checked,
        }),
      });
      settingsDlg.close();
      await refreshStatus();
      toast("Налаштування збережено.", "ok");
    });

    // New jam dialog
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
      toast(`Джем «${data.title}» створено.`, "ok");
      loadJams();
    });

    // Scanner bindings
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
      toast("Тестовий HTML джему підставлено — натисніть «Просканувати через ШІ».", "info");
    });

    // Demo Seed
    $("#btn-demo-seed").addEventListener("click", async () => {
      const btn = $("#btn-demo-seed");
      btn.disabled = true;
      const { ok, data, status } = await api("/api/gui/demo-seed", { method: "POST" });
      btn.disabled = false;
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      toast(`Створено демо-джем «${data.jam.title}» (${data.submissions_created} робіт)!`, "ok");
      await loadJams();
      if (state.view === "catalog") loadCatalog();
      if (state.view === "leaderboard") loadLeaderboardAndAnalytics();
    });

    // Catalog filters
    $("#cat-refresh").addEventListener("click", loadCatalog);
    $("#cat-engine").addEventListener("change", loadCatalog);
    $("#cat-search").addEventListener("input", loadCatalog);
    $("#jams-status-filter").addEventListener("change", loadJams);

    // Teams
    $("#teams-jam-select").addEventListener("change", loadTeams);
    $("#create-team-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const jid = $("#teams-jam-select").value;
      if (!jid) return toast("Оберіть джем.", "warn");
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
      toast(`Команду «${data.name}» зареєстровано (${data.id}).`, "ok");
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
      toast("Учасника додано до команди.", "ok");
      loadTeams();
    });

    // Submit & SHA-256
    $("#submit-project-form").addEventListener("input", () => { updateSizeMeter(); saveDraft(); });
    $("#btn-clear-draft").addEventListener("click", () => {
      localStorage.removeItem(DRAFT_KEY);
      $("#submit-project-form").reset();
      state.subGenres = [];
      renderGenreChips();
      updateSizeMeter();
      toast("Чернетку очищено.", "info");
    });
    $("#btn-gen-sha").addEventListener("click", async () => {
      const file = $("#hash-file-input").files[0];
      let buf;
      if (file) buf = await file.arrayBuffer();
      else buf = new TextEncoder().encode($("#hash-text-input").value || "gamejam-release-v1");
      const hex = await computeSha256(buf);
      $("#hash-output").textContent = hex;
      $("#sub-sha").value = hex;
      $("#ver-sha").value = hex;
      saveDraft();
      toast("SHA-256 обчислено та підставлено у форму.", "ok");
    });
    $("#submit-project-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const jid = $("#sub-jam-select").value;
      if (!jid) return toast("Оберіть джем.", "warn");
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
      const late = data.is_late ? ` (Soft Deadline: +${data.late_minutes} хв, штраф ${data.penalty_points})` : "";
      toast(`Сабмішн «${data.title}» подано (${data.id})${late}!`, "ok");
    });
    $("#verify-hash-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const sid = $("#ver-sub-id").value.trim();
      const { ok, data, status } = await upstream("POST", `submissions/${sid}/verify-hash`, {
        provided_sha256: $("#ver-sha").value.trim(),
      });
      const box = $("#verify-result");
      box.hidden = false;
      if (!ok) { box.className = "alert alert-danger"; box.textContent = formatApiError(data, status); return; }
      box.className = `alert ${data.is_valid ? "alert-ok" : "alert-danger"}`;
      box.textContent = data.is_valid ? "✓ Хеш SHA-256 збігається — цілісність білда підтверджено." : "✕ УВАГА: хеш не збігається!";
    });

    // Jury
    $("#jury-jam-select").addEventListener("change", loadJurySubmissions);
    $("#jury-refresh").addEventListener("click", loadJurySubmissions);
    $("#eval-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const sid = $("#eval-sub-id").value.trim();
      if (!sid) return toast("Оберіть проєкт зі списку ліворуч.", "warn");
      const { ok, data, status } = await upstream("POST", `submissions/${sid}/evaluations`, {
        judge_id: $("#eval-judge-id").value.trim(),
        ...state.evalScores,
        originality_score: state.evalScores.theme_score,
        feedback_comment: $("#eval-comment").value.trim(),
      });
      if (!ok) { toast(formatApiError(data, status), "err"); return; }
      toast(`Оцінку збережено (avg: ${Number(data.average_score || 0).toFixed(2)}).`, "ok");
      $("#eval-comment").value = "";
    });

    // Leaderboard & History
    $("#lb-jam-select").addEventListener("change", loadLeaderboardAndAnalytics);
    $("#lb-refresh").addEventListener("click", loadLeaderboardAndAnalytics);
    $("#lb-export-csv").addEventListener("click", () => {
      const jid = $("#lb-jam-select").value;
      if (jid) window.location.href = `/api/gui/export/leaderboard/${encodeURIComponent(jid)}`;
    });
    $("#hist-export-csv").addEventListener("click", () => { window.location.href = "/api/gui/export/history"; });
    $("#act-refresh").addEventListener("click", loadActivity);

    // ARIA sync for :user-invalid (modern-web-guidance)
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
    loadJams();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
