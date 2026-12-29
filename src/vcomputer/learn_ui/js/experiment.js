import { $ } from "./dom.js";
import { request, state } from "./api.js";
import { skillApplications } from "./catalog.js";

const stages = { predict: "1. Прогноз", practice: "2. Практика", transfer: "3. Новая задача" };
const choices = { left: "только А", right: "только Б", both: "обе буквы", unknown: "пока не знаю" };
const addresses = ["Код, младший", "Код, старший", "Цвет буквы", "Фон"];
const baseColors = [
  "#000000", "#1d2b53", "#7e2553", "#008751", "#ab5236", "#5f574f", "#c2c3c7", "#fff1e8",
  "#ff004d", "#ffa300", "#ffec27", "#00e436", "#29adff", "#83769c", "#ff77a8", "#ffccaa",
];
let current = null;
let busy = false;
let saving = null;
let saveTimer;

const editor = () => $("experiment-code");
const dialog = () => $("experiment-dialog");
const selected = () => dialog().querySelector('input[name="experiment-prediction"]:checked')?.value;
const dirty = () => current && !current.unavailable && editor().value !== current.code.replace(/\r\n?/g, "\n");
const hex = (n) => `0x${n.toString(16).toUpperCase()}`;
const text = (tag, value) => {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
};

function color(index) {
  if (index < 16) return baseColors[index];
  const n = index - 16;
  const rgb = index < 232
    ? [Math.floor(n / 36), Math.floor(n / 6) % 6, n % 6].map((v) => v * 51)
    : Array(3).fill(8 + (index - 232) * 10);
  return `rgb(${rgb.join(",")})`;
}

export function instruction({ stage, col, row, cols, track, target_name, target_color }) {
  const adult = track === "adult";
  if (stage === "predict") {
    return adult
      ? "Исходно обе буквы белые. Команда vc.poke записывает один байт по указанному адресу. Как изменится экран после последней строки?"
      : "На экране две белые буквы. Посмотрите на последнюю строку. Какая буква станет красной? Выберите ответ, затем проверьте его.";
  }
  const practice = stage === "practice";
  const where = practice ? "левой буквы А" : "правой буквы Б";
  const description = adult
    ? `Измените только фон ${where} в клетке (${col + (practice ? 0 : 1)}, ${row}). Число клеток в строке — ${cols}. Остальные семь байтов должны сохраниться.`
    : `Сделайте фон ${where} ${practice ? "голубым" : "зелёным"}. Обе буквы должны остаться белыми. Не меняйте соседнюю клетку.`;
  return `${description} Добавьте строку внизу программы. Используйте vc.${target_name} (${target_color}).`;
}

export function byteRows({ stage, result, address }) {
  if (!result?.comparable || result.before?.length !== 8 || result.after?.length !== 8) return [];
  const transfer = stage === "transfer" && !result.passed;
  return result.before.map((before, offset) => ({
    offset, address: transfer ? null : address + offset, name: addresses[offset % 4],
    before, after: result.after[offset], changed: before !== result.after[offset],
    mismatch: (!transfer || before !== result.after[offset]) && result.mismatches.includes(offset),
  }));
}

export function predictionFeedback({ stage, result }) {
  if (stage !== "predict" || !result?.prediction) return "";
  const answer = `Ваш прогноз — ${choices[result.prediction]}.`;
  if (!result.passed || result.prediction === "unknown") return answer;
  return `${answer} ${result.prediction === "right" ? "Прогноз подтвердился." : "Сравните прогноз с изменённым байтом."}`;
}

