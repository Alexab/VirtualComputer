import { $ } from "./js/dom.js";
import {
  initActivityLifecycle,
  request,
  setProgressRenderHook,
  state,
  trackActivityScreen,
} from "./js/api.js";
import { initTheme } from "./js/theme.js";
import { buildLessonToc, renderHints, renderProgress, renderUnits } from "./js/catalog.js";
import { bindEditorEvents, loadCode, saveCode, setCodeLoading, setRouteLoading } from "./js/editor.js";
import { bindInspectorEvents, loadInspector } from "./js/inspector.js";
import {
  bindPortfolioEvents,
  loadPortfolio,
  loadSampleProjects,
  setPortfolioHooks,
  setPortfolioMessage,
} from "./js/portfolio.js";
import { renderQuiz } from "./js/quiz.js";
import { renderErrorTip, showError, showFeedback } from "./js/results.js";
import {
  bindServiceEvents,
  checkTask,
  ensureProject,
  pollRun,
  runCode,
  setServiceHooks,
} from "./js/service.js";

// Совместимость со скриптом браузерной дымовой проверки (localhost-only)
window.request = request;

function setActiveTab(view) {
  state.view = view;
  $("learn-tab").classList.toggle("selected", view === "learn");
  $("learn-tab").setAttribute("aria-pressed", String(view === "learn"));
  $("portfolio-tab").classList.toggle("selected", view === "portfolio");
  $("portfolio-tab").setAttribute("aria-pressed", String(view === "portfolio"));
}

function updateHash(hash) {
  if (window.location.hash !== hash) {
    window.history.pushState(null, "", hash);
  }
}

