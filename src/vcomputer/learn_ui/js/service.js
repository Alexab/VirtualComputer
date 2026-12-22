import { $, escapeText } from "./dom.js";
import { flushActivityTime, request, sendActivity, state, trackActivityScreen } from "./api.js";
import { renderHints, renderProgress, renderUnits } from "./catalog.js";
import { loadCode, saveCode, setCodeLoading } from "./editor.js";
import { loadInspector } from "./inspector.js";
import { setPortfolioMessage } from "./portfolio.js";
import { renderDiagnostics, renderErrorTip, renderNextLessonBanner, showFeedback } from "./results.js";

let loadUnitHook = null;

export function setServiceHooks({ loadUnit }) {
  loadUnitHook = loadUnit;
}

export async function ensureProject() {
  if (!state.active) throw new Error("Сначала выберите учебный блок.");
  const result = await request("/api/workspace", "POST", { id: state.active, track: state.track });
  $("project-path").textContent = result.path;
  state.projectScript = result.script;
  return result;
}

export async function openCode() {
  try {
    if (!await saveCode()) return;
    await ensureProject();
    await request("/api/open", "POST", { id: state.active, track: state.track });
    showFeedback("Файл main.py открыт во внешнем редакторе.", "success");
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function pollRun() {
  try {
    const status = await request("/api/run/status");
    await loadInspector();
    $("output").classList.add("visible");
    const outputText = `${status.truncated ? "… начало вывода сокращено после 1 МиБ …\n" : ""}${escapeText(status.output)}${state.inputHistory.length ? `\n${state.inputHistory.join("\n")}` : ""}`
      || "Программа запущена. Графический результат появится в окне Virtual Computer; print() будет показан здесь.";
    $("output").querySelector("code").textContent = outputText;
    $("portfolio-run-output").classList.toggle("visible", state.view === "portfolio" || Boolean(status.output));
    $("portfolio-run-output").querySelector("code").textContent = outputText;
    $("stop").disabled = !status.running;
    $("portfolio-stop").disabled = !status.running;
    $("run").disabled = status.running;
    if (status.running) {
      state.timer = window.setTimeout(pollRun, 400);
    } else {
      $("program-input-form").hidden = true;
      if (state.activityRunContext) {
        const context = state.activityRunContext;
        state.activityRunContext = null;
        const outcome = status.stopped_by_user
          ? "stopped"
          : status.returncode === 0 && !status.error ? "success" : "error";
        sendActivity("run_result", { ...context, outcome });
      }
      if (state.timer) window.clearTimeout(state.timer);
      state.timer = null;
      const message = status.stopped_by_user
        ? "Программа остановлена."
        : status.returncode === 0
          ? "Программа завершилась."
          : `Программа завершилась с кодом ${status.returncode}.`;
      const tone = status.stopped_by_user || status.returncode === 0 ? "success" : "error";
      if (state.view === "portfolio") setPortfolioMessage(message, tone);
      else {
        showFeedback(message, tone);
        renderErrorTip(tone === "error" ? outputText : "");
      }
    }
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function runCode() {
  try {
    if (!await saveCode()) return;
    await ensureProject();
    state.inputHistory = [];
    state.inspectorAuto = true;
    const result = await request("/api/run", "POST", {
      id: state.active,
      track: state.track,
      inspector: $("enable-inspector").checked,
    });
    $("diagnostics-more").hidden = true;
    renderErrorTip("");
    if (state.progress) {
      state.progress.activity_event_count = result.activity_event_count ?? state.progress.activity_event_count;
      if (state.progress.activity_enabled) {
        state.activityRunContext = { screen: "lesson", unit_id: state.active, track: state.track };
      }
      renderProgress();
    }
    $("output").classList.add("visible");
    $("output").querySelector("code").textContent = `Запуск процесса ${result.pid}…`;
    showFeedback(`Запущен файл ${result.path}`);
    $("run").disabled = true;
    $("stop").disabled = false;
    $("program-input-form").hidden = false;
    pollRun();
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function stopCode() {
  try {
    const result = await request("/api/stop", "POST", {});
    showFeedback(result.stopped ? "Программа остановлена." : "Программа уже завершилась.");
    if (state.timer) window.clearTimeout(state.timer);
    state.timer = null;
    $("program-input-form").hidden = true;
    pollRun();
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function checkTask() {
  if (state.codeLoading || state.routeLoading) return;
  setCodeLoading(true);
  try {
    if (!await saveCode()) return;
    await ensureProject();
    showFeedback("Проверяем сохранённый файл…");
    renderErrorTip("");
    const result = await request("/api/check", "POST", { id: state.active, track: state.track });
    const active = state.active;
    const [catalog, progress] = await Promise.all([
      request(`/api/catalog?track=${encodeURIComponent(state.track)}`),
      request("/api/progress"),
    ]);
    state.units = catalog.units;
    state.progress = progress;
    if (active && state.units.some((unit) => unit.id === active) && loadUnitHook) {
      await loadUnitHook(active, { focusTitle: false, skipHashUpdate: true });
    }
    $("diagnostics-more").hidden = true;
    renderUnits((id) => loadUnitHook && loadUnitHook(id));
    renderProgress();
    showFeedback(result.message, result.passed ? "success" : "error");
    renderNextLessonBanner(state.units, active, result, (id) => loadUnitHook && loadUnitHook(id));
    if (result.diagnostics && result.diagnostics.length) {
      renderDiagnostics(result);
    } else if (result.details) {
      $("output").classList.add("visible");
      $("output").querySelector("code").textContent = result.details;
      renderErrorTip(result.passed ? "" : result.details);
    } else {
      $("output").classList.remove("visible");
      renderErrorTip("");
    }
  } catch (error) {
    showFeedback(error.message, "error");
  } finally {
    setCodeLoading(false);
  }
}

export async function newAttempt() {
  try {
    if (state.codeDirty && !await saveCode()) return;
    const result = await request("/api/new-attempt", "POST", { id: state.active, track: state.track });
    $("project-path").textContent = result.path;
    state.projectScript = result.script;
    $("output").classList.remove("visible");
    renderErrorTip("");
    await loadCode();
    showFeedback("Создана новая попытка. Предыдущая работа сохранена.", "success");
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function submitProgramInput(event) {
  event.preventDefault();
  try {
    const value = $("program-input").value;
    await request("/api/run/input", "POST", { value });
    state.inputHistory.push(`> ${value}`);
    $("program-input").value = "";
    $("program-input").focus();
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function showHint() {
  try {
    const result = await request("/api/hint", "POST", { id: state.active, track: state.track });
    state.hintsUsed = result.used;
    renderHints();
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function setActivityEnabled(enabled) {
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

export async function exportActivity() {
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
    $("activity-feedback").textContent = "Обезличенный журнал сохранён. Передачу файла Вы выполняете отдельно.";
  } catch (error) {
    $("activity-feedback").textContent = error.message;
  }
}

export async function openWorkspaceFolder() {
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

export function bindServiceEvents() {
  $("activity-enabled").addEventListener("change", (event) => setActivityEnabled(event.target.checked));
  $("activity-export").addEventListener("click", exportActivity);
  $("open-workspace").addEventListener("click", openWorkspaceFolder);
  $("open").addEventListener("click", openCode);
  $("run").addEventListener("click", runCode);
  $("stop").addEventListener("click", stopCode);
  $("check").addEventListener("click", checkTask);
  $("fresh").addEventListener("click", newAttempt);
  $("hint-button").addEventListener("click", showHint);
  $("program-input-form").addEventListener("submit", submitProgramInput);
}