export function explanation({ stage, result, track, row, col, cols, address, observation }, changes) {
  if (stage === "predict" && result.passed && !observation?.correct) {
    return "Сравните столбцы до и после записи. Найдите строку с двумя разными числами. " +
      "Какому байту из восьми она соответствует?";
  }
  if (stage === "transfer" && !result.passed) {
    return "Сравните обе клетки в таблице. Проверьте, сколько столбцов теперь в строке и какой байт отвечает за фон.";
  }
  const parts = [changes.length ? `Изменения от начала пары — ${changes.join(", ")}.` : "Все восемь байтов остались прежними."];
  if (stage === "predict" && result.passed) {
    parts.push("У буквы А четыре байта. Ещё два байта задают код Б. Поэтому по адресу VIDEO0 + 6 находится цвет Б. " +
      "Что изменилось бы при записи на один байт правее?");
  }
  if (stage === "practice" && result.passed) {
    parts.push("У первой буквы поменялся только фон. Сравните с предыдущим байтом. " +
      "Какое число сохранило букву белой?");
  }
  if (stage === "transfer") {
    const position = row * cols + col + 1;
    parts.push(`До буквы Б — ${row} × ${cols} + ${col + 1} = ${position} клеток. ` +
      `На каждую отведено 4 байта. Фон идёт четвёртым, его смещение внутри клетки равно 3. ` +
      `От начала пары это +7. Адрес фона Б = VIDEO0 + ${position * 4 + 3} = ${hex(address + 7)}.`);
    parts.push("Опыт завершён. Объясните вслух, что изменилось и какие байты остались прежними. Программа проверила байты. Ваше объяснение она не оценивала.");
  }
  if (track === "adult") {
    parts.push("Кириллическая А имеет код 16 + 256 × 4 = 1040. " +
      "Латинская A выглядит похоже, но её код 65 хранится в байтах 65 и 0.");
  }
  return parts.join(" ");
}

function drawPair(label, values) {
  const pair = document.createElement("div");
  pair.append(text("span", label));
  for (const i of [0, 4]) {
    const code = values[i] + 256 * values[i + 1];
    const cell = document.createElement("div");
    const fg = values[i + 2], bg = values[i + 3];
    const letter = text("b", String.fromCharCode(code));
    letter.style.color = color(fg);
    letter.style.backgroundColor = color(bg);
    letter.setAttribute("aria-hidden", "true");
    const symbol = code > 32 ? `«${letter.textContent}»` : `Код ${code}`;
    cell.append(letter, text("small", `${symbol} · цвет ${fg}, фон ${bg}`));
    pair.append(cell);
  }
  $("experiment-screen").append(pair);
}

function drawBytes(rows) {
  const container = $("experiment-bytes");
  container.replaceChildren();
  for (const start of [0, 4]) {
    const table = document.createElement("table");
    const column = current.col + start / 4;
    table.createCaption().textContent = `Клетка (${column}, ${current.row}) · ${start ? "Б" : "А"}`;
    const header = table.createTHead().insertRow();
    const relativeOnly = rows[start].address === null;
    for (const name of [relativeOnly ? "От А" : "Адрес", "Значение", "До", "После"]) header.append(text("th", name));
    const body = table.createTBody();
    for (const byte of rows.slice(start, start + 4)) {
      const tr = body.insertRow();
      tr.dataset.offset = byte.offset;
      tr.classList.toggle("changed", byte.changed);
      tr.classList.toggle("mismatch", byte.mismatch);
      const relative = `+${byte.offset}`;
      const address = !relativeOnly && current.track === "adult" ? hex(byte.address) : relative;
      const th = text("th", address);
      th.scope = "row";
      if (!relativeOnly) th.title = `${hex(current.address)} ${relative} = ${hex(byte.address)}`;
      const field = text("td", byte.name);
      if (byte.changed) field.append(text("small", "изменён"));
      if (byte.mismatch) field.append(text("small", "проверьте"));
      tr.append(th, field, text("td", byte.before), text("td", byte.after));
    }
    container.append(table);
  }
}

function renderObservation() {
  const choice = current.observation;
  for (const button of $("experiment-offsets").children) {
    button.setAttribute("aria-pressed", String(Number(button.value) === choice?.offset));
  }
  $("experiment-observation").textContent = !choice ? "" : choice.correct
    ? "Верно. Изменился цвет второй буквы, а её код остался прежним."
    : "В этой ячейке числа до и после совпадают. Сравните другие строки.";
}

