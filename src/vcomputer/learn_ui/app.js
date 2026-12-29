import { $ } from "./js/dom.js";
import {
  flushActivityTime,
  initActivityLifecycle,
  request,
  setProgressRenderHook,
  state,
  trackActivityScreen,
} from "./js/api.js";
import { initTheme } from "./js/theme.js";
import { buildLessonToc, renderHints, renderProgress, renderUnits } from "./js/catalog.js";
import { bindEditorEvents, loadCode, saveCode, setCodeLoading, setRouteLoading } from "./js/editor.js";
import { bindInspectorEvents, loadInspector, placeInspector } from "./js/inspector.js";
import { bindExperimentEvents, loadExperiment } from "./js/experiment.js";
import { bindWorkshopEvents, loadWorkshop } from "./js/workshop.js";
import { bindCpuEvents, leaveCpu, openCpu } from "./js/cpu.js";
import { bindLabEvents, importLabExample, leaveLab, openLab } from "./js/lab.js";
import {
  bindPortfolioEvents,
  loadPortfolio,
  loadSampleProjects,
  refreshProjectSkills,
  setPortfolioHooks,
  setPortfolioMessage,
  suggestApplication,
} from "./js/portfolio.js";
import { renderQuiz } from "./js/quiz.js";
import { bindStudy, renderStudy, renderTerms } from "./js/study.js";
import { bridgeTask, renderBridges, renderPathway } from "./js/pathway.js";
import { renderErrorTip, showCourseError, showError, showFeedback } from "./js/results.js";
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
  if (["portfolio", "lab", "cpu"].includes(state.view) && view === "learn") {
    refreshPathway();
  }
  state.view = view;
  placeInspector(view);
  $("cpu").hidden = view !== "cpu";
  $("lab").hidden = view !== "lab";
  for (const id of ["learn", "cpu", "lab", "portfolio"]) {
    $(`${id}-tab`).classList.toggle("selected", view === id);
    $(`${id}-tab`).setAttribute("aria-pressed", String(view === id));
  }
}

async function refreshPathway() {
  try {
    await refreshProjectSkills();
    renderPathway();
    if (state.view === "learn" && state.active) renderBridges(state.active);
  } catch (error) {
    showError(error.message, state.offline);
  }
}

function updateHash(hash) {
  if (window.location.hash !== hash) {
    window.history.pushState(null, "", hash);
  }
}

