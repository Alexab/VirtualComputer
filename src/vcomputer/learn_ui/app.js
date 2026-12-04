"use strict";

const token = document.querySelector('meta[name="vc-token"]').content;
const $ = (id) => document.getElementById(id);
const state = { track: "junior", units: [], active: null, timer: null, progress: null, hints: [], hintsUsed: 0,
  routeLoading: false,
  view: "learn", inspectorRunId: null, inspectorLastFrame: -1, inspectorFrame: null,
  inspectorSnapshots: [], inspectorAuto: true, selectedCell: null, portfolio: [],
  codeHash: null, codeDirty: false, codeLoading: false, codeConflict: false, inputHistory: [],
  activityScreen: null, activityLastTick: null, activityElapsedMs: 0, activityQueue: Promise.resolve(), offline: false,
  activityRunContext: null };

function setCalmMode(enabled) {
  document.body.classList.toggle("calm-mode", enabled);
  $("calm-mode").checked = enabled;
  try { localStorage.setItem("vcomputer-calm-mode", enabled ? "true" : "false"); } catch (_) { /* сохраняем настройку только если хранилище доступно */ }
}

try { setCalmMode(localStorage.getItem("vcomputer-calm-mode") === "true"); }
catch (_) { setCalmMode(false); }

function markServiceOffline() {
  if (state.offline) return;
  state.offline = true;
  if (state.timer) window.clearTimeout(state.timer);
  state.timer = null;
  const panel = $("service-offline");
  panel.hidden = false;
  for (const element of document.body.children) {
    if (element !== panel) element.inert = true;
  }
  $("service-offline-heading").focus();
}

async function localFetch(path, options) {
  if (state.offline) throw new Error("Учебный помощник остановлен.");
  try { return await fetch(path, options); }
  catch (error) {
    markServiceOffline();
    throw error;
  }
}