export function decodeByte(data, offset) {
  const { col, row, cols, result } = data;
  const byte = byteRows(data)[offset];
  if (!byte || !result.passed || !Number.isInteger(offset)) return [];
  const index = Math.floor(offset / 4);
  const start = index * 4;
  const x = col + index;
  const position = (row * cols + x) * 4 + offset % 4;
  const symbol = (values) => values[start] + 256 * values[start + 1];
  const code = symbol(result.after);
  const readable = (number) => number + " (" + hex(number) + ")";
  return [
    `Страница 0 видна на экране. Клетка (${x}, ${row}) содержит «${String.fromCharCode(code)}».`,
    `Адрес байта = VIDEO0 + (${row} × ${cols} + ${x}) × 4 + ${offset % 4} = VIDEO0 + ${position} = ${readable(byte.address)}.`,
    `${byte.name}. Было ${readable(byte.before)}, стало ${readable(byte.after)}.`,
    `Код буквы = ${result.after[start]} + 256 × ${result.after[start + 1]} = ${readable(code)}. ` +
      `Цвет буквы ${result.after[start + 2]}, фон ${result.after[start + 3]}.`,
  ];
}

function showByte() {
  const offset = Number($("experiment-byte").value);
  $("experiment-decoded").replaceChildren(...decodeByte(current, offset).map(line => text("p", line)));
}

function renderProgress() {
  const { completed, observed } = current;
  renderExperimentProgress("experiment", current, [
    ["Прогноз и запуск", completed.includes("predict")],
    ["Найден изменившийся байт", observed],
    ["Изменён фон первой буквы", completed.includes("practice")],
    ["Решена новая задача", completed.includes("transfer")],
  ]);
}

export function renderExperimentProgress(prefix, data, steps) {
  const { folders, previous } = data;
  const field = (name) => $(`${prefix}-${name}`);
  field("milestones").replaceChildren(...steps.map(([name, done]) =>
    text("li", name + (done ? " — готово" : " — пока не отмечено"))));
  const routes = { junior: "Детский маршрут", adult: "Взрослый маршрут" };
  field("folders").replaceChildren(...Object.entries(folders).map(([track, path]) =>
    text("p", routes[track] + " · " + path)));
  field("previous").replaceChildren(...previous.map(row =>
    text("p", [`Прежние условия v${row.version}`, routes[row.track], stages[row.stage],
      new Date(row.finished_at).toLocaleDateString("ru-RU"), row.passed ? "Выполнено" : "Не выполнено",
      row.message].join(" · "))));
  const applications = skillApplications(data.applications, data.skill_id);
  field("applications").replaceChildren(...applications.map((application) => {
    const item = text("li", application.text);
    item.dataset.changed = application.changed;
    return item;
  }));
  field("applications").hidden = !applications.length;
}

function renderResult() {
  const { result, stage } = current;
  const rows = byteRows(current);
  $("experiment-before").hidden = Boolean(result);
  $("experiment-result").hidden = !result;
  $("experiment-screen").replaceChildren();
  $("experiment-bytes").replaceChildren();
  const inspect = $("experiment-inspect");
  inspect.open = false;
  inspect.hidden = !result?.passed || !rows.length;
  $("experiment-byte").replaceChildren();
  $("experiment-decoded").replaceChildren();
  if (!result) {
    for (const id of ["message", "details", "verdict", "explanation", "run-id"]) {
      $(`experiment-${id}`).textContent = "";
    }
    drawPair("Исходные буквы", [16, 4, 7, 0, 17, 4, 7, 0]);
    $("experiment-orientation").textContent = stage === "transfer"
      ? "Сетка изменилась. Сначала найдите начало нужной клетки. Отсчитайте байты в ней от нуля."
      : "Адрес первого байта А — VIDEO0. Считаем от нуля. Цвет буквы А лежит по адресу VIDEO0 + 2. После четырёх байтов А начинаются байты Б.";
    return;
  }
  $("experiment-message").textContent = result.message;
  $("experiment-message").className = result.passed ? "success" : "error";
  $("experiment-details").hidden = !result.details;
  $("experiment-details").textContent = result.details || "";
  $("experiment-verdict").textContent = predictionFeedback(current);
  $("experiment-run-id").textContent = `Запуск ${result.run_id} · Условия v${current.version}`;
  if (!rows.length) {
    $("experiment-explanation").textContent = "Сопоставимых снимков нет. Проверьте программу и запустите её ещё раз.";
    return;
  }
  drawPair(result.before_source, result.before);
  drawPair(result.after_source, result.after);
  drawBytes(rows);
  if (!inspect.hidden) {
    const picker = $("experiment-byte");
    for (const byte of rows) {
      picker.add(new Option(`${byte.offset} · ${byte.offset < 4 ? "А" : "Б"} · ${byte.name}`, byte.offset));
    }
    picker.selectedIndex = rows.findIndex(row => row.changed);
    showByte();
  }
  renderExplanation(rows);
  $("experiment-run-id").textContent += ` · Конец программ, кадры ${result.before_frame} и ${result.after_frame}.`;
}

