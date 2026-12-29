import { $ } from "./dom.js";
import { request, state } from "./api.js";
import { renderObservations } from "./workshop.js";
import { knowsStore } from "./pathway.js";

const field = name => $(`cpu-${name}`);
const hex = (n, digits = 2) => "0x" + n.toString(16).toUpperCase().padStart(digits, "0");
const address = n => hex(n, 6);
const bytes = data => data.map(n => hex(n).slice(2)).join(" ");
const statusNames = { paused: "Пауза", running: "Выполняется", halted: "Завершено", error: "Ошибка", stopped: "Остановлено" };
const debugActions = ["step", "frame", "continue", "pause", "stop", "reset", "keys"];
const fileActions = ["save", "assemble", "check", "retry", "portfolio"];
let current = null;
let pending = null;
let loading = false;
let timer;
let route;
let hooks;
let selectedStep = null;
let sourceError = null;
let keys = new Set();
let demoStep = 0;

function text(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

// Стенд и процессор используют один формат попытки и журнала.
const languageName = language => language === "asm" ? "Ассемблер" : "Python";
export const reflectionChanged = (el, data) => el("reflection").value.trim() !== data.reflection;

export function hardwareCredits(data) {
  const credits = data.credits.map(c => [
    languageName(c.language),
    c.stage === "transfer" ? "новая задача" : "практика",
    c.previous_version ? "проверена прежняя версия" : "проверка пройдена",
    c.full_solution ? "после открытия решения" : c.assisted ? "с подсказками" :
      c.assisted == null ? "данных о подсказках нет" : "без открытых подсказок",
  ].filter(Boolean).join(" · "));
  return credits.length ? "Зачёты по теме. " + credits.join(". ") + "." : "";
}

export function forecastResult(data) {
  if (!data.forecast) return "";
  const { choice, correct } = data.forecast;
  const prediction = choice === "unknown" ? "Пока не знаю" : data.options[Number(choice)];
  const verdict = !Number.isInteger(data.answer) ? "" :
    (correct == null ? "" : correct ? " Верно." : " Предположение отличается от ответа.") +
    ` По условию верно «${data.options[data.answer]}».`;
  return `Первый прогноз — «${prediction}».` + verdict +
    (!data.observation ? " Наблюдений в своей программе пока нет." : "");
}

function showHints(el, data) {
  const button = el("hint");
  const count = data.hints.length;
  const collapsed = count && !el("hint-list").childElementCount;
  button.hidden = !data.hint_total;
  button.textContent = collapsed ? `Открытые подсказки (${count})` : count === data.hint_total ? "Все подсказки открыты" :
    count === data.hint_total - 1 ? "Показать полное решение" : count ? "Ещё подсказка" : "Подсказка";
}

export function renderHardware(el, data, action) {
  const fresh = ["open", "retry", "select"].includes(action);
  if (fresh || ["save", "check", "assemble", "run", "portfolio", "hint"].includes(action)) {
    el("reflection").value = data.reflection;
  }
  if (fresh) {
    el("history").open = false;
    el("hint-list").replaceChildren();
    el("forecast").hidden = data.id === "free";
    el("question").textContent = data.question;
    el("choices").replaceChildren(...[...data.options, "Пока не знаю"].map((option, i) => {
      const label = document.createElement("label");
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = el("choices").id.replace("-choices", "-prediction");
      radio.value = i === data.options.length ? "unknown" : String(i);
      radio.checked = radio.value === data.prediction;
      label.append(radio, text("span", option));
      return label;
    }));
  }
  if (action === "hint") el("hint-list").replaceChildren(...data.hints.map(s => text("li", s)));
  if (!["poll", "event"].includes(action)) {
    showHints(el, data);
    el("filename").textContent = `${data.filename} · Попытка № ${data.attempt_no}`;
    el("credits").textContent = hardwareCredits(data);
    el("attempt").replaceChildren(...data.history.map(h => new Option(
      `№ ${h.number} · версия ${h.version}` + (h.passed ? " · есть зачёт" : "") +
      (h.previous_version ? " · зачёт прошлой версии" : ""), h.id)));
    el("attempt").value = data.attempt_id || "";
    el("attempt").parentElement.hidden = data.history.length < 2;
  }
  const observed = data.observation;
  el("verdict").textContent = forecastResult(data);
  el("observation").textContent = !observed ? "В этой попытке ещё нет выполненных шагов или тактов." :
    observed.step != null
      ? `Записан шаг ${observed.step} · ${observed.command} · A ${observed.a} → ${observed.next_a}.`
      : `Записан такт ${observed.tick} · IN = ${observed.inputs}, OUT = ${observed.outputs}. ` +
        Object.entries(observed.modules).map(([id, value]) => `${id} = ${value}`).join(", ");
  if (observed && observed.source !== data.sha256) el("observation").textContent += " Данные из прежнего варианта работы.";
  const checked = data.previous_version ? "Проверка прошлой версии. Проверьте работу снова" :
    data.file_changed ? "Работа изменена после проверки" : data.check?.passed ? "Файл прошёл проверку" :
    data.check ? "Проверка не пройдена" : data.id !== "free" ? "Файл ещё не проверен" : "";
  el("record").textContent = [`Попытка № ${data.attempt_no} из ${data.attempts || 1}`,
    languageName(data.language), `версия задания ${data.version}`, checked,
    data.full_solution ? "Решение открыто" : data.hints.length ? `Подсказок открыто — ${data.hints.length}` : "",
    data.reflection ? "Моё объяснение" : "Объяснить результат"].filter(Boolean).join(" · ");
}

export function hardwareControls(el, data, locked) {
  const changed = reflectionChanged(el, data);
  el("hint").disabled = locked || el("hint-list").childElementCount >= data.hint_total;
  el("attempt").disabled = locked;
  el("reflection").readOnly = locked;
  el("reflect").disabled = locked || !changed;
  el("reflected").textContent = changed ? "Есть несохранённый текст" :
    data.reflection ? "Объяснение сохранено. Оно не оценивается автоматически." : "Самооценка, без автопроверки.";
}

export function bindHardware(el, view, sendAction, update) {
  el("hint").addEventListener("click", () => {
    const data = view();
    const list = el("hint-list");
    if (list.childElementCount < data.hints.length) {
      list.replaceChildren(...data.hints.map(s => text("li", s)));
      showHints(el, data);
      update();
    } else sendAction("hint", { level: data.hints.length + 1 });
  });
  el("reflection").addEventListener("input", update);
  el("reflect").addEventListener("click", () => sendAction("save"));
  el("attempt").addEventListener("change", async e => {
    if (!await sendAction("select", { selected: e.target.value })) el("attempt").value = view().attempt_id;
  });
}

export function codePosition(source, line, column) {
  const lines = source.split("\n");
  const row = Math.max(1, Math.min(line || 1, lines.length));
  const prefix = lines.slice(0, row - 1).reduce((sum, line) => sum + line.length + 1, 0);
  // Координаты Python заданы в символах, selectionStart в браузере — в единицах UTF-16.
  return prefix + Array.from(lines[row - 1]).slice(0, Math.max(0, (column || 1) - 1)).join("").length;
}

export function traceText(row) {
  const memory = row.address == null ? "—" : row.write == null
    ? `${address(row.address)} · чтение ${row.read}`
    : `${address(row.address)} · ${row.read} → ${row.write}`;
  const event = { budget: "Граница кадра", WAIT: "Ожидание кадра", HALT: "Завершение" }[row.reason] || "—";
  return [row.step, row.frame, row.line, row.name, bytes(row.bytes),
    `${row.a} → ${row.next_a}`, `${address(row.pc)} → ${address(row.next_pc)}`, memory, event];
}

export function controls(view, code) {
  const status = view.debug?.status;
  const dirty = view.code.replace(/\r\n?/g, "\n") !== code;
  const stale = Boolean(dirty || view.changed);
  const running = status === "running";
  const paused = status === "paused" && !stale;
  return {
    dirty, stale, running,
    step: paused, frame: paused, continue: paused, keys: (running || paused) && !stale,
    pause: running, stop: Boolean(status && status !== "stopped"),
    reset: Boolean(status && status !== "stopped" && !running && !stale),
    save: dirty && !running, assemble: !running, check: !running && view.id !== "free",
    retry: !running, portfolio: !running,
  };
}

function flags() {
  const options = controls(current, field("code").value);
  const note = reflectionChanged(field, current);
  const plan = pairs().some((pair, i) => pair !== (current.pairs?.[i] ?? "unknown"));
  return { ...options, save: options.save || ((plan || note) && !options.running),
    unsaved: options.dirty || note || plan, hint: !options.running, select: !options.running,
    remember: selectedStep != null && !options.running && !options.stale };
}

const comparisons = {
  asm_01_store: "LDI BLUE подобна a = 12. Затем STORE копирует число из регистра в память, как vc.poke(адрес, a). Имя Python a само по себе не связано с регистром.",
  asm_02_sum: "LOAD X читает байт, как a = vc.peek(адрес_X). ADD Y складывает его со вторым байтом и оставляет остаток от деления на 256. STORE заменяет байт по адресу RESULT.",
  asm_03_branch: "JZ проверяет последнее число в A, как if a == 0 в Python. SUB ONE уменьшает A на содержимое ONE. JMP возвращает управление к выбранной метке.",
  asm_04_input: "LOAD читает состояние из памяти клавиатуры, как vc.peek(адрес). WAIT завершает кадр, как vc.vsync(). В следующий раз нужно прочитать клавиши заново.",
  free: "Сначала сопоставьте число в A со значением переменной в Python. Потом найдите в трассе чтение или запись байта, как при vc.peek или vc.poke.",
};

function demo(step) {
  const rows = current.demo;
  demoStep = step;
  field("demo-steps").replaceChildren(...rows.slice(0, step).map((row, i) => {
    const item = document.createElement("li");
    const action = ["Меняется регистр. Буква остаётся белой.",
      "Число скопировано в память. До конца кадра окно показывает прежнюю букву.",
      "Программа завершилась. Теперь в окне синяя буква А."][i];
    item.append(text("code", row.command), " · A = " + row.a + " · цвет в памяти = " + row.colour +
      " · кадр " + row.frame + ". " + action);
    if (current.track === "adult") {
      item.append(" Байты " + bytes(row.bytes) + ". PC после команды " + address(row.pc) + ".");
    }
    return item;
  }));
  field("demo-next").textContent = step === rows.length ? "Сначала" : step ? "Следующий шаг" : "Показать первый шаг";
  field("demo-state").textContent = step ? "Шаг " + step + " из " + rows.length : "Перед началом A = 0, цвет буквы = 7.";
}

function pairs() {
  return Array.from(field("pairs").querySelectorAll("select"), s => s.value);
}

function showPlan(data) {
  const active = data.id === "asm_04_input" && data.stage === "transfer";
  field("key-plan").hidden = !active;
  field("pairs").replaceChildren();
  if (!active) return;
  for (const [i, label] of ["Нет нажатий", "Только влево", "Обе стрелки", "Только вправо"].entries()) {
    const control = text("label", label);
    const select = document.createElement("select");
    select.add(new Option("Пока не знаю", "unknown"));
    for (const value of ["00", "01", "10", "11"]) select.add(new Option(value[0] + " и " + value[1], value));
    select.value = data.pairs?.[i] || "unknown";
    select.addEventListener("change", updateControls);
    control.append(select);
    field("pairs").append(control);
  }
}

export function stepLabel(row) {
  const [, , , , , accumulator, pc, memory] = traceText(row);
  return `Шаг ${row.step}, строка ${row.line} · ${row.name} · A ${accumulator} · PC ${pc}` +
    (row.address == null ? "" : " · " + memory);
}

function renderEvidence(data, action) {
  const fresh = ["open", "retry", "select"].includes(action);
  if (fresh) {
    field("demo").hidden = !data.demo.length;
    const known = data.lessons[0]?.practice || knowsStore();
    field("demo").open = Boolean(data.demo.length && !known && !data.attempt_id);
    if (data.demo.length) demo(0);
    showPlan(data);
    field("older-notes").hidden = !data.older_notes.length;
    field("older-notes").textContent = data.older_notes
      .map(note => `Моё объяснение к версии ${note.version}. ${note.reflection}`).join("\n");
  }
  field("debrief").textContent = data.debrief || "";
  if (data.check?.error && !data.observation) {
    field("observation").textContent = "Сначала исправьте ошибку. В этом запуске наблюдений нет.";
  } else if (data.check?.rows?.length && !data.observation) {
    field("observation").textContent = "Внизу — наблюдения проверки на заданных входах. В отладчике ещё не было шагов.";
  }
  if (data.id === "free" && !data.observation) {
    field("observation").textContent = "Соберите свою программу, выполните шаг и выберите строку трассы для сравнения.";
  }
  if (data.from_blank) {
    field("record").textContent += " · " + (data.check?.passed ? "Цикл проверен с пустого файла" : "Старт с пустого файла");
  }
  if (action !== "poll") {
    field("notes").hidden = !data.snapshots.length;
    field("notes-list").replaceChildren(...data.snapshots.map(row =>
      text("li", stepLabel(row) + (row.source !== data.sha256 ? " · прежний код" : ""))));
  }
}

export function actionPayload(view, action, code, pressed) {
  const { id, track, stage, sha256, debug } = view;
  const payload = { action, id, track, stage };
  if (debugActions.includes(action)) {
    return { ...payload, run_id: debug.run_id, seq: debug.seq + 1, keys: [...pressed] };
  }
  return { ...payload, code, sha256 };
}

function syncScroll() {
  field("highlight").scrollTop = field("line-numbers").scrollTop = field("code").scrollTop;
}

function cursor() {
  const editor = field("code");
  const prefix = editor.value.slice(0, editor.selectionStart);
  const column = Array.from(prefix.slice(prefix.lastIndexOf("\n") + 1)).length + 1;
  field("cursor").textContent = `Строка ${prefix.split("\n").length}, столбец ${column}`;
}

function highlight(scroll = false) {
  const editor = field("code");
  const count = editor.value.split("\n").length;
  const lines = field("line-numbers");
  if (lines.dataset.count !== String(count)) {
    lines.textContent = Array.from({ length: count }, (_, n) => n + 1).join("\n");
    lines.dataset.count = count;
  }
  const debug = current.debug;
  const trace = debug?.trace.find(row => row.step === selectedStep);
  const line = sourceError?.line || (!flags().stale && (trace?.line || debug?.line));
  const marker = field("highlight");
  marker.replaceChildren();
  editor.removeAttribute("aria-invalid");
  if (line && line <= count) {
    const row = text("span", "\u00a0");
    row.classList.toggle("error", !!sourceError);
    if (sourceError) editor.setAttribute("aria-invalid", "true");
    marker.append("\n".repeat(line - 1), row, "\n".repeat(count - line));
    if (scroll) {
      const height = parseFloat(getComputedStyle(editor).lineHeight);
      const top = (line - 1) * height;
      if (top < editor.scrollTop || top + height > editor.scrollTop + editor.clientHeight - 20) {
        editor.scrollTop = Math.max(0, top - 2 * height);
      }
    }
  }
  syncScroll();
  cursor();
}

function showError(message, detail = null, reload = false) {
  sourceError = detail;
  field("error").hidden = !message;
  field("location").hidden = !detail?.line;
  field("reload").hidden = !reload;
  field("error-text").textContent = detail?.line
    ? `Строка ${detail.line}, столбец ${detail.column || 1}. ${message}` : message;
  if (message) field("error").scrollIntoView({ block: "nearest" });
}

function updateControls() {
  const locked = Boolean(pending || loading);
  $("cpu").setAttribute("aria-busy", String(locked));
  for (const id of ["lesson", "practice", "transfer", "back", "reload"]) field(id).disabled = locked;
  if (!current) return;
  const options = flags();
  hardwareControls(field, current, locked || options.running);
  field("forecast").disabled = locked || options.running;
  field("key-plan").disabled = Boolean(current.pairs_locked);
  field("example").disabled = locked || options.running;
  const { debug, check, stage } = current;
  for (const id of [...fileActions, ...debugActions.filter(key => key !== "keys")]) {
    field(id).disabled = locked || !options[id];
  }
  field("input").disabled = locked || !options.keys;
  field("code").readOnly = locked || options.running;
  field("file-status").textContent = locked ? "Обрабатываю…" : options.unsaved ? "Есть несохранённые изменения" : "Сохранено";
  field("stale").hidden = !debug || !options.stale;
  field("check-stale").hidden = !check || !options.dirty;
  field("next").hidden = !check?.passed || options.dirty || stage !== "practice";
  field("next").disabled = locked;
  field("trace").inert = options.stale;
  field("current").hidden = selectedStep == null || options.stale;
  field("trace-selection").hidden = field("current").hidden;
  field("remember").hidden = field("current").hidden;
  const saved = current.snapshots.some(row => row.run_id === debug?.run_id && row.step === selectedStep);
  field("remember").disabled = locked || !options.remember || saved;
  field("remember").textContent = saved ? "Шаг сохранён" : "Сохранить этот шаг";
  for (const button of field("input").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(keys.has(Number(button.value))));
  }
}