async function request(path, method = "GET", body = undefined) {
  const headers = { "X-VC-Token": token };
  const options = { method, headers, cache: "no-store" };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await localFetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Ошибка ${response.status}`);
  return data;
}

async function requestBlob(path, body) {
  const response = await localFetch(path, { method: "POST", cache: "no-store",
    headers: { "X-VC-Token": token, "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!response.ok) {
    let message = `Ошибка ${response.status}`;
    try { message = (await response.json()).error || message; } catch (_) { /* файл ошибки может быть текстом */ }
    throw new Error(message);
  }
  return response.blob();
}

function showFeedback(message, kind = "") {
  const box = $("feedback");
  box.textContent = message || "";
  box.className = `feedback ${kind}`;
}

function showError(message) {
  if (state.offline) return;
  const box = $("global-error");
  box.textContent = message;
  box.hidden = false;
  window.setTimeout(() => { box.hidden = true; }, 7000);
}

function renderUnits() {
  const nav = $("units");
  nav.replaceChildren();
  const completed = state.units.filter((unit) => unit.completed).length;
  $("progress-count").textContent = `${completed} / ${state.units.length} · ${state.progress ? state.progress.mastered.length : 0} подтверждено`;
  let lastCategory = null;
  const categories = { python: "Основы Python", hardware: "Основной курс", project: "Самостоятельный проект", lab: "Лабораторные работы" };
  state.units.forEach((unit, index) => {
    if (unit.category !== lastCategory) {
      const heading = document.createElement("h3");
      heading.className = "unit-section-title";
      heading.textContent = categories[unit.category] || "Учебные блоки";
      nav.append(heading);
      lastCategory = unit.category;
    }
    const button = document.createElement("button");
    button.className = `unit-button${unit.completed ? " done" : ""}${unit.mastered ? " mastered" : ""}`;
    button.type = "button";
    button.disabled = state.codeLoading || state.routeLoading;
    button.setAttribute("aria-current", unit.id === state.active ? "step" : "false");
    const number = document.createElement("span");
    number.className = "unit-number";
    number.textContent = String(index + 1);
    const title = document.createElement("span");
    title.className = "unit-title";
    title.textContent = unit.title;
    const check = document.createElement("span");
    check.className = "unit-check";
    check.textContent = unit.mastered ? "★" : unit.completed ? "✓" : "";
    button.append(number, title, check);
    button.addEventListener("click", () => loadUnit(unit.id));
    nav.append(button);
  });
}

function setActiveTab(view) {
  state.view = view;
  $("learn-tab").classList.toggle("selected", view === "learn");
  $("learn-tab").setAttribute("aria-pressed", String(view === "learn"));
  $("portfolio-tab").classList.toggle("selected", view === "portfolio");
  $("portfolio-tab").setAttribute("aria-pressed", String(view === "portfolio"));
}

function renderProgress() {
  if (!state.progress) return;
  $("workspace-path").textContent = state.progress.workspace_path || "Путь к папке недоступен.";
  const practiced = new Set(state.progress.practiced_skills || []);
  const mastered = new Set(state.progress.mastered_skills || []);
  const skills = new Map();
  state.units.forEach((unit) => (unit.skills || []).forEach((skill) => skills.set(skill, true)));
  const skillList = $("skills");
  skillList.replaceChildren();
  [...skills.keys()].forEach((skill) => {
    const row = document.createElement("div");
    row.className = "skill-item";
    row.dataset.practiced = practiced.has(skill);
    const label = document.createElement("strong");
    label.textContent = state.progress.skill_names[skill] || skill;
    const status = document.createElement("span");
    status.textContent = mastered.has(skill) ? "Подтверждён" : practiced.has(skill) ? "В практике" : "Впереди";
    row.append(label, status);
    skillList.append(row);
  });
  const earned = new Set(state.progress.achievements || []);
  const catalog = state.progress.achievement_catalog || [];
  $("achievement-count").textContent = `${earned.size} / ${catalog.length}`;
  const achievementList = $("achievements");
  achievementList.replaceChildren();
  catalog.forEach((item) => {
    const card = document.createElement("div");
    card.className = `achievement${earned.has(item.id) ? " earned" : ""}`;
    const title = document.createElement("span");
    title.className = "achievement-title";
    title.textContent = `${earned.has(item.id) ? "✓ " : "○ "}${item.title}`;
    const about = document.createElement("span");
    about.className = "achievement-about";
    about.textContent = item.about;
    card.append(title, about);
    achievementList.append(card);
  });
  const eventCount = state.progress.activity_event_count || 0;
  const summary = state.progress.activity_summary || {};
  $("activity-enabled").checked = Boolean(state.progress.activity_enabled);
  $("activity-export").disabled = eventCount === 0;
  $("activity-feedback").textContent = `Событий в локальном журнале: ${eventCount}. Экспорт выполняется только по нажатию.`;
  $("activity-summary").textContent = eventCount === 0
    ? "Сводка появится после включения локальной статистики."
    : `В сохранённой части журнала: уроки открыты ${summary.lesson_openings || 0} раз, портфолио — ${summary.portfolio_openings || 0}; активно ${formatActivityTime(summary.active_seconds || 0)}; подсказки — ${summary.hints || 0}; проверки — ${summary.checks_passed || 0} пройдены / ${summary.checks_failed || 0} не пройдены; запусков с ошибкой — ${summary.launch_errors || 0}; первые правки — ${summary.first_edits || 0}${summary.first_edit_delay_average_seconds === null || summary.first_edit_delay_average_seconds === undefined ? "" : `, в среднем через ${formatActivityTime(Math.round(summary.first_edit_delay_average_seconds))}`}; достижения — ${summary.achievements || 0}.`;
}

function formatActivityTime(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return minutes ? `${minutes} мин ${remainder} с` : `${remainder} с`;
}

function sendActivity(action, fields, keepalive = false) {
  if (state.offline || !state.progress || !state.progress.activity_enabled) return Promise.resolve(false);
  state.activityQueue = state.activityQueue.catch(() => false).then(() => localFetch("/api/activity", {
    method: "POST", cache: "no-store", keepalive,
    headers: { "X-VC-Token": token, "Content-Type": "application/json" },
    body: JSON.stringify({ action, ...fields }),
  })).then((response) => response.ok ? response.json() : false).then((result) => {
    if (result && state.progress && Number.isInteger(result.event_count)) {
      state.progress.activity_event_count = result.event_count;
    }
    if (result?.summary && state.progress) state.progress.activity_summary = result.summary;
    if (result?.recorded && state.progress) {
      $("activity-export").disabled = false;
      renderProgress();
    }
    if (result && state.progress) {
      $("activity-export").disabled = (state.progress.activity_event_count || 0) === 0;
      $("activity-feedback").textContent = `Событий в локальном журнале: ${state.progress.activity_event_count || 0}. Экспорт выполняется только по нажатию.`;
    }
    return result;
  }).catch(() => false);
  return state.activityQueue;
}

function accrueVisibleTime() {
  if (!state.progress?.activity_enabled || !state.activityScreen || state.activityLastTick === null || document.hidden) return;
  const now = performance.now();
  state.activityElapsedMs += Math.max(0, now - state.activityLastTick);
  state.activityLastTick = now;
}

function flushActivityTime(keepalive = false) {
  accrueVisibleTime();
  if (!state.activityScreen || !state.progress?.activity_enabled) return Promise.resolve(false);
  const seconds = Math.min(120, Math.floor(state.activityElapsedMs / 1000));
  if (seconds < 1) return Promise.resolve(false);
  state.activityElapsedMs -= seconds * 1000;
  return sendActivity("active_time", { ...state.activityScreen, seconds }, keepalive);
}

function trackActivityScreen(screen, unitId = null, force = false) {
  const next = { screen, unit_id: unitId, track: state.track };
  const key = JSON.stringify(next);
  if (!force && state.activityScreen && JSON.stringify(state.activityScreen) === key) return;
  flushActivityTime();
  state.activityElapsedMs = 0;
  state.activityScreen = next;
  state.activityLastTick = document.hidden ? null : performance.now();
  sendActivity("screen_opened", next);
}

window.setInterval(() => { flushActivityTime(); }, 15000);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    flushActivityTime();
    state.activityLastTick = null;
  } else {
    state.activityLastTick = state.activityScreen ? performance.now() : null;
  }
});
window.addEventListener("pagehide", () => { flushActivityTime(true); });

function renderHints() {
  const panel = $("hint-panel");
  const list = $("hint-list");
  list.replaceChildren();
  panel.hidden = state.hints.length === 0;
  state.hints.slice(0, state.hintsUsed).forEach((hint, index) => {
    const item = document.createElement("div");
    item.className = "hint";
    const label = document.createElement("span");
    label.className = "hint-label";
    label.textContent = `Подсказка ${index + 1}`;
    const text = document.createElement("span");
    text.textContent = hint;
    item.append(label, text);
    list.append(item);
  });
  $("hint-button").hidden = state.hintsUsed >= state.hints.length;
  $("hint-button").textContent = `Показать подсказку ${state.hintsUsed + 1}`;
}

async function loadRoute({ focusTitle = true, managedLoading = false } = {}) {
  if (!managedLoading) setRouteLoading(true);
  try {
    const data = await request(`/api/catalog?track=${encodeURIComponent(state.track)}`);
    state.units = data.units;
    renderUnits();
    renderProgress();
    if (state.active && !state.units.some((unit) => unit.id === state.active)) state.active = null;
    if (state.active) await loadUnit(state.active, { focusTitle });
    else if (state.units.length) await loadUnit(state.units[0].id, { focusTitle });
  } finally {
    if (!managedLoading) setRouteLoading(false);
  }
}

async function loadUnit(id, { focusTitle = true } = {}) {
  try {
    if (state.codeDirty && id !== state.active) {
      const saved = await saveCode();
      if (!saved) return;
    }
    state.active = id;
    setCodeLoading(true);
    $("save-state").textContent = "Загружаю урок…";
    const unit = await request(`/api/unit?id=${encodeURIComponent(id)}&track=${encodeURIComponent(state.track)}`);
    setActiveTab("learn");
    trackActivityScreen("lesson", unit.id, true);
    $("portfolio").hidden = true;
    $("welcome").hidden = false;
    $("lesson").hidden = true;
    $("welcome").hidden = true;
    $("lesson").hidden = false;
    const categories = { python: "ОСНОВЫ PYTHON", hardware: "ВИРТУАЛЬНЫЙ КОМПЬЮТЕР", project: "САМОСТОЯТЕЛЬНЫЙ ПРОЕКТ", lab: "УГЛУБЛЁННАЯ ЛАБОРАТОРНАЯ" };
    $("category").textContent = categories[unit.category] || "ВИРТУАЛЬНЫЙ КОМПЬЮТЕР";
    $("title").textContent = unit.title;
    $("duration").textContent = `${unit.duration_minutes} мин`;
    $("objective").textContent = `Цель: ${unit.objective}`;
    $("track-intro").textContent = unit.intro;
    $("first-step").textContent = unit.first_step || unit.intro || "Измени main.py и запусти программу.";
    const isTransfer = unit.check_level === "transfer";
    $("check-prompt-label").textContent = isTransfer ? "НОВАЯ ЗАДАЧА · ПОДТВЕРЖДЕНИЕ НАВЫКА" : "";
    $("check-prompt-label").hidden = !isTransfer || !unit.check_prompt;
    $("check-prompt-text").textContent = unit.check_prompt || "";
    $("check-prompt").hidden = !unit.check_prompt;
    $("check-changed").hidden = !unit.changed_after_check;
    state.hints = unit.hints || [];
    state.hintsUsed = Math.min(unit.hints_used || 0, state.hints.length);
    renderHints();
    $("content").innerHTML = unit.content_html;
    if (isTransfer) {
      const assignment = Array.from($("content").querySelectorAll("h1, h2, h3, h4, h5, h6"))
        .find((heading) => heading.textContent.trim().toLocaleLowerCase() === "задание");
      if (assignment) {
        let current = assignment;
        while (current) {
          const next = current.nextElementSibling;
          current.remove();
          if (next && /^H[1-6]$/.test(next.tagName)) break;
          current = next;
        }
      }
    }
    $("check").hidden = !unit.task;
    $("check").textContent = unit.check_level === "transfer" ? "Проверить новый вариант" : "Проверить задание";
    state.projectScript = unit.project ? unit.project.script : null;
    $("portfolio-add").dataset.title = unit.title;
    $("portfolio-add").dataset.description = unit.objective;
    $("portfolio-add").dataset.skills = (unit.skills || []).join(", ");
    $("project-path").textContent = unit.project ? unit.project.path : "Проект создастся при первом действии";
    showFeedback(unit.result_location || "Сохрани код и нажми «Запустить». Графические программы откроют окно компьютера; print() появится в выводе ниже.");
    $("output").classList.remove("visible");
    $("diagnostics-more").hidden = true;
    $("diagnostics-more").open = false;
    $("conflict-panel").hidden = true;
    $("program-input-form").hidden = true;
    await loadCode({ managedLoading: true });
    renderUnits();
    if (focusTitle) $("title").focus({ preventScroll: true });
  } catch (error) { showError(error.message); }
  finally { setCodeLoading(false); }
}

function renderLineNumbers() {
  const count = $("code-editor").value.split("\n").length;
  $("line-numbers-content").textContent = Array.from({ length: count }, (_, index) => index + 1).join("\n");
  syncLineNumbers();
}

function syncLineNumbers() {
  $("line-numbers-content").style.transform = `translateY(-${$("code-editor").scrollTop}px)`;
}

async function loadCode({ managedLoading = false } = {}) {
  if (!managedLoading) {
    setCodeLoading(true);
    $("save-state").textContent = "Загружаю файл…";
  }
  try {
    const data = await request(`/api/code?id=${encodeURIComponent(state.active)}&track=${encodeURIComponent(state.track)}`);
    $("code-editor").value = data.content;
    $("project-path").textContent = data.script;
    state.projectScript = data.script;
    state.codeHash = data.sha256;
    state.codeDirty = false;
    state.codeConflict = false;
    $("save-code").disabled = true;
    $("save-state").textContent = "Сохранено";
    $("save-state").classList.remove("dirty");
    $("conflict-panel").hidden = true;
    renderLineNumbers();
  } finally {
    if (!managedLoading) setCodeLoading(false);
  }
}

async function saveCode() {
  if (!state.codeDirty) {
    if (state.codeHash && state.active) {
      const current = await request(`/api/code?id=${encodeURIComponent(state.active)}&track=${encodeURIComponent(state.track)}`);
      if (current.sha256 !== state.codeHash) {
        $("code-editor").value = current.content;
        state.codeHash = current.sha256;
        state.projectScript = current.script;
        $("project-path").textContent = current.script;
        renderLineNumbers();
        showFeedback("Файл изменился во внешнем редакторе. Загружена актуальная версия.", "success");
      }
    }
    return true;
  }
  if (state.codeConflict) return false;
  const response = await localFetch("/api/code/save", { method: "POST", cache: "no-store",
    headers: { "X-VC-Token": token, "Content-Type": "application/json" },
    body: JSON.stringify({ id: state.active, track: state.track, content: $("code-editor").value,
      expected_sha256: state.codeHash }) });
  const data = await response.json();
  if (response.status === 409) {
    state.codeConflict = true;
    $("conflict-panel").hidden = false;
    $("save-state").textContent = "Конфликт: файл изменился во внешнем редакторе";
    showFeedback("Изменения не сохранены. Выбери версию файла или начни новую попытку.", "error");
    return false;
  }
  if (!response.ok) throw new Error(data.error || `Ошибка ${response.status}`);
  state.codeHash = data.sha256;
  state.codeDirty = false;
  state.codeConflict = false;
  $("save-code").disabled = true;
  $("save-state").textContent = "Сохранено";
  $("save-state").classList.remove("dirty");
  $("conflict-panel").hidden = true;
  return true;
}

function markCodeDirty() {
  if (state.codeLoading) return;
  state.codeDirty = true;
  $("save-code").disabled = false;
  $("save-state").textContent = "Есть несохранённые изменения";
  $("save-state").classList.add("dirty");
  renderLineNumbers();
}

function setCodeLoading(loading) {
  state.codeLoading = loading;
  $("code-editor").disabled = loading;
  $("track").disabled = loading || state.routeLoading;
  $("save-code").disabled = loading || !state.codeDirty;
  for (const id of ["open", "run", "check", "fresh", "portfolio-add", "reload-code", "save-as-attempt"]) {
    const button = $(id);
    if (button) button.disabled = loading || state.routeLoading || (id === "check" && button.hidden);
  }
  document.querySelectorAll(".unit-button").forEach((button) => {
    button.disabled = loading || state.routeLoading;
  });
}

function setRouteLoading(loading) {
  state.routeLoading = loading;
  $("track").disabled = loading || state.codeLoading;
  $("units").setAttribute("aria-busy", String(loading));
  for (const id of ["open", "run", "check", "fresh", "portfolio-add", "reload-code", "save-as-attempt"]) {
    const button = $(id);
    if (button) button.disabled = loading || state.codeLoading || (id === "check" && button.hidden);
  }
  document.querySelectorAll(".unit-button").forEach((button) => {
    button.disabled = loading || state.codeLoading;
  });
}

async function ensureProject() {
  if (!state.active) throw new Error("Сначала выбери учебный блок.");
  const result = await request("/api/workspace", "POST", { id: state.active, track: state.track });
  $("project-path").textContent = result.path;
  state.projectScript = result.script;
  return result;
}

async function openCode() {
  try {
    if (!await saveCode()) return;
    await ensureProject();
    await request("/api/open", "POST", { id: state.active, track: state.track });
    showFeedback("Файл main.py открыт в редакторе.", "success");
  } catch (error) { showFeedback(error.message, "error"); }
}

function escapeText(value) { return String(value || ""); }

function decodeBase64(value) {
  const raw = atob(value || "");
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

function rgbFor(index, palette, mode) {
  if (mode === 2) {
    return [Math.round(((index >> 5) & 7) * 255 / 7), Math.round(((index >> 2) & 7) * 255 / 7), (index & 3) * 85];
  }
  const offset = index * 3;
  return [palette[offset] || 0, palette[offset + 1] || 0, palette[offset + 2] || 0];
}

function colorText(rgb) { return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`; }