function renderExplanation(rows) {
  const changes = rows.filter((item) => item.changed).map((item) => `+${item.offset}`);
  $("experiment-explanation").textContent = explanation(current, changes);
}

export function allowedAction(attempt, action) {
  return !attempt?.unavailable || ["open", "close", "select", "retry", "restart"].includes(action);
}

function updateControls() {
  const unavailable = Boolean(current.unavailable);
  const waiting = !unavailable && current.active && current.running;
  const locked = Boolean(busy || waiting);
  const blocked = locked || unavailable;
  const predict = current.stage === "predict";
  const needsPrediction = predict && (!selected() || selected() !== current.prediction);
  const changed = Boolean(current.result && (dirty() || current.changed_after_run));
  const passed = current.result?.passed && !changed && !needsPrediction;
  $("experiment-observe").hidden = !predict || !passed;
  for (const button of $("experiment-offsets").children) button.disabled = blocked;
  const last = current.stage === "transfer";
  $("experiment-changed").hidden = !changed;
  $("experiment-status").textContent = unavailable ? "Файл попытки недоступен" : waiting ? "Жду результат запущенного опыта…"
    : saving ? "Сохраняю…" : dirty() ? "Есть несохранённые изменения" : "Сохранено";
  $("experiment-save").disabled = blocked || !dirty();
  $("experiment-predict").hidden = !predict;
  $("experiment-predict").disabled = blocked || !selected() || !needsPrediction;
  $("experiment-predict").textContent = predict && !needsPrediction ? "Прогноз сохранён" : "Сохранить прогноз";
  $("experiment-run").disabled = blocked || needsPrediction;
  $("experiment-next").hidden = !passed || last;
  $("experiment-next").textContent = predict ? "Изменить фон буквы" : "Решить новую задачу";
  $("experiment-finish").hidden = !passed || !last;
  $("experiment-apply").hidden = !passed || !last;
  $("experiment-projects").disabled = blocked;
  editor().disabled = unavailable;
  editor().readOnly = blocked;
  $("experiment-forecast").disabled = blocked;
  $("experiment-hint").disabled = blocked || current.hints_used >= 3;
  for (const name of ["close", "attempt", "next", "finish", "retry", "restart"]) {
    $(`experiment-${name}`).disabled = locked || !allowedAction(current, name === "attempt" ? "select" : name);
  }
  dialog().setAttribute("aria-busy", String(locked));
}

function renderHints() {
  const used = current.hints_used || 0;
  $("experiment-hints").hidden = current.stage !== "practice";
  $("experiment-hint").textContent = used >= 3 ? "Все подсказки открыты" : `Подсказка ${used + 1} из 3`;
  const list = $("experiment-hint-list");
  list.replaceChildren(...(current.hints || []).map((hint) => text("li", hint)));
}