function parseHash() {
  const hash = window.location.hash || "";
  if (hash === "#/course") return { view: "course", unitId: null };
  if (hash === "#/portfolio") return { view: "portfolio", unitId: null };
  const cpu = hash.match(/^#\/cpu(?:\/(free|asm_[a-z0-9_]+)\/(practice|transfer))?$/);
  if (cpu) return { view: "cpu", task: cpu[1], stage: cpu[2] };
  const lab = hash.match(/^#\/lab(?:\/([a-z0-9_]+)\/(practice|transfer)\/(python|asm))?$/);
  if (lab) return { view: "lab", task: lab[1], stage: lab[2], language: lab[3] };
  const match = hash.match(/^#\/unit\/([A-Za-z0-9_-]+)$/);
  if (match) return { view: "learn", unitId: match[1] };
  return { view: "learn", unitId: null };
}

async function leaveWorkbench() {
  if (state.view === "lab") return leaveLab();
  if (state.view === "cpu") return leaveCpu();
  return true;
}

async function loadUnit(id, { focusTitle = true, skipHashUpdate = false, managedLoading = false } = {}) {
  if (!managedLoading && state.codeLoading) return false;
  if (["cpu", "lab"].includes(state.view) && !await leaveWorkbench()) return false;
  const entries = [$("experiment-entry"), $("workshop-entry"), $("cpu-entry")];
  const hidden = entries.map((entry) => entry.hidden);
  const restoreEntries = () => entries.forEach((entry, i) => { entry.hidden = hidden[i]; });
  let switching = false;
  entries.forEach((entry) => { entry.hidden = true; });
  if (!managedLoading) setCodeLoading(true);
  try {
    if (state.codeDirty || state.notesDirty || state.explanationDirty) {
      const saved = await saveCode();
      if (!saved) {
        restoreEntries();
        return false;
      }
    }
    switching = true;
    state.active = id;
    if (!skipHashUpdate) updateHash(`#/unit/${encodeURIComponent(id)}`);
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
    renderStudy(unit);
    const isTransfer = unit.check_level === "transfer" && unit.category !== "project";
    $("check-prompt-label").textContent = isTransfer ? "НОВАЯ ЗАДАЧА · ПОДТВЕРЖДЕНИЕ НАВЫКА"
      : unit.category === "lab" ? "ПРАКТИКА · ПО ОБРАЗЦУ"
      : unit.category === "project" ? "САМОСТОЯТЕЛЬНЫЙ ПРОЕКТ" : "ПРАКТИКА";
    $("check-prompt-label").hidden = !unit.check_prompt;
    $("check-prompt-text").textContent = unit.check_prompt || "";
    $("check-prompt").hidden = !unit.check_prompt;
    const nextBanner = $("next-lesson-banner");
    if (nextBanner) nextBanner.hidden = true;
    state.hints = unit.hints || [];
    state.hintsUsed = Math.min(unit.hints_used || 0, state.hints.length);
    renderHints();
    $("content").innerHTML = unit.content_html;
    renderTerms();
    buildLessonToc();
    renderQuiz(unit.quiz || [], [unit.id, unit.version, state.track, unit.task].join("-"));
    $("quiz-title").textContent = "Самопроверка · без оценки навыка";
    $("check").hidden = !unit.task;
    $("check").textContent = unit.category === "project" ? "Проверить запуск и записку"
      : isTransfer ? "Проверить новый вариант" : "Проверить задание";
    state.projectScript = unit.project ? unit.project.script : null;
    $("portfolio-add").dataset.title = unit.title;
    $("portfolio-add").dataset.description = unit.objective;
    $("portfolio-add").dataset.skills = (unit.skills || []).join(", ");
    $("project-path").textContent = unit.project ? unit.project.path : "Проект создастся при первом действии";
    showFeedback("");
    renderErrorTip("");
    $("output").classList.remove("visible");
    $("diagnostics-more").hidden = true;
    $("diagnostics-more").open = false;
    $("conflict-panel").hidden = true;
    $("program-input-form").hidden = true;
    await loadCode({ managedLoading: true });
    await loadInspector();
    await loadExperiment(id, state.track);
    await loadWorkshop(unit, state.track);
    const experience = !$("workshop-entry").hidden ? "workshop" : !$("experiment-entry").hidden ? "experiment" : null;
    if (experience) {
      const open = document.createElement("button");
      open.className = "button quiet";
      open.type = "button";
      open.textContent = "Перейти к опыту";
      open.setAttribute("aria-haspopup", "dialog");
      open.addEventListener("click", () => $(experience + "-open").click());
      $("experience-link").append(open);
    }
    renderBridges(id);
    renderPathway();
    renderUnits(loadUnit);
    if (focusTitle) $("title").focus({ preventScroll: true });
    return true;
  } catch (error) {
    if (switching) showCourseError(error);
    else {
      restoreEntries();
      showError(error.message, state.offline);
    }
    return false;
  } finally {
    if (!managedLoading) setCodeLoading(false);
  }
}

async function loadRoute({ focusTitle = true, managedLoading = false, showWelcomeIfEmpty = false } = {}) {
  if (!managedLoading) setRouteLoading(true);
  try {
    const data = await request(`/api/catalog?track=${encodeURIComponent(state.track)}`);
    if (!data.units?.length) throw new Error("Список уроков пуст. Попробуйте загрузить его ещё раз.");
    state.units = data.units;
    renderUnits(loadUnit);
    renderProgress();
    renderPathway();
    if (state.active && !state.units.some((unit) => unit.id === state.active)) state.active = null;
    if (state.active) {
      return await loadUnit(state.active, { focusTitle, skipHashUpdate: location.hash === "#/portfolio" });
    } else if (showWelcomeIfEmpty) {
      $("portfolio").hidden = true;
      $("lesson").hidden = true;
      $("welcome").hidden = false;
      return true;
    } else if (state.units.length) {
      return await loadUnit(state.units[0].id, { focusTitle, skipHashUpdate: location.hash === "#/portfolio" });
    }
  } finally {
    if (!managedLoading) setRouteLoading(false);
  }
}

async function switchView(view, { skipHashUpdate = false, skillId = null, task, stage, language } = {}) {
  if (view !== state.view && ["cpu", "lab"].includes(state.view) && !await leaveWorkbench()) return;
  if (view === "cpu" || view === "lab") {
    if (state.codeLoading || state.routeLoading || ((state.codeDirty || state.notesDirty || state.explanationDirty) && !await saveCode())) return;
    flushActivityTime();
    state.activityScreen = null;
    state.activityLastTick = null;
    setActiveTab(view);
    $("welcome").hidden = $("lesson").hidden = $("portfolio").hidden = true;
    if (view === "cpu") return openCpu(task, stage, { replace: skipHashUpdate });
    return openLab(task, stage, language, { replace: skipHashUpdate });
  }
  setActiveTab(view);
  if (view === "portfolio") {
    if (!skipHashUpdate) updateHash("#/portfolio");
    trackActivityScreen("portfolio");
    $("welcome").hidden = true;
    $("lesson").hidden = true;
    $("portfolio").hidden = false;
    try {
      await Promise.all([loadPortfolio(), loadSampleProjects()]);
      if (state.view === "portfolio") {
        suggestApplication(skillId);
        await loadInspector();
      }
    } catch (error) {
      setPortfolioMessage(error.message, "error");
    }
  } else {
    if (state.active) {
      if (!skipHashUpdate) updateHash(`#/unit/${encodeURIComponent(state.active)}`);
      trackActivityScreen("lesson", state.active);
    } else if (!skipHashUpdate) {
      updateHash("#/course");
    }
    $("portfolio").hidden = true;
    $("welcome").hidden = Boolean(state.active);
    $("lesson").hidden = !state.active;
    await loadInspector().catch(error => showError(error.message, state.offline));
  }
}

function bindAppEvents() {
  $("track").addEventListener("change", async (event) => {
    const requestedTrack = event.target.value;
    const previousTrack = state.track;
    const workbench = ["cpu", "lab"].includes(state.view) ? parseHash() : null;
    setRouteLoading(true);
    try {
      if ((workbench && !await leaveWorkbench()) || ((state.codeDirty || state.notesDirty || state.explanationDirty) && !await saveCode())) {
        event.target.value = state.track;
        return;
      }
      await request("/api/track", "POST", { track: requestedTrack });
      state.track = requestedTrack;
      if (workbench) {
        state.active = null;
        const catalog = await request(`/api/catalog?track=${encodeURIComponent(state.track)}`);
        state.units = catalog.units;
        renderUnits(loadUnit);
        renderProgress();
        const { task, stage, language } = workbench;
        if (state.view === "cpu") await openCpu(task, stage, { replace: true });
        else await openLab(task, stage, language, { replace: true });
      } else {
        await loadRoute({ managedLoading: true, focusTitle: true });
      }
    } catch (error) {
      if (state.track !== previousTrack) showCourseError(error);
      else {
        event.target.value = previousTrack;
        showError(error.message, state.offline);
      }
    } finally {
      setRouteLoading(false);
    }
  });
  $("learn-tab").addEventListener("click", () => switchView("learn"));
  $("cpu-tab").addEventListener("click", () => switchView("cpu"));
  $("lab-tab").addEventListener("click", () => switchView("lab"));
  $("cpu-open").addEventListener("click", () => {
    const task = bridgeTask(state.active);
    if (task) switchView("cpu", { task });
  });
  $("pathway").addEventListener("click", event => {
    if (event.target.closest('a[href^="#/"]')) $("pathway").open = false;
  });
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
    if (["cpu", "lab"].includes(route.view)) {
      switchView(route.view, { ...route, skipHashUpdate: true });
    } else if (route.view === "portfolio") {
      switchView("portfolio", { skipHashUpdate: true });
    } else if (state.view !== "learn" && (!route.unitId || route.unitId === state.active)) {
      switchView("learn", { skipHashUpdate: true });
    } else if (route.unitId && route.unitId !== state.active && state.units.some((u) => u.id === route.unitId)) {
      loadUnit(route.unitId, { focusTitle: true, skipHashUpdate: true });
    }
  });
  window.addEventListener("beforeunload", (event) => {
    if (state.codeDirty || state.notesDirty || state.explanationDirty) {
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
bindEditorEvents({ onRun: runCode, onCheck: checkTask, loadUnit });
bindStudy({ saveCode, loadUnit, setCodeLoading, showFeedback });
bindInspectorEvents();
const experimentHooks = { onProjects: (skillId) => switchView("portfolio", { skillId }) };
bindExperimentEvents(experimentHooks);
bindWorkshopEvents(experimentHooks);
for (const id of ["workshop-dialog", "experiment-dialog"]) {
  $(id).addEventListener("close", refreshPathway);
}
const onRoute = (hash, replace) => {
  if (replace) window.history.replaceState(null, "", hash);
  else updateHash(hash);
  renderPathway();
};

function backToLesson(fallback) {
  const origin = state.active || state.progress?.current_unit || fallback;
  if (state.units.some(unit => unit.id === origin)) return loadUnit(origin);
  return switchView("learn");
}

bindCpuEvents({
  onRoute,
  onChecked: refreshPathway,
  onBack: backToLesson,
});
bindLabEvents({ onRoute, onChecked: refreshPathway, onBack: () => backToLesson() });
window.openLabExample = async sample => {
  if (!await switchView("lab", { task: "free", language: sample.language })) return false;
  return importLabExample(sample);
};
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
    const isFirstVisit = ["cpu", "lab", "course"].includes(hashRoute.view) || (!progress.current_unit && !progress.completed?.length &&
      !hashRoute.unitId && hashRoute.view !== "portfolio");
    state.active = isFirstVisit ? null : hashRoute.unitId || progress.current_unit || null;
    if (!await loadRoute({ focusTitle: false, showWelcomeIfEmpty: isFirstVisit })) return;
    if (["cpu", "lab"].includes(hashRoute.view)) {
      await switchView(hashRoute.view, { ...hashRoute, skipHashUpdate: true });
    } else if (hashRoute.view === "portfolio") {
      await switchView("portfolio", { skipHashUpdate: true });
    }
    if (state.offline) return;
    $("startup-status").hidden = true;
    $("learning-app").hidden = false;
  } catch (error) {
    showCourseError(error);
    return;
  }
  try {
    if (!state.active) await loadInspector();
    const run = await request("/api/run/status");
    if (run.running || run.returncode !== null) pollRun();
  } catch (error) {
    showError(error.message, state.offline);
  }
})();