function renderTask() {
  const { id, title, stage, track, lessons, operations, explanation, instruction } = current;
  const free = id === "free";
  field("title").textContent = title;
  field("lesson").replaceChildren(...lessons.filter(item => item.id !== "free")
    .map((item, index) => new Option(`${index + 1}. ${item.title}`, item.id)), new Option("Своя программа", "free"));
  field("lesson").value = id;
  field("stages").hidden = field("check").hidden = free;
  const lesson = lessons.find(item => item.id === id);
  field("back").textContent = lesson?.after ? "К уроку" : "К курсу";
  for (const step of ["practice", "transfer"]) field(step).setAttribute("aria-pressed", String(stage === step));
  field("progress").textContent = lesson?.transfer ? "Новая задача решена" : lesson?.practice ? "Практика выполнена" : "";
  field("instruction").textContent = instruction;
  field("focus").textContent = current.focus;
  field("compare").textContent = comparisons[id];
  field("example").hidden = !free;
  field("retry").textContent = free ? "Новый пустой файл" : "Новая попытка";
  field("reflection-question").textContent = free
    ? "Моя самооценка. Что я ввёл, чего ожидал и что получил? Какой адрес и какая команда это объясняют?"
    : "Моё объяснение. Какая команда изменила результат и почему?";
  field("explanation").textContent = explanation;
  field("interpreter").hidden = id !== "asm_03_branch";
  field("about").open = track === "adult";
  field("hints").hidden = !current.hint_total;
  const operands = { address: "адрес", value: "число", byte: "число", target: "метка", label: "метка", none: "" };
  field("operations").tBodies[0].replaceChildren(...operations.map(op => {
    const row = document.createElement("tr");
    row.append(text("th", `${op.name} ${operands[op.operand] ?? op.operand ?? ""}`),
      text("td", hex(op.opcode)), text("td", op.description));
    return row;
  }));
  const task = id + (stage === "transfer" ? "_transfer" : "");
  field("commands").textContent = "vcomputer run main.asm" +
    (free ? "" : `\nvcomputer check ${task} --script main.asm --json`);
}