function renderInspector() {
  const panel = $("inspector");
  const select = $("snapshot-select");
  const snapshots = state.inspectorSnapshots;
  panel.hidden = snapshots.length === 0;
  if (!snapshots.length) return;
  const snap = snapshots.find((item) => item.frame === state.inspectorFrame) || snapshots[snapshots.length - 1];
  state.inspectorFrame = snap.frame;
  select.replaceChildren();
  snapshots.forEach((item) => {
    const option = document.createElement("option");
    option.value = String(item.frame);
    option.textContent = `Кадр ${item.frame} · стр. ${item.show_page}`;
    option.selected = item.frame === snap.frame;
    select.append(option);
  });
  const pixels = decodeBase64(snap.pixels);
  const palette = decodeBase64(snap.palette);
  const canvas = $("screen-canvas");
  const context = canvas.getContext("2d", { alpha: false });
  canvas.width = snap.mode === 0 ? snap.width : Math.ceil(snap.width / snap.scale);
  canvas.height = snap.height === 0 ? 1 : (snap.mode === 0 ? snap.height : Math.ceil(snap.height / snap.scale));
  context.fillStyle = "#101820";
  context.fillRect(0, 0, canvas.width, canvas.height);
  if (snap.mode === 0) {
    const cols = snap.columns || Math.floor(snap.width / 8);
    const rows = snap.rows || Math.floor(snap.height / snap.font_height);
    const fontH = snap.font_height || 8;
    context.font = `${fontH}px monospace`;
    context.textBaseline = "top";
    for (let row = 0; row < rows; row += 1) {
      for (let col = 0; col < cols; col += 1) {
        const offset = (row * cols + col) * 4;
        if (offset + 3 >= pixels.length) continue;
        const code = pixels[offset] | (pixels[offset + 1] << 8);
        context.fillStyle = colorText(rgbFor(pixels[offset + 3], palette, 1));
        context.fillRect(col * 8, row * fontH, 8, fontH);
        context.fillStyle = colorText(rgbFor(pixels[offset + 2], palette, 1));
        context.fillText(String.fromCodePoint(code || 32), col * 8, row * fontH);
      }
    }
  } else {
    const image = context.createImageData(canvas.width, canvas.height);
    for (let i = 0; i < canvas.width * canvas.height; i += 1) {
      const rgb = rgbFor(pixels[i] || 0, palette, snap.mode);
      image.data[i * 4] = rgb[0];
      image.data[i * 4 + 1] = rgb[1];
      image.data[i * 4 + 2] = rgb[2];
      image.data[i * 4 + 3] = 255;
    }
    context.putImageData(image, 0, 0);
  }
  if (state.selectedCell) {
    const { x, y } = state.selectedCell;
    const rectW = snap.mode === 0 ? 8 : 1;
    const rectH = snap.mode === 0 ? snap.font_height : 1;
    context.strokeStyle = "#ffffff";
    context.lineWidth = 1;
    context.strokeRect(x - (snap.mode === 0 ? x % 8 : 0), y - (snap.mode === 0 ? y % rectH : 0), rectW, rectH);
  }
  $("inspector-note").textContent = snap.scale > 1
    ? `Кадр ${snap.frame}. Для крупного экрана показан каждый ${snap.scale}-й пиксель; адрес ниже соответствует выбранной точке выборки.`
    : `Кадр ${snap.frame}. Снимки берутся примерно каждые шесть кадров; пошаговое выполнение Python остаётся задачей внешнего отладчика.`;
  renderInspectorReadout(snap, pixels, palette);
}