function parseHash() {
  const hash = window.location.hash || "";
  if (hash === "#/portfolio") return { view: "portfolio", unitId: null };
  const match = hash.match(/^#\/unit\/([A-Za-z0-9_-]+)$/);
  if (match) return { view: "learn", unitId: match[1] };
  return { view: "learn", unitId: null };
}

async function loadUnit(id, { focusTitle = true, skipHashUpdate = false } = {}) {
  try {
    if (state.codeDirty && id !== state.active) {
      const saved = await saveCode();
      if (!saved) return;
    }
    state.active = id;
    if (!skipHashUpdate) updateHash(`#/unit/${encodeURIComponent(id)}`);
    setCodeLoading(true);
    $("save-state").textContent = "Загружаю урок…";
    const unit = await request(`/api/unit?id=${encodeURIComponent(id)}&track=${encodeURIComponent(state.track)}`);
    setActiveTab("learn");
    trackActivityScreen("lesson", unit.id, true);
    $("portfolio").hidden = true;
    $("welcome").hidden = true;
    $("lesson").hidden = false;
    const categories = {
      python: "ОСНОВЫ PYTHON",
      hardware: "ВИРТУАЛЬНЫЙ КОМПЬЮТЕР",
      project: "САМОСТОЯТЕЛЬНЫЙ ПРОЕКТ",
      lab: "УГЛУБЛЁННАЯ ЛАБОРАТОРНАЯ",
    };
    $("category").textContent = categories[unit.category] || "ВИРТУАЛЬНЫЙ КОМПЬЮТЕР";
    $("title").textContent = unit.title;
    $("duration").textContent = `${unit.duration_minutes} мин`;
    $("objective").textContent = `Цель: ${unit.objective}`;
    $("track-intro").textContent = unit.intro;
    $("first-step").textContent = unit.first_step || unit.intro || "Измените main.py и запустите программу.";
    const isTransfer = unit.check_level === "transfer";
    $("check-prompt-label").textContent = isTransfer ? "НОВАЯ ЗАДАЧА · ПОДТВЕРЖДЕНИЕ НАВЫКА" : "";
    $("check-prompt-label").hidden = !isTransfer || !unit.check_prompt;
    $("check-prompt-text").textContent = unit.check_prompt || "";
    $("check-prompt").hidden = !unit.check_prompt;
    $("check-changed").hidden = !unit.changed_after_check;
    const nextBanner = $("next-lesson-banner");
    if (nextBanner) nextBanner.hidden = true;
    state.hints = unit.hints || [];
    state.hintsUsed = Math.min(unit.hints_used || 0, state.hints.length);
    renderHints();
    $("content").innerHTML = unit.content_html;
    if (isTransfer) {
      const assignment = Array.from($("content").querySelectorAll("h1, h2, h3, h4, h5, h6"))
        .find((heading) => ["задание", "задания"].includes(heading.textContent.trim().toLocaleLowerCase()));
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
    buildLessonToc();
    renderQuiz(unit.quiz || [], unit.id);
    $("check").hidden = !unit.task;
    $("check").textContent = unit.check_level === "transfer" ? "Проверить новый вариант" : "Проверить задание";
    state.projectScript = unit.project ? unit.project.script : null;
    $("portfolio-add").dataset.title = unit.title;
    $("portfolio-add").dataset.description = unit.objective;
    $("portfolio-add").dataset.skills = (unit.skills || []).join(", ");
    $("project-path").textContent = unit.project ? unit.project.path : "Проект создастся при первом действии";
    showFeedback(unit.result_location || "Сохраните код и нажмите «Запустить». Графические программы откроют окно компьютера; print() появится в выводе ниже.");
    renderErrorTip("");
    $("output").classList.remove("visible");
    $("diagnostics-more").hidden = true;
    $("diagnostics-more").open = false;
    $("conflict-panel").hidden = true;
    $("program-input-form").hidden = true;
    await loadCode({ managedLoading: true });
    renderUnits(loadUnit);
    if (focusTitle) $("title").focus({ preventScroll: true });
  } catch (error) {
    showError(error.message, state.offline);
  } finally {
    setCodeLoading(false);
  }
}

async function loadRoute({ focusTitle = true, managedLoading = false, showWelcomeIfEmpty = false } = {}) {
  if (!managedLoading) setRouteLoading(true);
  try {
    const data = await request(`/api/catalog?track=${encodeURIComponent(state.track)}`);
    state.units = data.units;
    renderUnits(loadUnit);
    renderProgress();
    if (state.active && !state.units.some((unit) => unit.id === state.active)) state.active = null;
    if (state.active) {
      await loadUnit(state.active, { focusTitle });
    } else if (showWelcomeIfEmpty) {
      $("portfolio").hidden = true;
      $("lesson").hidden = true;
      $("welcome").hidden = false;
    } else if (state.units.length) {
      await loadUnit(state.units[0].id, { focusTitle });
    }
  } finally {
    if (!managedLoading) setRouteLoading(false);
  }
}

async function switchView(view, { skipHashUpdate = false } = {}) {
  setActiveTab(view);
  if (view === "portfolio") {
    if (!skipHashUpdate) updateHash("#/portfolio");
    trackActivityScreen("portfolio");
    $("welcome").hidden = true;
    $("lesson").hidden = true;
    $("portfolio").hidden = false;
    try {
      await Promise.all([loadPortfolio(), loadSampleProjects()]);
    } catch (error) {
      setPortfolioMessage(error.message, "error");
    }
  } else {
    if (state.active) {
      if (!skipHashUpdate) updateHash(`#/unit/${encodeURIComponent(state.active)}`);
      trackActivityScreen("lesson", state.active);
    }
    $("portfolio").hidden = true;
    $("welcome").hidden = Boolean(state.active);
    $("lesson").hidden = !state.active;
  }
}

function bindAppEvents() {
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
      await loadRoute({ managedLoading: true, focusTitle: true });
    } catch (error) {
      showError(error.message, state.offline);
    } finally {
      setRouteLoading(false);
    }
  });
  $("learn-tab").addEventListener("click", () => switchView("learn"));
  $("portfolio-tab").addEventListener("click", () => switchView("portfolio"));
  const startBtn = $("welcome-start");
  if (startBtn) {
    startBtn.addEventListener("click", () => {
      if (state.units.length) loadUnit(state.units[0].id);
    });
  }
  document.querySelectorAll(".mobile-jump-bar a").forEach((link) => {
    link.addEventListener("click", (event) => {
      const targetId = link.getAttribute("href")?.slice(1);
      const target = targetId ? $(targetId) : null;
      if (target) {
        event.preventDefault();
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });
  window.addEventListener("hashchange", () => {
    const route = parseHash();
    if (route.view === "portfolio") {
      switchView("portfolio", { skipHashUpdate: true });
    } else if (route.unitId && route.unitId !== state.active && state.units.some((u) => u.id === route.unitId)) {
      loadUnit(route.unitId, { focusTitle: true, skipHashUpdate: true });
    }
  });
  window.addEventListener("beforeunload", (event) => {
    if (state.codeDirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}

initTheme();
initActivityLifecycle();
setProgressRenderHook(renderProgress);
setServiceHooks({ loadUnit });
setPortfolioHooks({ pollRun, ensureProject });
bindEditorEvents({ onRun: runCode, onCheck: checkTask });
bindInspectorEvents();
bindPortfolioEvents();
bindServiceEvents();
bindAppEvents();

(async () => {
  try {
    const progress = await request("/api/progress");
    state.progress = progress;
    state.instanceId = progress.instance_id || null;
    state.track = progress.track;
    $("track").value = state.track;
    const hashRoute = parseHash();
    const isFirstVisit = !progress.current_unit && !(progress.completed && progress.completed.length) && !hashRoute.unitId && hashRoute.view !== "portfolio";
    state.active = hashRoute.unitId || progress.current_unit || null;
    await loadRoute({ focusTitle: false, showWelcomeIfEmpty: isFirstVisit });
    if (hashRoute.view === "portfolio") {
      await switchView("portfolio", { skipHashUpdate: true });
    }
    await loadInspector();
    const run = await request("/api/run/status");
    if (run.running || run.returncode !== null) pollRun();
  } catch (error) {
    showError(error.message, state.offline);
  }
})();