function renderRegisters(debug) {
  field("status").textContent = debug ? statusNames[debug.status] : "Ожидает сборки";
  field("guide").textContent = !debug
    ? "Нажмите «Собрать». Затем нажмите «Шаг», чтобы выполнить одну команду."
    : debug.status === "paused" ? "Синяя строка выполнится следующей. Как изменится A или память после шага?"
      : debug.status === "running" ? "Нажмите «Пауза», чтобы разобрать команды."
        : "Разберите выполненные команды ниже или начните программу сначала.";
  for (const [id, value] of [["a", debug?.a], ["pc", debug?.pc]]) {
    field(id).textContent = value ?? "—";
    if (value != null) field(id).append(text("small", id === "pc" ? address(value) : hex(value)));
  }
  field("steps").textContent = debug?.steps ?? "—";
  field("counter").textContent = debug?.frame ?? "—";
  field("bytes").textContent = debug?.bytes.length
    ? `Следующая команда · строка ${debug.line} · байты в шестнадцатеричной записи: ${bytes(debug.bytes)}` : "";
  field("cells").hidden = !debug;
  field("memory-note").hidden = !debug;
  field("cells").replaceChildren(...(debug?.cells || []).map(cell => {
    const wrapper = document.createElement("div");
    const symbol = text("b", cell.char);
    symbol.style.color = cell.color;
    symbol.style.backgroundColor = cell.background;
    symbol.setAttribute("aria-hidden", "true");
    const sign = cell.char.trim() ? `«${cell.char}»` : `Код ${cell.char.charCodeAt(0)}`;
    wrapper.append(symbol, text("small", `${address(cell.address)} · ${sign} · цвет ${cell.fg}, фон ${cell.bg}`));
    return wrapper;
  }));
  field("watch").hidden = !debug?.watch.length;
  field("watch").tBodies[0].replaceChildren(...(debug?.watch || []).map(item => {
    const row = document.createElement("tr");
    row.append(text("th", item.name), text("td", address(item.address)), text("td", `${item.value} (${hex(item.value)})`));
    return row;
  }));
}