function renderInspectorReadout(snap, pixels, palette) {
  const swatches = $("palette-swatches");
  swatches.replaceChildren();
  swatches.hidden = snap.mode === 2;
  if (snap.mode !== 2) {
    const fragment = document.createDocumentFragment();
    for (let index = 0; index < 256; index += 1) {
      const rgb = rgbFor(index, palette, 1);
      const button = document.createElement("button");
      button.type = "button";
      button.style.backgroundColor = colorText(rgb);
      button.title = `Цвет ${index}: RGB ${rgb.join(", ")}; адрес PALETTE + ${index * 3}`;
      button.setAttribute("aria-label", button.title);
      button.addEventListener("click", () => {
        const address = 0x100 + index * 3;
        $("pixel-info").textContent = `Цвет палитры ${index}: RGB ${rgb.join(", ")}; байты ${rgb.join(" ")}; ` +
          `адрес PALETTE + ${index} × 3 = 0x${address.toString(16).toUpperCase()}.`;
      });
      fragment.append(button);
    }
    swatches.append(fragment);
  }
  const keys = decodeBase64(snap.keys);
  const sound = decodeBase64(snap.sound);
  const held = [];
  keys.forEach((pressed, code) => { if (pressed) held.push(code); });
  const frequency = sound[0] | (sound[1] << 8);
  const duration = sound[6] | (sound[7] << 8);
  $("register-info").textContent = `режим ${["текст", "палитровый", "RGB 3:3:2"][snap.mode] || snap.mode}; ` +
    `видимая страница ${snap.show_page}; мышь (${snap.mouse.x}, ${snap.mouse.y}), кнопки ${snap.mouse.buttons}, ` +
    `внутри экрана: ${snap.mouse.inside ? "да" : "нет"}; нажаты коды клавиш: ${held.slice(0, 12).join(", ") || "нет"}; ` +
    `звук канала 0: ${frequency} Гц, форма ${sound[3]}, ${duration} мс.`;
  const index = state.inspectorSnapshots.findIndex((item) => item.frame === snap.frame);
  const previous = index > 0 ? state.inspectorSnapshots[index - 1] : null;
  if (previous && previous.mode === snap.mode && previous.width === snap.width && previous.height === snap.height) {
    const before = decodeBase64(previous.pixels);
    let changed = 0;
    for (let i = 0; i < Math.min(before.length, pixels.length); i += 1) if (before[i] !== pixels[i]) changed += 1;
    $("difference-info").textContent = `Изменилось видимых байтов относительно кадра ${previous.frame}: ${changed}.`;
  } else {
    $("difference-info").textContent = "Для сравнения выбери кадр после первого снимка.";
  }
}

