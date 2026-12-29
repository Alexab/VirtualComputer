import { $, escapeHtml } from "./dom.js";
import { getToken, localFetch, request, state } from "./api.js";
import { renderErrorTip, showCourseError, showFeedback } from "./results.js";
import { offerExperiment } from "./experiment.js";
import { bindReview, displayReview, saveNotes } from "./project-review.js";
import { saveExplanation } from "./study.js";

let refreshUnit;

const PY_TOKEN_RE = /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(\b(?:False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b)|(\b(?:print|input|range|len|int|str|float|bool|list|dict|set|tuple|abs|min|max|round|ord|chr|enumerate|zip|sum|type)\b)|(\bvc(?:\.[A-Za-z_][A-Za-z0-9_]*)*\b)|(\b0[xXbBoO][0-9a-fA-F_]+\b|\b\d+(?:\.\d+)?\b)/g;

export function highlightPython(code) {
  const source = String(code ?? "");
  let out = "";
  let lastIndex = 0;
  PY_TOKEN_RE.lastIndex = 0;
  let match;
  while ((match = PY_TOKEN_RE.exec(source)) !== null) {
    if (match.index > lastIndex) {
      out += escapeHtml(source.slice(lastIndex, match.index));
    }
    const token = escapeHtml(match[0]);
    if (match[1]) out += `<span class="tok-comment">${token}</span>`;
    else if (match[2]) out += `<span class="tok-string">${token}</span>`;
    else if (match[3]) out += `<span class="tok-keyword">${token}</span>`;
    else if (match[4]) out += `<span class="tok-builtin">${token}</span>`;
    else if (match[5]) out += `<span class="tok-vc">${token}</span>`;
    else if (match[6]) out += `<span class="tok-number">${token}</span>`;
    else out += token;
    lastIndex = PY_TOKEN_RE.lastIndex;
  }
  if (lastIndex < source.length) {
    out += escapeHtml(source.slice(lastIndex));
  }
  return out + (source.endsWith("\n") ? " " : "");
}

export function renderLineNumbers() {
  const editor = $("code-editor");
  if (!editor) return;
  const value = editor.value;
  const count = value.split("\n").length;
  $("line-numbers-content").textContent = Array.from({ length: count }, (_, index) => index + 1).join("\n");
  const highlight = $("code-highlight");
  if (highlight) {
    highlight.innerHTML = highlightPython(value);
  }
  syncLineNumbers();
}

export function syncLineNumbers() {
  const editor = $("code-editor");
  if (!editor) return;
  $("line-numbers-content").style.transform = `translateY(-${editor.scrollTop}px)`;
  const highlight = $("code-highlight");
  if (highlight) {
    highlight.style.transform = `translate(${-editor.scrollLeft}px, ${-editor.scrollTop}px)`;
  }
}

export function setCodeLoading(loading) {
  state.codeLoading = loading;
  updateEditorAvailability();
}

export function setRouteLoading(loading) {
  state.routeLoading = loading;
  $("units").setAttribute("aria-busy", String(loading));
  updateEditorAvailability();
}

function updateEditorAvailability() {
  // Текст задания уже виден, пока загружаются файлы и опыт. Не показывать
  // в это время активные кнопки, нажатие которых проигнорирует обработчик.
  const busy = state.codeLoading || state.routeLoading;
  $("lesson").setAttribute("aria-busy", String(busy));
  $("project-review").inert = busy;
  $("save-code").disabled = busy || !state.codeDirty;
  $("hint-button").disabled = busy || state.hintLoading;
  for (const id of ["why-text", "code-editor", "track", "attempt-select", "switch-stage", "resume-work",
    "open", "run", "check", "fresh", "portfolio-add", "reload-code", "save-as-attempt"]) {
    const button = $(id);
    if (button) button.disabled = busy || (id === "check" && button.hidden);
  }
  document.querySelectorAll(".unit-button").forEach((button) => {
    button.disabled = busy;
  });
}

export async function loadAttempts() {
  const wrap = $("attempt-picker");
  const select = $("attempt-select");
  if (!wrap || !select || !state.active) return;
  try {
    const data = await request(`/api/attempts?id=${encodeURIComponent(state.active)}&track=${encodeURIComponent(state.track)}`);
    const items = data.attempts || [];
    select.replaceChildren();
    wrap.hidden = items.length < 2;
    items.forEach((item) => {
      const option = document.createElement("option");
      option.value = item.name;
      option.textContent = item.modified ? `${item.label} (${item.modified})` : item.label;
      option.selected = Boolean(item.active);
      select.append(option);
    });
  } catch (_) {
    wrap.hidden = true;
  }
}

export async function changeAttempt({ folder = null, keepDraft = false } = {}) {
  if (!state.active || state.codeLoading || state.routeLoading) return;
  const draft = keepDraft ? $("code-editor").value : null;
  let switching = false;
  setCodeLoading(true);
  try {
    if (keepDraft && state.notesDirty && !await saveNotes()) return;
    if (keepDraft && state.explanationDirty && !await saveExplanation()) return;
    if (!keepDraft && (state.codeDirty || state.notesDirty || state.explanationDirty) && !await saveCode()) return;
    await request(folder ? "/api/attempts/select" : "/api/new-attempt", "POST", {
      id: state.active,
      track: state.track,
      ...(folder ? { folder } : {}),
    });
    switching = true;
    // У каждой попытки свои условия, подсказки и история. При сохранении
    // черновика не пытаться сначала записать его поверх изменённого файла.
    if (keepDraft) state.codeDirty = false;
    if (!await refreshUnit(state.active, { managedLoading: true, skipHashUpdate: true, focusTitle: false })) {
      if (keepDraft) state.codeDirty = true;
      return;
    }
    switching = false;
    $("output").classList.remove("visible");
    renderErrorTip("");
    if (keepDraft) {
      $("code-editor").value = draft;
      state.codeDirty = true;
      $("save-state").textContent = "Есть несохранённые изменения";
      $("save-state").classList.add("dirty");
      renderLineNumbers();
      if (await saveCode()) showFeedback("Текст сохранён в новой попытке. Исходный файл оставлен без изменений.", "success");
    } else {
      showFeedback(folder ? "Открыта выбранная попытка." : "Создана новая попытка. Предыдущая работа сохранена.", "success");
    }
  } catch (error) {
    if (switching && !keepDraft) showCourseError(error);
    else showFeedback(error.message, "error");
  } finally {
    setCodeLoading(false);
  }
}

function updateVerificationNotice(info) {
  const notice = $("check-changed");
  const messages = [];
  if (info.previous_version) {
    messages.push("Пройдена предыдущая версия задания. Ваш прогресс сохранён.");
  }
  if (info.other_script) {
    messages.push("Последняя проверка относится к другому файлу этого проекта.");
  } else if (info.file_changed) {
    messages.push("Файл отличается от последней успешно проверенной версии.");
  } else if (info.project_changed) {
    messages.push("После успешной проверки изменились файлы проекта или настройки.");
  }
  notice.hidden = !messages.length;
  notice.textContent = messages.length ? messages.join(" ") + " При желании проверьте решение ещё раз." : "";
  const history = $("verification-history");
  history.hidden = !info.checks.length;
  if (history.hidden) history.open = false;
  $("verification-entries").replaceChildren(...info.checks.map((row) => {
    const item = document.createElement("li");
    const date = new Date(row.checked_at);
    const when = Number.isNaN(date.valueOf()) ? "Дата неизвестна" : date.toLocaleString("ru-RU");
    const label = row.assessment === "technical" ? "Запуск и записка"
      : row.transfer === undefined ? "Проверка" : row.transfer ? "Новая задача" : "Практика";
    const title = document.createElement("strong");
    title.textContent = [when, "Python", label, "условия v" + (row.course_version || 1), row.source_script || "main.py"].join(" · ");
    item.append(title);
    for (const line of [row.prompt, row.message]) {
      if (!line) continue;
      const paragraph = document.createElement("p");
      paragraph.textContent = line;
      item.append(paragraph);
    }
    return item;
  }));
}

export async function loadCode({ managedLoading = false } = {}) {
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
    updateVerificationNotice(data.verification);
    state.codeDirty = false;
    displayReview(data.review);
    state.codeConflict = false;
    $("save-code").disabled = true;
    $("save-state").textContent = "Сохранено";
    $("save-state").classList.remove("dirty");
    $("conflict-panel").hidden = true;
    renderLineNumbers();
    await loadAttempts();
  } finally {
    if (!managedLoading) setCodeLoading(false);
  }
}