function markTrace(step, focus = false) {
  const rows = field("trace").tBodies[0].rows;
  const selected = current.debug?.trace.find(row => row.step === step);
  selectedStep = selected?.step ?? null;
  for (const [index, row] of Array.from(rows).entries()) {
    const active = selectedStep === Number(row.dataset.step);
    row.setAttribute("aria-current", String(active));
    const button = row.querySelector("button");
    button.tabIndex = active || (!selected && index === rows.length - 1) ? 0 : -1;
    if (focus && active) button.focus();
  }
  field("trace-selection").textContent = selected
    ? stepLabel(selected) + ". Выделена строка в коде. Регистры выше показывают последнее состояние." : "";
  updateControls();
  highlight(true);
}

function renderTrace(debug) {
  const trace = debug?.trace || [];
  const evicted = debug?.evicted || 0;
  field("trace").hidden = !trace.length;
  field("trace-notice").textContent = trace.length
    ? (evicted ? `Ранних шагов вне истории — ${evicted}. ` : "") +
      "Выберите строку, чтобы найти команду в программе. В таблице работают стрелки вверх и вниз."
    : "После первого шага здесь появятся команды и изменения регистров.";
  field("trace").tBodies[0].replaceChildren(...trace.map(row => {
    const tr = document.createElement("tr");
    tr.dataset.step = row.step;
    traceText(row).forEach((value, index) => {
      const cell = document.createElement(index ? "td" : "th");
      if (index === 2) {
        const button = text("button", value);
        button.type = "button";
        button.setAttribute("aria-label", `Шаг ${row.step}, строка ${row.line}, ${row.name}`);
        cell.append(button);
      } else cell.textContent = value;
      tr.append(cell);
    });
    return tr;
  }));
  markTrace(selectedStep);
  if (selectedStep == null) field("trace-scroll").scrollTop = field("trace-scroll").scrollHeight;
}