function describeCellAt(cx, cy) {
  const snap = state.inspectorSnapshots.find((item) => item.frame === state.inspectorFrame);
  if (!snap) return;
  const canvas = $("screen-canvas");
  cx = Math.max(0, Math.min(canvas.width - 1, Math.floor(cx)));
  cy = Math.max(0, Math.min(canvas.height - 1, Math.floor(cy)));
  const pixels = decodeBase64(snap.pixels);
  const palette = decodeBase64(snap.palette);
  if (snap.mode === 0) {
    const col = Math.floor(cx / 8);
    const row = Math.floor(cy / snap.font_height);
    const offset = (row * snap.columns + col) * 4;
    const code = pixels[offset] | (pixels[offset + 1] << 8);
    const address = snap.page_base + offset;
    state.selectedCell = { x: col * 8, y: row * snap.font_height };
    $("pixel-info").textContent = `Клетка (${col}, ${row}), код ${code} (${String.fromCodePoint(code || 32)}), ` +
      `байты ${pixels[offset]} ${pixels[offset + 1]} ${pixels[offset + 2]} ${pixels[offset + 3]}; ` +
      `цвет текста ${pixels[offset + 2]}, фона ${pixels[offset + 3]}; адрес 0x${address.toString(16).toUpperCase()}.`;
  } else {
    const x = cx * snap.scale;
    const y = cy * snap.scale;
    const offset = cy * canvas.width + cx;
    const value = pixels[offset] || 0;
    const address = snap.page_base + y * snap.width + x;
    const rgb = rgbFor(value, palette, snap.mode);
    state.selectedCell = { x: cx, y: cy };
    $("pixel-info").textContent = `Пиксель (${x}, ${y}), байт ${value} (0x${value.toString(16).padStart(2, "0").toUpperCase()}), ` +
      `RGB ${rgb.join(", ")}; адрес VIDEO${snap.show_page} + ${y} × ${snap.width} + ${x} = 0x${address.toString(16).toUpperCase()}.`;
  }
  renderInspector();
}

function describeSelectedCell(event) {
  const canvas = $("screen-canvas");
  const bounds = canvas.getBoundingClientRect();
  const cx = (event.clientX - bounds.left) / bounds.width * canvas.width;
  const cy = (event.clientY - bounds.top) / bounds.height * canvas.height;
  describeCellAt(cx, cy);
}

function moveInspectorSelection(key) {
  const snap = state.inspectorSnapshots.find((item) => item.frame === state.inspectorFrame);
  if (!snap) return;
  const deltas = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  const delta = deltas[key];
  if (!delta) return;
  const canvas = $("screen-canvas");
  const selected = state.selectedCell || { x: 0, y: 0 };
  if (snap.mode === 0) {
    const fontH = snap.font_height || 8;
    const columns = snap.columns || Math.floor(canvas.width / 8);
    const rows = snap.rows || Math.floor(canvas.height / fontH);
    const col = Math.max(0, Math.min(columns - 1, Math.floor(selected.x / 8) + delta[0]));
    const row = Math.max(0, Math.min(rows - 1, Math.floor(selected.y / fontH) + delta[1]));
    describeCellAt(col * 8, row * fontH);
  } else {
    const x = Math.max(0, Math.min(canvas.width - 1, selected.x + delta[0]));
    const y = Math.max(0, Math.min(canvas.height - 1, selected.y + delta[1]));
    describeCellAt(x, y);
  }
}

async function loadInspector() {
  const suffix = state.inspectorLastFrame >= 0 ? `?after=${state.inspectorLastFrame}` : "?after=-1";
  const data = await request(`/api/inspector${suffix}`);
  let changed = false;
  if (data.script && state.projectScript && data.script.replaceAll("\\", "/").toLowerCase() !== state.projectScript.replaceAll("\\", "/").toLowerCase()) {
    $("inspector").hidden = true;
    return;
  }
  if (data.run_id !== state.inspectorRunId) {
    state.inspectorRunId = data.run_id;
    state.inspectorLastFrame = -1;
    state.inspectorFrame = null;
    state.inspectorSnapshots = [];
    state.inspectorAuto = true;
    changed = true;
  }
  if (data.snapshots && data.snapshots.length) {
    state.inspectorSnapshots = [...state.inspectorSnapshots, ...data.snapshots].slice(-12);
    state.inspectorLastFrame = Math.max(...state.inspectorSnapshots.map((snap) => snap.frame));
    if (state.inspectorAuto || !state.inspectorSnapshots.some((snap) => snap.frame === state.inspectorFrame)) {
      state.inspectorFrame = state.inspectorSnapshots[state.inspectorSnapshots.length - 1].frame;
    }
    changed = true;
  }
  if (changed) renderInspector();
}

async function pollRun() {
  try {
    const status = await request("/api/run/status");
    await loadInspector();
    $("output").classList.add("visible");
    const outputText = `${status.truncated ? "… начало вывода сокращено после 1 МиБ …\n" : ""}${escapeText(status.output)}${state.inputHistory.length ? `\n${state.inputHistory.join("\n")}` : ""}` || "Программа запущена. Графический результат появится в окне Virtual Computer; print() будет показан здесь.";
    $("output").querySelector("code").textContent = outputText;
    $("portfolio-run-output").classList.toggle("visible", state.view === "portfolio" || Boolean(status.output));
    $("portfolio-run-output").querySelector("code").textContent = outputText;
    $("stop").disabled = !status.running;
    $("portfolio-stop").disabled = !status.running;
    $("run").disabled = status.running;
    if (status.running) state.timer = window.setTimeout(pollRun, 400);
    else {
      $("program-input-form").hidden = true;
      if (state.activityRunContext) {
        const context = state.activityRunContext;
        state.activityRunContext = null;
        const outcome = status.stopped_by_user ? "stopped"
          : status.returncode === 0 && !status.error ? "success" : "error";
        sendActivity("run_result", { ...context, outcome });
      }
      if (state.timer) window.clearTimeout(state.timer);
      state.timer = null;
      const message = status.stopped_by_user ? "Программа остановлена."
        : status.returncode === 0 ? "Программа завершилась."
          : `Программа завершилась с кодом ${status.returncode}.`;
      const tone = status.stopped_by_user || status.returncode === 0 ? "success" : "error";
      if (state.view === "portfolio") setPortfolioMessage(message, tone);
      else showFeedback(message, tone);
    }
  } catch (error) { showFeedback(error.message, "error"); }
}