function renderAttempt() {
  const { stage, track, width, height, cols, col, row, address, prediction, attempts } = current;
  dialog().dataset.stage = stage;
  dialog().dataset.attempt = current.attempt_id;
  renderProgress();
  renderObservation();
  $("experiment-step").textContent = `ОПЫТ С ПАМЯТЬЮ · ${stages[stage]}`;
  $("experiment-title").textContent = stage === "predict" ? "Какая буква поменяет цвет?"
    : stage === "practice" ? "Измените фон одной буквы" : "Найдите клетку на другом экране";
  $("experiment-instruction").hidden = Boolean(current.unavailable);
  $("experiment-layout").hidden = Boolean(current.unavailable);
  $("experiment-unavailable").hidden = !current.unavailable;
  $("experiment-unavailable").textContent = current.unavailable
    ? `${current.unavailable} Нажмите «Новая попытка», чтобы открыть новую заготовку.` +
      (attempts.length > 1 ? " Можно также выбрать другую работу в списке «Ваши попытки»." : "")
    : "";
  const picker = $("experiment-attempt");
  picker.replaceChildren();
  $("experiment-history").hidden = attempts.length < 2;
  attempts.forEach((item, index) => {
    const label = `${stages[item.stage]} · попытка ${attempts.length - index}${item.passed ? " · пройдена" : ""}`;
    picker.append(new Option(label, item.attempt_id, false, item.active));
  });
  $("experiment-restart").hidden = stage === "predict" && !current.unavailable;
  editor().value = current.code;
  if (current.unavailable) {
    updateControls();
    return;
  }
  $("experiment-instruction").textContent = instruction(current);
  $("experiment-geometry").textContent = `${width} × ${height} · столбцов ${cols} · А (${col}, ${row}) и Б (${col + 1}, ${row})`;
  $("experiment-address").open = track === "adult";
  $("experiment-formula").textContent =
    "Счёт идёт от нуля. Адрес клетки = VIDEO0 + (строка × число столбцов + столбец) × 4. " +
    (stage === "transfer" ? "" : `Начало А — ${hex(address)}. `) +
    "Первые два байта задают символ, третий — цвет буквы, четвёртый — фон. Значения 7 и 0 означают белый и чёрный.";
  $("experiment-forecast").hidden = stage !== "predict";
  for (const input of dialog().querySelectorAll('input[name="experiment-prediction"]')) {
    input.checked = prediction === input.value;
  }
  renderHints();
  renderResult();
  updateControls();
}

function showError(error) {
  const notice = $(dialog().open ? "experiment-error" : "experiment-load-error");
  notice.textContent = error.message;
  notice.hidden = false;
  notice.scrollIntoView({ block: "nearest" });
}

function showDialog() {
  renderAttempt();
  if (!dialog().open) dialog().showModal();
  dialog().scrollTop = 0;
  $("experiment-title").focus({ preventScroll: true });
  if (current.active && current.running && !current.unavailable) pollExperiment(current);
}

function showComparison() {
  $("experiment-result").focus({ preventScroll: true });
  $("experiment-display").scrollIntoView({ block: "start" });
}

export function sameAttempt(previous, incoming) {
  return incoming.active && previous.track === incoming.track && previous.attempt_id === incoming.attempt_id;
}

function changedElsewhere() {
  dialog().close();
  current = null;
  showError(new Error("Опыт изменён в другой вкладке. Откройте его заново, чтобы увидеть текущую попытку."));
}

// После F5 сервер может заканчивать предыдущий запуск. Только читаем состояние.
function pollExperiment(attempt) {
  window.setTimeout(async () => {
    if (current !== attempt || !dialog().open) return;
    try {
      const data = await request(`/api/experiment?track=${encodeURIComponent(attempt.track)}`);
      if (current !== attempt || !dialog().open) return;
      if (!sameAttempt(attempt, data)) return changedElsewhere();
      if (data.running && !data.unavailable) return pollExperiment(attempt);
      current = data;
      renderAttempt();
      if (data.unavailable) return;
      if (data.result) showComparison();
      else showError(new Error("Результат не сохранился. Проверьте код и запустите опыт ещё раз."));
    } catch (error) {
      if (current !== attempt || !dialog().open) return;
      current.running = false;
      updateControls();
      showError(error);
    }
  }, 600);
}

export function offerExperiment() {
  $("experiment-entry").hidden = false;
  $("experiment-offer").hidden = false;
}

export async function loadExperiment(id, track) {
  const available = state.units.find(unit => unit.id === id)?.experiments?.includes("two_letters");
  $("experiment-entry").hidden = true;
  if (dialog().open || !available) return;
  current = null;
  $("experiment-open").disabled = true;
  $("experiment-offer").hidden = true;
  $("experiment-load-error").hidden = true;
  try {
    const data = await request(`/api/experiment?track=${encodeURIComponent(track)}`);
    if (state.active !== id || state.track !== track) return;
    current = data;
    $("experiment-entry").hidden = !data.available || (
      id === "python_01_start" && !data.offered && !data.attempts.length
    );
    if (data.offered && id === "python_01_start") offerExperiment();
    if (data.active && data.available && location.hash !== "#/portfolio") showDialog();
  } catch (error) {
    if (state.active !== id || state.track !== track) return;
    $("experiment-entry").hidden = false;
    showError(error);
  } finally {
    $("experiment-open").disabled = false;
  }
}

function post(action, fields = {}) {
  return request("/api/experiment", "POST", {
    track: current.track, attempt_id: current.attempt_id, action, ...fields,
  });
}