// A second Ctrl+S or a navigation request must wait for the pending write.
// Only its exact snapshot is saved. The learner can keep typing in the meantime.
let pendingSave = null;
export function saveCode() {
  if (!pendingSave) pendingSave = saveCurrentCode().finally(() => { pendingSave = null; });
  return pendingSave;
}

async function saveCurrentCode() {
  if (state.explanationDirty && !await saveExplanation()) return false;
  if (state.notesDirty && !await saveNotes()) return false;
  const { active, track, projectScript, codeHash } = state;
  const sameFile = () => active === state.active && track === state.track &&
    projectScript === state.projectScript && codeHash === state.codeHash;
  if (!state.codeDirty) {
    if (state.codeHash && state.active) {
      const current = await request(`/api/code?id=${encodeURIComponent(state.active)}&track=${encodeURIComponent(state.track)}`);
      if (!sameFile() || state.codeDirty || state.notesDirty || state.explanationDirty) return false;
      if (current.script !== state.projectScript) {
        showFeedback("Открыта другая попытка. Заново выберите урок, чтобы увидеть её условия.", "warning");
        return false;
      }
      if (current.review) displayReview(current.review);
      updateVerificationNotice(current.verification);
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
  const draft = $("code-editor").value;
  const response = await localFetch("/api/code/save", {
    method: "POST",
    cache: "no-store",
    headers: { "X-VC-Token": getToken(), "Content-Type": "application/json" },
    body: JSON.stringify({
      id: state.active,
      track: state.track,
      content: draft,
      expected_sha256: state.codeHash,
      expected_script: state.projectScript,
    }),
  });
  const data = await response.json();
  if (!sameFile()) return false;
  if (response.status === 409) {
    state.codeConflict = true;
    $("conflict-panel").hidden = false;
    $("save-state").textContent = "Конфликт: файл изменился во внешнем редакторе";
    showFeedback("Изменения не сохранены. Выберите версию файла или начните новую попытку.", "error");
    return false;
  }
  if (!response.ok) throw new Error(data.error || `Ошибка ${response.status}`);
  if (state.active === "python_01_start" && data.changed) offerExperiment();
  state.codeHash = data.sha256;
  updateVerificationNotice(data.verification);
  if ($("code-editor").value !== draft) {
    state.codeDirty = true;
    $("save-state").textContent = "Сохранена предыдущая версия. Сохраните новые изменения.";
    return false;
  }
  state.codeDirty = false;
  state.codeConflict = false;
  $("save-code").disabled = true;
  $("save-state").textContent = "Сохранено";
  $("save-state").classList.remove("dirty");
  $("conflict-panel").hidden = true;
  return !state.notesDirty && !state.explanationDirty;
}

export function markCodeDirty() {
  if (state.codeLoading) return;
  state.codeDirty = true;
  $("save-code").disabled = false;
  $("save-state").textContent = "Есть несохранённые изменения";
  $("save-state").classList.add("dirty");
  renderLineNumbers();
}

export function bindEditorEvents({ onRun, onCheck, loadUnit }) {
  refreshUnit = loadUnit;
  bindReview(updateVerificationNotice);
  $("save-code").addEventListener("click", () => saveCode().catch((error) => showFeedback(error.message, "error")));
  $("code-editor").addEventListener("input", markCodeDirty);
  $("code-editor").addEventListener("scroll", syncLineNumbers);
  $("code-editor").addEventListener("blur", () => { state.editorEscapeTab = false; });
  $("code-editor").addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      saveCode().catch((error) => showFeedback(error.message, "error"));
    } else if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      if (event.shiftKey && !$("check").hidden && !$("check").disabled) onCheck();
      else if (!$("run").disabled) onRun();
    } else if (event.key === "Escape") {
      state.editorEscapeTab = true;
      showFeedback("Нажмите Tab, чтобы перейти к следующему элементу управления.");
    } else if (event.key === "Tab") {
      if (state.editorEscapeTab) {
        state.editorEscapeTab = false;
        return;
      }
      event.preventDefault();
      const editor = event.currentTarget;
      const start = editor.selectionStart;
      const end = editor.selectionEnd;
      editor.setRangeText("    ", start, end, "end");
      markCodeDirty();
    } else {
      state.editorEscapeTab = false;
    }
  });
  $("reload-code").addEventListener("click", async () => {
    if (!state.notesDirty || await saveNotes()) await loadCode().catch((error) => showFeedback(error.message, "error"));
  });
  $("save-as-attempt").addEventListener("click", () => changeAttempt({ keepDraft: true }));
  const attemptSelect = $("attempt-select");
  if (attemptSelect) {
    attemptSelect.addEventListener("change", (event) => {
      if (event.target.value) changeAttempt({ folder: event.target.value });
    });
  }
}