async function runCode() {
  try {
    if (!await saveCode()) return;
    await ensureProject();
    state.inputHistory = [];
    state.inspectorAuto = true;
    const result = await request("/api/run", "POST", { id: state.active, track: state.track,
      inspector: $("enable-inspector").checked });
    $("diagnostics-more").hidden = true;
    state.progress.activity_event_count = result.activity_event_count ?? state.progress.activity_event_count;
    if (state.progress.activity_enabled) {
      state.activityRunContext = { screen: "lesson", unit_id: state.active, track: state.track };
    }
    renderProgress();
    $("output").classList.add("visible");
    $("output").querySelector("code").textContent = `Запуск процесса ${result.pid}…`;
    showFeedback(`Запущен файл ${result.path}`);
    $("run").disabled = true;
    $("stop").disabled = false;
    $("program-input-form").hidden = false;
    pollRun();
  } catch (error) { showFeedback(error.message, "error"); }
}

async function stopCode() {
  try {
    const result = await request("/api/stop", "POST", {});
    showFeedback(result.stopped ? "Программа остановлена." : "Программа уже завершилась.");
    if (state.timer) window.clearTimeout(state.timer);
    state.timer = null;
    $("program-input-form").hidden = true;
    pollRun();
  } catch (error) { showFeedback(error.message, "error"); }
}

async function checkTask() {
  try {
    if (!await saveCode()) return;
    await ensureProject();
    showFeedback("Проверяю сохранённый файл…");
    const result = await request("/api/check", "POST", { id: state.active, track: state.track });
    await loadRouteKeepingUnit();
    $("diagnostics-more").hidden = true;
    state.progress = await request("/api/progress");
    renderUnits();
    renderProgress();
    showFeedback(result.message, result.passed ? "success" : "error");
    if (result.diagnostics && result.diagnostics.length) {
      renderDiagnostics(result);
    } else if (result.details) {
      $("output").classList.add("visible");
      $("output").querySelector("code").textContent = result.details;
    } else {
      $("output").classList.remove("visible");
    }
  } catch (error) { showFeedback(error.message, "error"); }
}

function renderDiagnostics(result) {
  const code = $("output").querySelector("code");
  const total = result.total_mismatches ?? result.diagnostics.length;
  const visible = result.diagnostics.slice(0, 8);
  const extra = result.diagnostics.slice(8);
  const format = (items) => {
    let group = null;
    const lines = [];
    items.forEach((item) => {
      const current = item.group || "Проверка";
      if (current !== group) { group = current; lines.push("", `${group}:`); }
      lines.push(`  • ${[item.location, item.expected && `ожидалось ${item.expected}`,
        item.actual && `получено ${item.actual}`, item.message].filter(Boolean).join(" — ")}`);
    });
    return lines.join("\n").trim();
  };
  code.textContent = `Найдено расхождений: ${total}.\n\n${format(visible)}`;
  $("diagnostics-more").hidden = !extra.length;
  $("diagnostics-more").open = false;
  $("diagnostics-extra").textContent = format(extra) +
    (total > result.diagnostics.length ? `\n\n… ещё ${total - result.diagnostics.length} расхождений не показано.` : "");
  $("output").classList.add("visible");
}

async function loadRouteKeepingUnit() {
  const active = state.active;
  await loadRoute();
  if (active && state.units.some((unit) => unit.id === active)) await loadUnit(active);
}

async function newAttempt() {
  try {
    if (state.codeDirty && !await saveCode()) return;
    const result = await request("/api/new-attempt", "POST", { id: state.active, track: state.track });
    $("project-path").textContent = result.path;
    state.projectScript = result.script;
    $("output").classList.remove("visible");
    await loadCode();
    showFeedback("Создана новая попытка. Предыдущая работа сохранена.", "success");
  } catch (error) { showFeedback(error.message, "error"); }
}

async function submitProgramInput(event) {
  event.preventDefault();
  try {
    const value = $("program-input").value;
    await request("/api/run/input", "POST", { value });
    state.inputHistory.push(`> ${value}`);
    $("program-input").value = "";
    $("program-input").focus();
  } catch (error) { showFeedback(error.message, "error"); }
}

async function showHint() {
  try {
    const result = await request("/api/hint", "POST", { id: state.active, track: state.track });
    state.hintsUsed = result.used;
    renderHints();
  } catch (error) { showFeedback(error.message, "error"); }
}

function setPortfolioMessage(message, kind = "") {
  const box = $("portfolio-feedback");
  box.textContent = message || "";
  box.className = `feedback ${kind}`;
}

function parseSkills(value) { return String(value || "").split(",").map((item) => item.trim()).filter(Boolean); }