function render(data, action) {
  const fresh = ["open", "retry", "select"].includes(action);
  if (fresh || current?.debug?.run_id !== data.debug?.run_id || debugActions.includes(action)) selectedStep = null;
  current = data;
  if (fresh) {
    field("content").hidden = false;
    field("code").value = current.code;
    renderTask();
  }
  keys = new Set(data.debug?.keys || []);
  renderHardware(field, data, action);
  renderEvidence(data, action);
  if (action === "check") hooks?.onChecked?.();
  field("saved").textContent = action === "portfolio" && data.project_id
    ? "Копия сохранена. Найдите её в разделе «Мои проекты»." : "";
  const check = data.check;
  field("verification").hidden = !check;
  field("check-message").textContent = check?.message || "";
  field("check-message").className = check?.passed ? "success" : "error";
  renderObservations(field("check-table"), check?.rows || []);
  const error = (["check", "assemble", "open"].includes(action) && check?.error) ||
    (!data.changed && data.debug?.error);
  showError(error?.message || "", error || null);
  renderRegisters(data.debug);
  renderTrace(data.debug);
  if (action === "check" && !error) {
    renderTask();
    field("check-title").focus();
  } else if (fresh && !error) field("title").focus();
}

async function readView({ id, stage, track }) {
  const query = new URLSearchParams({ track });
  if (id) {
    query.set("id", id);
    query.set("stage", stage || "practice");
  }
  return request("/api/cpu?" + query);
}