// Сохранение не заменяет текст в поле. Пока сервер отвечал, ученик мог продолжить печатать.
async function saveDraft() {
  if (saving) await saving;
  if (!dirty()) return;
  saving = post("save", { code: editor().value, sha256: current.sha256 });
  updateControls();
  try {
    current = await saving;
    $("experiment-error").hidden = true;
  } finally {
    saving = null;
    updateControls();
  }
}

async function act(action, fields = {}) {
  if (busy || (current?.active && current.running && !current.unavailable)) return;
  if (!current) {
    await loadExperiment(state.active, state.track);
    if (!current || dialog().open) return;
  }
  if (!allowedAction(current, action)) return;
  const prediction = current.prediction;
  busy = true;
  clearTimeout(saveTimer);
  $("experiment-open").disabled = true;
  $("experiment-error").hidden = true;
  $("experiment-load-error").hidden = true;
  if (dialog().open) updateControls();
  try {
    if (saving) await saving;
    if (action !== "run" && action !== "open") await saveDraft();
    if (action === "save") return;
    if (action === "run") {
      fields = { code: editor().value, sha256: current.sha256, prediction };
      $("experiment-status").textContent = "Проверяю программу…";
    }
    const data = await post(action, fields);
    if (action === "run" && !sameAttempt(current, data)) return changedElsewhere();
    current = data;
    if (action === "close") {
      dialog().close();
    } else if (action === "hint") {
      renderHints();
    } else if (action === "observe") {
      renderObservation();
      renderExplanation(byteRows(current));
      renderProgress();
    } else if (action === "run" || action === "predict") {
      renderAttempt();
    } else {
      showDialog();
    }
  } catch (error) {
    $("experiment-attempt").value = current.attempt_id;
    showError(error);
  } finally {
    busy = false;
    $("experiment-open").disabled = false;
    if (dialog().open) updateControls();
    else dialog().setAttribute("aria-busy", "false");
  }
  if (action === "close" && !dialog().open) {
    $("experiment-open").focus();
  } else if (action === "run" && !$("experiment-result").hidden && $("experiment-error").hidden) {
    showComparison();
  } else if (action === "predict" && !$("experiment-run").disabled) {
    $("experiment-run").focus();
  }
}

export function bindExperimentEvents({ onProjects }) {
  $("experiment-byte").addEventListener("change", showByte);
  for (let offset = 0; offset < 8; offset++) {
    const button = text("button", String(offset));
    button.type = "button";
    button.className = "button quiet";
    button.value = String(offset);
    button.addEventListener("click", () => act("observe", { offset, run_id: current.result.run_id }));
    $("experiment-offsets").append(button);
  }
  for (const action of ["open", "close", "save", "run", "next", "retry", "restart", "hint"]) {
    $(`experiment-${action}`).addEventListener("click", () => act(action));
  }
  $("experiment-finish").addEventListener("click", () => act("close"));
  $("experiment-projects").addEventListener("click", async () => {
    const skillId = current.skill_id;
    await act("close");
    if (!dialog().open && !state.offline) onProjects(skillId);
  });
  $("experiment-attempt").addEventListener("change", (event) => act("select", { target_id: event.target.value }));
  $("experiment-forecast").addEventListener("change", updateControls);
  $("experiment-predict").addEventListener("click", () => act("predict", { prediction: selected() }));
  dialog().addEventListener("cancel", (event) => {
    event.preventDefault();
    act("close");
  });
  editor().addEventListener("input", () => {
    updateControls();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => saveDraft().catch(showError), 650);
  });
  editor().addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey)) return;
    if (event.code === "KeyS") {
      event.preventDefault();
      act("save");
    } else if (event.key === "Enter" && !$("experiment-run").disabled) {
      event.preventDefault();
      act("run");
    }
  });
  window.addEventListener("beforeunload", (event) => {
    if (dialog().open && dirty()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  // Модальное окно не должно закрывать сообщение об остановленной службе.
  new MutationObserver(() => {
    if (state.offline) {
      document.querySelectorAll("dialog[open]").forEach((modal) => modal.close());
      $("service-offline-heading").focus();
    }
  }).observe($("service-offline"), { attributes: true, attributeFilter: ["hidden"] });
}