async function loadPortfolio() {
  const data = await request("/api/portfolio");
  state.portfolio = data.projects || [];
  const list = $("portfolio-list");
  list.replaceChildren();
  if (!state.portfolio.length) {
    const empty = document.createElement("p");
    empty.className = "portfolio-empty";
    empty.textContent = "Пока нет сохранённых проектов. Создай новый или добавь работу из урока.";
    list.append(empty);
    return;
  }
  state.portfolio.forEach((project) => {
    const card = document.createElement("article");
    card.className = "portfolio-card";
    if (project.preview) {
      const image = document.createElement("img");
      image.src = `data:image/png;base64,${project.preview}`;
      image.alt = `Снимок проекта «${project.title}»`;
      card.append(image);
    }
    const body = document.createElement("div");
    body.className = "portfolio-card-body";
    const title = document.createElement("h3");
    title.textContent = project.title;
    const description = document.createElement("p");
    description.textContent = project.description || "Описание не добавлено.";
    const skills = document.createElement("p");
    skills.className = "project-skills";
    skills.textContent = `Навыки: ${(project.skills || []).join(", ") || "не указаны"}`;
    const path = document.createElement("p");
    path.textContent = `Файл запуска: ${project.path}\\${project.entry || "main.py"}`;
    const files = document.createElement("details");
    const filesSummary = document.createElement("summary");
    filesSummary.textContent = `Файлы для пакета (${project.file_count || 0})`;
    const fileList = document.createElement("ul");
    (project.files || []).forEach((name) => {
      const item = document.createElement("li");
      item.textContent = name;
      fileList.append(item);
    });
    files.append(filesSummary, fileList);
    body.append(title, description, skills, path, files);
    const form = document.createElement("form");
    form.className = "portfolio-edit";
    const titleInput = document.createElement("input");
    titleInput.value = project.title;
    titleInput.maxLength = 80;
    titleInput.setAttribute("aria-label", "Название проекта");
    const descInput = document.createElement("textarea");
    descInput.value = project.description || "";
    descInput.maxLength = 2000;
    descInput.rows = 2;
    descInput.setAttribute("aria-label", "Описание проекта");
    const skillsInput = document.createElement("input");
    skillsInput.value = (project.skills || []).join(", ");
    skillsInput.maxLength = 500;
    skillsInput.setAttribute("aria-label", "Навыки проекта через запятую");
    const save = document.createElement("button");
    save.type = "submit";
    save.className = "button quiet";
    save.textContent = "Сохранить описание";
    form.append(titleInput, descInput, skillsInput, save);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await request("/api/portfolio/update", "POST", { id: project.id, title: titleInput.value,
          description: descInput.value, skills: parseSkills(skillsInput.value) });
        setPortfolioMessage(`Описание проекта «${titleInput.value}» сохранено.`, "success");
        await loadPortfolio();
      } catch (error) { setPortfolioMessage(error.message, "error"); }
    });
    const actions = document.createElement("div");
    actions.className = "portfolio-card-actions";
    [["Открыть код", "open"], ["Запустить", "run"], ["Экспортировать .vcproject", "export"]].forEach(([label, action]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = action === "run" ? "button primary" : "button";
      button.textContent = label;
      button.addEventListener("click", () => runPortfolioAction(action, project));
      actions.append(button);
    });
    const previewInput = document.createElement("input");
    previewInput.type = "file";
    previewInput.accept = "image/png";
    previewInput.hidden = true;
    const previewLabel = document.createElement("label");
    previewLabel.className = "button";
    previewLabel.textContent = project.preview ? "Заменить снимок" : "Добавить снимок PNG";
    previewLabel.append(previewInput);
    previewInput.addEventListener("change", () => uploadPreview(project.id, previewInput.files[0]));
    actions.append(previewLabel);
    body.append(form, actions);
    card.append(body);
    list.append(card);
  });
}

async function loadSampleProjects() {
  const data = await request("/api/portfolio/samples");
  const list = $("sample-project-list");
  list.replaceChildren();
  (data.samples || []).forEach((sample) => {
    const card = document.createElement("article");
    card.className = "sample-project-card";
    const title = document.createElement("strong");
    title.textContent = sample.title;
    const description = document.createElement("p");
    description.textContent = sample.description;
    const skills = document.createElement("p");
    skills.textContent = `Навыки: ${(sample.skills || []).join(", ")}`;
    const button = document.createElement("button");
    button.className = "button quiet";
    button.type = "button";
    button.textContent = "Добавить в мои проекты";
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const imported = await request("/api/portfolio/sample", "POST", { id: sample.id });
        setPortfolioMessage(`Образец «${imported.title}» добавлен. Просмотри main.py перед запуском.`, "success");
        await loadPortfolio();
      } catch (error) {
        setPortfolioMessage(error.message, "error");
        button.disabled = false;
      }
    });
    card.append(title, description, skills, button);
    list.append(card);
  });
}

async function runPortfolioAction(action, project) {
  try {
    if (action === "open") {
      await request("/api/portfolio/open", "POST", { id: project.id });
      setPortfolioMessage(`Файл ${project.path}\\main.py открыт в редакторе.`, "success");
    } else if (action === "run") {
      state.inspectorAuto = true;
      const result = await request("/api/portfolio/run", "POST", { id: project.id,
        inspector: $("portfolio-inspector").checked });
      state.activityRunContext = state.progress?.activity_enabled
        ? { screen: "portfolio", unit_id: null, track: state.track } : null;
      setPortfolioMessage(`Запущен сохранённый файл ${result.path}.`, "success");
      $("portfolio-run-output").classList.add("visible");
      $("portfolio-run-output").querySelector("code").textContent = `Запуск процесса ${result.pid}…`;
      $("portfolio-stop").disabled = false;
      pollRun();
    } else {
      const blob = await requestBlob("/api/portfolio/export", { id: project.id });
      const href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = href;
      link.download = `${project.id.slice(0, 10)}.vcproject`;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(href);
      setPortfolioMessage(`Пакет проекта «${project.title}» подготовлен.`, "success");
    }
  } catch (error) { setPortfolioMessage(error.message, "error"); }
}

async function switchView(view) {
  setActiveTab(view);
  if (view === "portfolio") {
    trackActivityScreen("portfolio");
    $("welcome").hidden = true;
    $("lesson").hidden = true;
    $("portfolio").hidden = false;
    try { await Promise.all([loadPortfolio(), loadSampleProjects()]); }
    catch (error) { setPortfolioMessage(error.message, "error"); }
  } else {
    if (state.active) trackActivityScreen("lesson", state.active);
    $("portfolio").hidden = true;
    $("welcome").hidden = Boolean(state.active);
    $("lesson").hidden = !state.active;
  }
}

async function setActivityEnabled(enabled) {
  try {
    if (!enabled) await flushActivityTime();
    const result = await request("/api/activity/settings", "POST", { enabled });
    state.progress.activity_enabled = result.enabled;
    state.progress.activity_event_count = result.event_count;
    state.progress.activity_summary = result.summary;
    renderProgress();
    if (enabled) {
      const current = state.view === "portfolio" ? ["portfolio", null] : ["lesson", state.active];
      if (current[0] === "portfolio" || current[1]) trackActivityScreen(current[0], current[1], true);
      $("activity-feedback").textContent = "Учёт включён. Данные остаются в учебной папке и не отправляются автоматически.";
    } else {
      state.activityLastTick = null;
      $("activity-feedback").textContent = "Учёт выключен. Ранее записанные события сохранены локально.";
    }
  } catch (error) {
    $("activity-enabled").checked = Boolean(state.progress.activity_enabled);
    $("activity-feedback").textContent = error.message;
  }
}

async function exportActivity() {
  try {
    const data = await request("/api/activity/export");
    const blob = new Blob([JSON.stringify(data, null, 2), "\n"], { type: "application/json;charset=utf-8" });
    const href = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = href;
    link.download = "virtual-computer-pilot-activity.json";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(href), 1000);
    $("activity-feedback").textContent = "Обезличенный журнал сохранён. Передача файла выполняется тобой отдельно.";
  } catch (error) { $("activity-feedback").textContent = error.message; }
}