function poll() {
  clearTimeout(timer);
  if (current?.debug?.status !== "running" || state.view !== "cpu" || state.offline) return;
  const previous = current;
  timer = setTimeout(async () => {
    try {
      const data = await readView(previous);
      if (previous !== current || pending || loading) return;
      if (data.debug?.run_id !== previous.debug.run_id) throw new Error("Сеанс выполнения изменился. Откройте программу снова.");
      render(data, "poll");
      poll();
    } catch (error) {
      if (previous === current && !pending) showError(error.message, null, true);
    }
  }, 300);
}

async function send(action, pressed = keys, extra = {}) {
  if (pending || loading || !current || !flags()[action]) return false;
  if (["retry", "select"].includes(action) && flags().unsaved && !await send("save")) return false;
  clearTimeout(timer);
  const body = { ...actionPayload(current, action, field("code").value, pressed),
    attempt_id: current.attempt_id, ...extra };
  if (!debugActions.includes(action) && !["retry", "select"].includes(action)) {
    if (reflectionChanged(field, current)) {
      body.reflection = field("reflection").value;
      body.previous_reflection = current.reflection;
    }
    if (current.options.length) {
      body.prediction = field("choices").querySelector("input:checked")?.value || "unknown";
    }
    if (!field("key-plan").hidden && !current.pairs_locked) body.pairs = pairs();
  }
  pending = request("/api/cpu", "POST", body);
  updateControls();
  try {
    const data = await pending;
    render(data, action);
    return true;
  } catch (error) {
    showError(error.message);
    return false;
  } finally {
    pending = null;
    updateControls();
    poll();
  }
}

