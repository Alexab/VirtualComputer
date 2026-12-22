import { $, escapeHtml } from "./dom.js";
import { getToken, localFetch, request, state } from "./api.js";
import { showFeedback } from "./results.js";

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
  $("lesson").setAttribute("aria-busy", String(loading));
  $("code-editor").disabled = loading;
  $("track").disabled = loading || state.routeLoading;
  $("save-code").disabled = loading || !state.codeDirty;
  const attemptSelect = $("attempt-select");
  if (attemptSelect) attemptSelect.disabled = loading || state.routeLoading;
  for (const id of ["open", "run", "check", "fresh", "portfolio-add", "reload-code", "save-as-attempt"]) {
    const button = $(id);
    if (button) button.disabled = loading || state.routeLoading || (id === "check" && button.hidden);
  }
  document.querySelectorAll(".unit-button").forEach((button) => {
    button.disabled = loading || state.routeLoading;
  });
}

export function setRouteLoading(loading) {
  state.routeLoading = loading;
  $("track").disabled = loading || state.codeLoading;
  $("units").setAttribute("aria-busy", String(loading));
  const attemptSelect = $("attempt-select");
  if (attemptSelect) attemptSelect.disabled = loading || state.codeLoading;
  for (const id of ["open", "run", "check", "fresh", "portfolio-add", "reload-code", "save-as-attempt"]) {
    const button = $(id);
    if (button) button.disabled = loading || state.codeLoading || (id === "check" && button.hidden);
  }
  document.querySelectorAll(".unit-button").forEach((button) => {
    button.disabled = loading || state.codeLoading;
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

export async function selectAttempt(folderName) {
  if (!state.active || !folderName) return;
  if (state.codeDirty && !await saveCode()) return;
  try {
    const result = await request("/api/attempts/select", "POST", {
      id: state.active,
      track: state.track,
      folder: folderName,
    });
    $("project-path").textContent = result.path;
    state.projectScript = result.script;
    await loadCode();
    showFeedback("Открыта выбранная попытка.", "success");
  } catch (error) {
    showFeedback(error.message, "error");
  }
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
    state.codeDirty = false;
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

export async function saveCode() {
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
  const response = await localFetch("/api/code/save", {
    method: "POST",
    cache: "no-store",
    headers: { "X-VC-Token": getToken(), "Content-Type": "application/json" },
    body: JSON.stringify({
      id: state.active,
      track: state.track,
      content: $("code-editor").value,
      expected_sha256: state.codeHash,
    }),
  });
  const data = await response.json();
  if (response.status === 409) {
    state.codeConflict = true;
    $("conflict-panel").hidden = false;
    $("save-state").textContent = "Конфликт: файл изменился во внешнем редакторе";
    showFeedback("Изменения не сохранены. Выберите версию файла или начните новую попытку.", "error");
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

export function markCodeDirty() {
  if (state.codeLoading) return;
  state.codeDirty = true;
  $("save-code").disabled = false;
  $("save-state").textContent = "Есть несохранённые изменения";
  $("save-state").classList.add("dirty");
  renderLineNumbers();
}

export function bindEditorEvents({ onRun, onCheck }) {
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
    } catch (error) {
      showFeedback(error.message, "error");
    }
  });
  const attemptSelect = $("attempt-select");
  if (attemptSelect) {
    attemptSelect.addEventListener("change", (event) => selectAttempt(event.target.value));
  }
}