async function openWorkspaceFolder() {
  const button = $("open-workspace");
  button.disabled = true;
  try {
    const result = await request("/api/workspace/open", "POST", {});
    $("workspace-feedback").textContent = `Открыта папка: ${result.path}`;
  } catch (error) {
    $("workspace-feedback").textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function addActiveProjectToPortfolio() {
  try {
    await ensureProject();
    const result = await request("/api/portfolio/add", "POST", {
      id: state.active, track: state.track, title: $("portfolio-add").dataset.title,
      description: $("portfolio-add").dataset.description, skills: parseSkills($("portfolio-add").dataset.skills),
    });
    showFeedback(`«${result.title}» добавлен в портфолио.`, "success");
    if (state.view === "portfolio") await loadPortfolio();
  } catch (error) { showFeedback(error.message, "error"); }
}

async function importProjectFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".vcproject") || file.size > 15 * 1024 * 1024) {
    setPortfolioMessage("Выбери .vcproject размером не более 15 МиБ.", "error");
    return;
  }
  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(new Error("Не удалось прочитать выбранный пакет."));
      reader.readAsDataURL(file);
    });
    const imported = await request("/api/portfolio/import", "POST", { package: dataUrl.split(",", 2)[1] });
    setPortfolioMessage(`Проект «${imported.title}» импортирован в новую папку. Просмотри код перед запуском.`, "success");
    await loadPortfolio();
  } catch (error) { setPortfolioMessage(error.message, "error"); }
  finally { $("import-project-file").value = ""; }
}

async function uploadPreview(projectId, file) {
  if (!file) return;
  if (file.type !== "image/png" || file.size > 1024 * 1024) {
    setPortfolioMessage("Снимок должен быть PNG размером не более 1 МиБ.", "error");
    return;
  }
  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(new Error("Не удалось прочитать снимок."));
      reader.readAsDataURL(file);
    });
    await request("/api/portfolio/preview", "POST", { id: projectId, image: dataUrl.split(",", 2)[1] });
    setPortfolioMessage("Снимок PNG сохранён в проекте.", "success");
    await loadPortfolio();
  } catch (error) { setPortfolioMessage(error.message, "error"); }
}

$("track").addEventListener("change", async (event) => {
  const requestedTrack = event.target.value;
  setRouteLoading(true);
  try {
    if (state.codeDirty && !await saveCode()) {
      event.target.value = state.track;
      return;
    }
    state.track = requestedTrack;
    await request("/api/track", "POST", { track: state.track });
    state.active = null;
    await loadRoute({ managedLoading: true });
  } catch (error) { showError(error.message); }
  finally { setRouteLoading(false); }
});
$("calm-mode").addEventListener("change", (event) => setCalmMode(event.target.checked));
$("activity-enabled").addEventListener("change", (event) => setActivityEnabled(event.target.checked));
$("activity-export").addEventListener("click", exportActivity);
$("open-workspace").addEventListener("click", openWorkspaceFolder);
$("open").addEventListener("click", openCode);
$("save-code").addEventListener("click", () => saveCode().catch((error) => showFeedback(error.message, "error")));
$("code-editor").addEventListener("input", markCodeDirty);
$("code-editor").addEventListener("scroll", syncLineNumbers);
$("code-editor").addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    saveCode().catch((error) => showFeedback(error.message, "error"));
  } else if (event.key === "Tab") {
    event.preventDefault();
    const editor = event.currentTarget;
    const start = editor.selectionStart;
    const end = editor.selectionEnd;
    editor.setRangeText("    ", start, end, "end");
    markCodeDirty();
  }
});
$("program-input-form").addEventListener("submit", submitProgramInput);
$("reload-code").addEventListener("click", () => loadCode().catch((error) => showFeedback(error.message, "error")));
$("save-as-attempt").addEventListener("click", async () => {
  try {
    const draft = $("code-editor").value;
    const result = await request("/api/new-attempt", "POST", { id: state.active, track: state.track });
    await loadCode();
    $("code-editor").value = draft;
    markCodeDirty();
    if (!await saveCode()) return;
    $("project-path").textContent = result.path;
    showFeedback("Текст сохранён в новой попытке; исходный файл оставлен без изменений.", "success");
  } catch (error) { showFeedback(error.message, "error"); }
});
$("run").addEventListener("click", runCode);
$("stop").addEventListener("click", stopCode);
$("check").addEventListener("click", checkTask);
$("fresh").addEventListener("click", newAttempt);
$("hint-button").addEventListener("click", showHint);
$("snapshot-select").addEventListener("change", (event) => {
  state.inspectorFrame = Number(event.target.value);
  state.inspectorAuto = false;
  renderInspector();
});
$("screen-canvas").addEventListener("click", describeSelectedCell);
$("screen-canvas").addEventListener("keydown", (event) => {
  if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
    event.preventDefault();
    moveInspectorSelection(event.key);
  }
});
$("enable-inspector").addEventListener("change", (event) => { $("portfolio-inspector").checked = event.target.checked; });
$("portfolio-inspector").addEventListener("change", (event) => { $("enable-inspector").checked = event.target.checked; });
$("learn-tab").addEventListener("click", () => switchView("learn"));
$("portfolio-tab").addEventListener("click", () => switchView("portfolio"));
$("portfolio-add").addEventListener("click", addActiveProjectToPortfolio);
$("portfolio-refresh").addEventListener("click", () => loadPortfolio().catch((error) => setPortfolioMessage(error.message, "error")));
$("portfolio-stop").addEventListener("click", async () => {
  try {
    const result = await request("/api/stop", "POST", {});
    setPortfolioMessage(result.stopped ? "Программа остановлена." : "Программа уже завершилась.");
    pollRun();
  } catch (error) { setPortfolioMessage(error.message, "error"); }
});
$("create-project-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const result = await request("/api/portfolio/create", "POST", {
      title: $("new-project-title").value,
      description: $("new-project-description").value,
      skills: parseSkills($("new-project-skills").value),
    });
    $("create-project-form").reset();
    setPortfolioMessage(`Создан проект «${result.title}» в папке ${result.path}.`, "success");
    await loadPortfolio();
  } catch (error) { setPortfolioMessage(error.message, "error"); }
});
$("import-project-file").addEventListener("change", (event) => importProjectFile(event.target.files[0]));
window.addEventListener("beforeunload", (event) => {
  if (state.codeDirty) { event.preventDefault(); event.returnValue = ""; }
});

(async () => {
  try {
    const progress = await request("/api/progress");
    state.progress = progress;
    state.track = progress.track;
    $("track").value = state.track;
    state.active = progress.current_unit || null;
    await loadRoute({ focusTitle: false });
    await loadInspector();
    const run = await request("/api/run/status");
    if (run.running || run.returncode !== null) pollRun();
  } catch (error) { showError(error.message); }
})();