export async function leaveCpu() {
  if (loading || pending) return false;
  if (current && flags().running && !await send("pause")) return false;
  if (current && flags().unsaved && !await send("save")) return false;
  clearTimeout(timer);
  current = null;
  return true;
}

export async function openCpu(id, stage = "practice", { replace = false } = {}) {
  if (!await leaveCpu()) {
    if (current) field("lesson").value = current.id;
    return false;
  }
  loading = true;
  route = { id, stage, track: state.track };
  field("content").hidden = true;
  field("title").textContent = "Загружаю программу…";
  showError("");
  updateControls();
  try {
    const data = await readView(route);
    render(data, "open");
    hooks.onRoute(`#/cpu/${data.id}/${data.stage}`, replace);
    return true;
  } catch (error) {
    field("title").textContent = "Не удалось открыть программу";
    showError(error.message, null, true);
    return false;
  } finally {
    loading = false;
    updateControls();
    poll();
  }
}

export function bindCpuEvents(callbacks) {
  hooks = callbacks;
  field("lesson").addEventListener("change", event => openCpu(event.target.value));
  for (const stage of ["practice", "transfer"]) {
    field(stage).addEventListener("click", () => openCpu(current.id, stage));
  }
  field("back").addEventListener("click", () => hooks.onBack(current?.lessons.find(item => item.id === current.id)?.after));
  field("next").addEventListener("click", () => openCpu(current.id, "transfer"));
  field("reload").addEventListener("click", () => openCpu(route.id, route.stage));
  field("example").addEventListener("click", () => send("retry", keys, { example: true }));
  field("demo-next").addEventListener("click", () => demo((demoStep + 1) % (current.demo.length + 1)));
  field("demo-back").addEventListener("click", () => {
    field("demo").open = false;
    field("code").focus();
  });
  field("remember").addEventListener("click", () => send("remember", keys, {
    run_id: current.debug.run_id, seq: current.debug.seq, step: selectedStep,
  }));
  for (const action of [...fileActions, ...debugActions.filter(action => action !== "keys")]) {
    field(action).addEventListener("click", () => send(action));
  }
  bindHardware(field, () => current, (action, extra) => send(action, keys, extra), updateControls);
  const editor = field("code");
  editor.addEventListener("input", () => {
    showError("");
    field("saved").textContent = "";
    updateControls();
    highlight();
  });
  editor.addEventListener("scroll", syncScroll);
  editor.addEventListener("selectionchange", cursor);
  editor.addEventListener("keydown", event => {
    if (event.ctrlKey || event.metaKey) {
      if (event.code === "KeyS") {
        event.preventDefault();
        send("save");
      } else if (event.key === "Enter") {
        event.preventDefault();
        send("assemble");
      }
    }
  });
  field("location").addEventListener("click", () => {
    const position = codePosition(editor.value, sourceError.line, sourceError.column);
    editor.focus();
    editor.setSelectionRange(position, position);
    highlight(true);
  });
  for (const button of field("input").querySelectorAll("button")) {
    button.addEventListener("click", () => {
      const key = Number(button.value);
      const pressed = new Set(keys);
      if (pressed.has(key)) pressed.delete(key);
      else pressed.add(key);
      send("keys", pressed);
    });
  }
  field("trace").addEventListener("click", event => {
    const row = event.target.closest("tr[data-step]");
    if (row && !flags().stale) markTrace(Number(row.dataset.step), true);
  });
  field("trace").addEventListener("keydown", event => {
    const row = event.target.closest("tr[data-step]");
    if (row && ["ArrowUp", "ArrowDown"].includes(event.key)) {
      event.preventDefault();
      const neighbor = event.key === "ArrowUp" ? row.previousElementSibling : row.nextElementSibling;
      if (neighbor) markTrace(Number(neighbor.dataset.step), true);
    }
  });
  field("current").addEventListener("click", () => {
    markTrace(null);
    editor.focus();
  });
  window.addEventListener("beforeunload", event => {
    if (current && flags().unsaved) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}
