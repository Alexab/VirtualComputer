import { $ } from "./dom.js";
import { request, state } from "./api.js";
import { bindHardware, codePosition, hardwareControls, reflectionChanged, renderHardware } from "./cpu.js";
import { LabBoard, node, digitalPin } from "./lab-board.js";
import { renderObservations } from "./workshop.js";

const field = key => $(`lab-${key}`);
const playing = debug => ["running", "paused"].includes(debug?.status);
const statuses = { paused: "Пауза", running: "Программа работает", halted: "Программа завершена",
  stopped: "Остановлено", error: "Ошибка программы" };
const hex = n => "0x" + n.toString(16).padStart(2, "0").toUpperCase();
const prediction = () => field("choices").querySelector("input:checked")?.value;
let board, hooks, route, current, errorLocation;
let busy = "";
let queue = Promise.resolve();
let polling, sample = null;
let stale = false;

export function labRoute(id, stage, language, lessons = []) {
  const hasTransfer = id !== "free" && lessons.find(item => item.id === id)?.has_transfer !== false;
  return { id, stage: hasTransfer && stage === "transfer" ? "transfer" : "practice",
    language: id === "irq" || language === "asm" ? "asm" : "python" };
}

export function labControls(data, choice, changed) {
  const active = playing(data.debug);
  const started = data.debug?.status === "running";
  const free = data.id === "free";
  const needChoice = !free && !choice;
  return {
    active, needChoice, save: !active && changed, run: !active && !needChoice, check: !free && !active && !needChoice,
    frame: !started && !needChoice, step: data.language === "asm" && data.debug?.status === "paused",
    pause: started, continue: data.debug?.status === "paused", stop: active,
    portfolio: !active, retry: !active,
  };
}

function dirty() {
  return current && (field("code").value !== current.code.replace(/\r\n?/g, "\n") ||
    JSON.stringify(board.circuit) !== JSON.stringify(current.circuit));
}

function worksheet() {
  return Object.fromEntries([...field("inputs").querySelectorAll("input")].filter(el => el.value)
    .map(el => [el.dataset.cell, el.value]));
}

function worksheetChanged() {
  const cells = worksheet();
  return Object.keys(cells).length !== Object.keys(current.worksheet).length ||
    Object.keys(cells).some(key => cells[key] !== current.worksheet[key]);
}

function unsaved() {
  return dirty() || (current && (reflectionChanged(field, current) || worksheetChanged()));
}

function showError(message, detail = null, reload = false) {
  errorLocation = detail;
  field("error").hidden = !message;
  field("reload").hidden = !reload;
  field("location").hidden = !detail?.line;
  field("error-text").textContent = detail?.line
    ? `Строка ${detail.line}, столбец ${detail.column || 1}. ${message}` : message;
  if (message) field("error").scrollIntoView({ block: "nearest" });
}

function updateControls() {
  const locked = Boolean(busy);
  $("lab").setAttribute("aria-busy", String(locked));
  for (const id of ["topic", "language", "practice", "transfer", "back", "reload", "next"]) {
    field(id).disabled = locked;
  }
  if (!current) return;
  const { id, stage, check, debug, lessons } = current;
  const lesson = lessons.find(entry => entry.id === id);
  const changed = dirty();
  const pendingEdit = changed || reflectionChanged(field, current) || worksheetChanged();
  const options = labControls(current, prediction(), pendingEdit);
  hardwareControls(field, current, locked || options.active);
  for (const cell of field("inputs").querySelectorAll("input")) cell.readOnly = locked || options.active;
  field("language").disabled = locked || id === "irq";
  field("transfer").disabled = locked || !lesson?.has_transfer;
  const credit = lesson?.transfer ? "Новая задача решена." : lesson?.practice && "Практика выполнена.";
  field("progress").textContent = [!lesson?.has_transfer && "Здесь доступна только практика без автопроверки.",
    id === "irq" && "Этот опыт выполняется на ассемблере.",
    credit && `${credit} Язык зачёта — ${current.language === "asm" ? "ассемблер" : "Python"}.`,
    credit && (changed || !check?.passed) && "Открытый вариант пока не проверен успешно.",
  ].filter(Boolean).join(" ");
  field("forecast").disabled = locked || options.active;
  field("code").readOnly = locked || options.active;
  field("check").hidden = id === "free";
  field("fork").disabled = locked || options.active;
  field("copy-note").disabled = locked || !field("reflection").value.trim() || Boolean(field("note").value);
  field("replay").disabled = locked || !options.run;
  field("scenario").disabled = locked || options.active;
  field("frame").textContent = options.active ? "Один такт" : "Запустить на паузе";
  field("step").hidden = current.language !== "asm";
  field("stale").hidden = !check || !changed;
  field("next").hidden = !lesson?.has_transfer || stage !== "practice" || !check?.passed || changed || options.active;
  for (const action of ["save","run","check","frame","step","pause","continue","stop","retry","portfolio"]) {
    field(action).disabled = locked || !options[action];
  }
  field("save-state").textContent = pendingEdit ? "Есть несохранённые изменения" : "Код и схема сохранены";
  field("status").textContent = busy === "check" ? "Проверяю схему и программу…" : busy ? "Выполняю команду…"
    : options.needChoice ? "Выберите прогноз или «Пока не знаю»." : statuses[debug?.status] || "Готово к запуску";
  field("replay-status").textContent = replayStatus(debug);
  showSnapshot();
}

export function replayStatus(debug) {
  const replay = debug?.replay;
  if (!replay) return "Входы подаст стенд. Нажмите «Один такт» для шага или «Продолжить» для всего ряда.";
  const status = `${replay.label} · ${debug.tick} из ${replay.ticks}. `;
  if (replay.changes === null) return status + "Все входы поданы. Для зачёта нажмите «Проверить».";
  if (!playing(debug)) return status + "Остановлено до конца ряда.";
  const values = Object.entries(replay.changes).map(([name, value]) => `${name} = ${value}`);
  const verb = debug.cpu?.used ? "уже подано" : "будет подано";
  return status + `Такт ${debug.tick + 1} · ${values.length ? verb + " " + values.join(", ") : "без новых событий"}.`;
}

const operationExamples = {
  LDI: "LDI 6 → a = 6",
  LOAD: "LOAD GPIO_IN → a = vc.mem[vc.GPIO_IN]",
  STORE: "STORE GPIO_OUT → vc.mem[vc.GPIO_OUT] = a",
  ADD: "ADD N → a = (a + n) % 256",
  SUB: "SUB N → a = (a - n) % 256",
  JMP: "JMP loop возвращает к метке loop. В Python для повторения служит цикл.",
  JZ: "JZ skip проверяет условие if a == 0 и переходит к метке skip.",
  ANDI: "ANDI 2 → a = a & 2. Из 6 (110) получится 2 (010).",
  ORI: "ORI 2 → a = a | 2. Из 4 (100) получится 6 (110).",
  XORI: "XORI 2 → a = a ^ 2. Из 6 (110) получится 4 (100). Повтор вернёт 6.",
  WAIT: "WAIT → vc.vsync(). В конце такта устройства получают изменения.",
  HALT: "HALT даёт последний такт. В Python он наступает при завершении программы.",
  IRET: "Восстанавливает A, PC и маску. Прямой команды в Python нет. Без ACK возможен повторный вход.",
};

function showMask(value) {
  for (const button of field("mask-buttons").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(Number(button.value) === value));
  }
  const names = Array.from({ length: 8 }, (_, i) => value & (1 << i) ? "P" + i : null).filter(Boolean);
  field("mask").textContent = `${value} = ${value.toString(2).padStart(8, "0")} · единица на ${names.join(" и ")}.`;
}

function renderGuide(data) {
  field("steps").replaceChildren(...data.steps.map(step => node("li", step)));
  field("old-question").hidden = !data.previous_forecast;
  field("inputs").hidden = !data.table?.headers?.length;
  if (!field("inputs").hidden) {
    const table = field("inputs").querySelector("table");
    const heading = node("tr");
    heading.append(...data.table.headers.map(text => node("th", text)));
    table.tHead.replaceChildren(heading);
    table.tBodies[0].replaceChildren(...data.table.rows.map((row, r) => {
      const tr = node("tr");
      tr.append(...row.map((value, i) => {
        if (!String(value).endsWith("?")) return node(i ? "td" : "th", value);
        const cell = node("td");
        const edit = node("input");
        edit.type = "text";
        edit.maxLength = 80;
        edit.autocomplete = "off";
        edit.dataset.cell = `${r}:${i}`;
        edit.placeholder = value;
        edit.setAttribute("aria-label", `Строка ${r + 1} · ${data.table.headers[i]}`);
        edit.value = data.worksheet[edit.dataset.cell] || "";
        cell.append(edit, node("small"));
        return cell;
      }));
      return tr;
    }));
    field("fill").hidden = !table.querySelector("input");
  }
  field("operations").hidden = !data.operations.length;
  field("operations").open = false;
  field("operation-list").replaceChildren(...data.operations.flatMap(({name, description}) => [
    node("dt", name + " · " + description), node("dd", operationExamples[name]),
  ]));
  field("replay-tools").hidden = !data.scenarios.length;
  field("scenario").replaceChildren(...data.scenarios.map(({label, ticks}, i) =>
    new Option(`${label} · тактов ${ticks}`, String(i))));
  showMask(1);
}

export function firstReading(sample) {
  if (!sample) return "";
  const inputs = Object.entries(sample.values || {}).map(([name, value]) => `${name} = ${value}`);
  const modules = Object.entries(sample.modules).map(([name, level]) => `${name} = ${level}`);
  return [`такт ${sample.tick}`, sample.time_ms != null && `${sample.time_ms} мс`,
    inputs.length ? "Задали " + inputs.join(", ") : "",
    sample.direction != null && `DIR = ${sample.direction}`, `IN = ${sample.inputs}`, `OUT = ${sample.outputs}`,
    modules.length ? "На модулях " + modules.join(", ") : ""].filter(Boolean).join(" · ");
}

function renderOutcome(data) {
  for (const input of field("inputs").querySelectorAll("input")) {
    const first = data.forecast?.worksheet?.[input.dataset.cell];
    input.nextElementSibling.textContent = first && first !== input.value ? "Первый ответ — " + first : "";
  }
  const observed = data.observation;
  const checked = data.check?.first_sample;
  const missing = data.check && !checked && !data.check.passed;
  field("check-observation").hidden = !checked && !missing;
  field("check-observation").textContent = checked
    ? `Проверка «${checked.label}» · ${firstReading(checked)}.`
    : "Проверка не получила снимка. Посмотрите сообщение о схеме или программе.";
  const reading = field("observation");
  reading.hidden = !observed && !data.debug;
  reading.textContent = observed
    ? `Первый запуск с наблюдением · ${firstReading(observed)}.` +
      (observed.source !== data.sha256 ? " Данные из прежнего варианта работы." : "")
    : data.debug?.error ? "До первого снимка программа завершилась с ошибкой."
    : "Первый такт ещё не завершён. Начальное состояние видно на схеме.";
  field("explanation").hidden = !data.explanation;
  field("explanation").textContent = data.explanation ? "Разбор условия. " + data.explanation : "";
}

export function plotPath(history, pin) {
  let path = "", last = null;
  history.forEach((snap, i) => {
    const value = snap.pins[pin];
    if (value == null) { last = null; return; }
    const x = 26 + Math.round(438 * i / Math.max(1, history.length - 1));
    const y = value ? 18 : 74;
    if (last == null) path += `M${x},${y}`;
    else path += `H${x}V${y}`;
    last = value;
  });
  return path;
}

// Длительность импульса может быть меньше такта. Берём реальные фронты устройства.
export function pulsePath(history, index, line) {
  const pulse = history[index]?.pwm;
  if (!pulse?.enabled || line !== "P" + pulse.pin) return null;
  const count = Math.max(2, Math.ceil(pulse.period * 2 / 10));
  const window = history.slice(Math.max(0, index + 1 - count), index + 1);
  const start = (window[0].time_ms - 10) * 1000;
  const end = window.at(-1).time_ms * 1000;
  const x = t => Math.round((26 + 438 * (t - start) / (end - start)) * 100) / 100;
  const y = level => level ? 18 : 74;
  let d = "";
  for (const data of window) {
    const t = data.time_ms * 1000;
    const pwm = data.pwm;
    if (!pwm?.enabled || line !== "P" + pwm.pin || data.pins[line] == null) continue;
    d += `M${x(t - 10000)},${y(pwm.start_level)}`;
    for (const [time, level] of pwm.edges) d += `H${x(time)}V${y(level)}`;
    d += `H${x(t)}`;
  }
  return { d, start, end };
}

function svg(tag, attributes, label) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) el.setAttribute(name, value);
  if (label) el.textContent = label;
  return el;
}

function waveform(history, index, line) {
  const pwm = pulsePath(history, index, line);
  const x = pwm ? 464 : 26 + Math.round(438 * index / Math.max(1, history.length - 1));
  const graph = field("wave");
  graph.replaceChildren();
  graph.dataset.mode = pwm ? "pwm" : "digital";
  field("pulse-window").hidden = !pwm;
  field("pulse-window").textContent = pwm
    ? `ШИМ · от ${pwm.start} до ${pwm.end} мкс. Видны переключения внутри такта.` : "";
  for (const [y, label] of [[18, "1"], [74, "0"]]) {
    graph.append(svg("line", { x1: 26, y1: y, x2: 465, y2: y }), svg("text", { x: 4, y: y+5 }, label));
  }
  graph.append(svg("path", { d: pwm?.d ?? plotPath(history, line) }),
    svg("line", { x1: x, y1: 6, x2: x, y2: 87, class: "sample" }));
  const level = history[index]?.pins[line];
  if (level != null) graph.append(svg("circle", { cx: x, cy: level ? 18 : 74, r: 5 }));
}

export function uartStatus(status) {
  const labels = ["Есть входной байт", "Есть место для отправки", "Переполнение приёма",
    "Переполнение передачи", "Чтение пустой очереди", "Прочитан байт", "Нет соединения"];
  return labels.filter((_, bit) => status & (1 << bit)).join(" · ");
}

function showUart(uart) {
  field("uart").hidden = !uart;
  if (!uart) return;
  for (const [key, title] of [["rx", "Приём RX"], ["tx", "Передача TX"]]) {
    const count = uart[key + "_count"], values = uart[key + "_queue"];
    const cells = node("div");
    cells.className = "lab-queue";
    for (let i = 0; i < 16; i++) {
      const cell = node("span", i >= count ? "·" : values?.[i] ?? "●");
      cell.dataset.filled = i < count;
      cells.append(cell);
    }
    field(key).replaceChildren(node("strong", `${title} · ${count} из 16`), cells);
  }
  field("uart-status").textContent = `Статус ${hex(uart.status)} · ${uartStatus(uart.status)}. UART_RX = ${uart.rx}.`;
  const chars = uart.sent.map(value => value >= 32 && value < 127 ? String.fromCharCode(value) : `[${value}]`).join("");
  field("terminal").textContent = `На терминале · ${chars || "пока пусто"}`;
}

export function transactionText(event) {
  const names = {uart_rx: "Терминал → RX", uart_tx: "TX → терминал", spi: "SPI", i2c: "I²C"};
  const meaning = {ok: "Готово", overflow: "Переполнение", disconnected: "Нет соединения", error: "Ошибка"};
  return [`${event.time_ms} мс`, names[event.bus] || event.bus, event.device,
    event.address != null && `адрес ${hex(event.address)}`, event.field != null && `поле ${event.field}`,
    event.select != null && `выбор ${event.select}`, event.value != null && `байт ${event.value}`,
    event.reply != null && `ответ ${event.reply}`, meaning[event.status] || event.status].filter(Boolean).join(" · ");
}

function devices(snap, historical, circuit) {
  const messages = [];
  const { timer, pwm, uart, spi, i2c } = snap;
  const supports = type => circuit.modules.some(m => m.type === type);
  if (timer && (timer.running || timer.period || ["timer","irq","delay","alarm"].includes(current.id))) {
    messages.push(`Таймер · период ${timer.period} мс · осталось ${timer.remaining} мс · событий в очереди ${timer.pending} · ` +
      (timer.irq ? "запрошено прерывание" : "нет запроса") + (timer.overflow ? " · переполнение" : ""));
  }
  if (supports("knob")) messages.push(`АЦП · ${snap.adc} из 255`);
  if (pwm?.enabled) {
    messages.push(`ШИМ · P${pwm.pin} · период ${pwm.period} мс · заполнение ${pwm.duty}/255`);
    const high = Math.round(pwm.duty * pwm.period * 1000 / 255);
    messages.push(`За период высокий уровень держится ${high} из ${pwm.period * 1000} мкс. ` +
      "Уровень в конце такта и средняя яркость измеряют разные свойства сигнала.");
    if (pwm.edges.length) messages.push("Смена уровня · " + pwm.edges.map(([time, value]) => `${time} мкс → ${value}`).join(", "));
  }
  showUart(supports("uart") ? uart : null);
  if (spi && supports("spi")) messages.push(`SPI · выбор ${spi.select} · ответ ${spi.rx} · состояние ${spi.status}`);
  if (i2c && supports("i2c")) messages.push(`I²C · данные ${i2c.data} · состояние ${i2c.status}`);
  field("devices").replaceChildren(...messages.map(label => node("p", label)));
  field("bus-title").hidden = !snap.transactions?.length;
  field("bus-title").textContent = historical ? "Обмен за выбранный такт" : "Обмен за последние 32 события";
  const list = field("bus");
  const follow = list.scrollTop + list.clientHeight >= list.scrollHeight - 4;
  list.replaceChildren(...(snap.transactions || []).map(event => node("li", transactionText(event))));
  if (follow) list.scrollTop = list.scrollHeight;
}

export function irqLabel(row) {
  if (row.irq === "enter" || row.irq === "repeat") {
    const reason = row.irq === "repeat" ? "Повторный вход" : "Вход в обработчик";
    return `${reason} · прервана команда по адресу ${hex(row.interrupted_pc)}`;
  }
  return row.name === "IRET" ? `Возврат к ${hex(row.next_pc)}` : "—";
}

function showCpu(cpu, historical) {
  field("cpu").hidden = !cpu;
  if (!cpu) return;
  field("cpu-progress").textContent = `A = ${cpu.a} · PC = ${hex(cpu.pc)} · команд выполнено ${cpu.steps}. ` +
    (cpu.used ? `В текущем такте выполнено ${cpu.used}. Устройства получат изменения при завершении такта.`
      : "Граница такта. Можно продолжить по одной команде.");
  field("cpu-context").textContent = cpu.context
    ? `Обработчик прерывания. Сохранены A = ${cpu.context.a}, PC = ${hex(cpu.context.pc)}, маска ${cpu.context.mask}.`
    : historical ? "В снимке хранится последняя команда такта." : "Основная программа. В списке до 12 последних команд.";
  const irq = cpu.interrupt;
  field("interrupt").hidden = !irq || (current.id !== "irq" && !irq.enter && !irq.repeat);
  if (irq) {
    field("interrupt").textContent = `Входов по IRQ — ${irq.enter}, повторных — ${irq.repeat}, ` +
      `подтверждений ACK — ${irq.ack}, возвратов IRET — ${irq.iret}. ` +
      (irq.vector == null ? "Обработчик ещё не вызывался."
        : `Последний вход по вектору ${hex(irq.vector)}. Сохранены A = ${irq.a} и PC = ${hex(irq.pc)}.`);
  }
  field("cpu-goto").hidden = historical || !cpu.line;
  field("cpu-goto").textContent = `К строке ${cpu.line} в коде`;
  field("cpu-trace").hidden = !cpu.trace.length;
  field("cpu-trace").tBodies[0].replaceChildren(...cpu.trace.map(row => {
    const tr = node("tr");
    tr.dataset.interrupt = Boolean(row.irq || row.name === "IRET");
    tr.append(node("th", row.step), node("td", row.line), node("td", row.name),
      node("td", `${row.a} → ${row.next_a}`), node("td", irqLabel(row)));
    return tr;
  }));
}

export function compareRuns(debug, tick, pin) {
  if (!debug.previous?.length || !tick) return "";
  const atTick = records => records.find(s => s.tick === tick);
  const old = atTick(debug.previous), now = atTick(debug.history);
  const compare = old && now
    ? `${pin} на такте ${tick} · прошлый уровень ${old.pins[pin] ?? "конфликт"}, текущий ${now.pins[pin] ?? "конфликт"}.`
    : `Снимок такта ${tick} есть только у одного запуска.`;
  if (!debug.previous_circuit) return compare;
  const wires = debug.previous_circuit.wires.map(wire => wire.join(" ↔ ")).join(", ");
  return `${compare} Сверху — текущая схема. В прошлом запуске были другие соединения или модули. ` +
    `Прежние провода · ${wires || "нет"}.`;
}

function showSnapshot() {
  const { debug } = current;
  const previous = field("previous").checked && debug?.previous?.length;
  const records = previous ? debug.previous : debug?.history;
  const history = records?.length ? records : debug?.pins ? [debug] : [];
  const index = sample === null ? history.length - 1 : Math.min(sample, history.length - 1);
  const historical = Boolean(previous || sample !== null);
  const available = !dirty() && !stale && !current.changed;
  const snap = available && !(debug?.error && !debug.tick && !previous) ? (historical ? history[index] : debug) : null;
  showCpu(snap?.cpu, historical);
  const active = playing(debug);
  field("live").hidden = !snap || (!previous && sample === null);
  field("no-data").hidden = Boolean(snap);
  if (!snap) field("no-data").textContent = !available
    ? "Запустите текущую версию кода и схемы, чтобы увидеть её сигналы."
    : debug?.error ? "Программа не завершила первый такт. Исправьте ошибку и повторите опыт."
    : "Запустите программу по тактам. Выберите провод в таблице, чтобы увидеть его значение.";
  field("readings").hidden = !snap;
  field("clock").textContent = snap ? `${previous ? "Прошлый запуск · " : ""}Такт ${snap.tick} · ${snap.time_ms} мс` : "";
  // Старая разводка могла иметь другие провода. Её уровни нельзя рисовать на новой схеме.
  const oldCircuit = previous && debug.previous_circuit;
  board.update(oldCircuit ? null : snap, !busy && !active, !busy && active && !debug.replay && !previous && sample === null);
  field("issues").hidden = !snap?.issues.length;
  field("issues").textContent = snap?.issues.join("\n") || "";
  if (!snap) return;
  const pin = field("line").value;
  const bit = Number(pin[1]);
  const level = snap.pins[pin];
  const output = Boolean(snap.dir & (1 << bit));
  const signal = level == null ? "конфликт" : String(level);
  field("signal-summary").textContent = `${pin} · ${output ? "выход" : "вход"} · уровень ${signal} · ` +
    ((snap.connected & (1 << bit)) ? "провод подключён" : "разрыв");
  field("registers").tBodies[0].replaceChildren(...["dir","out","in","connected"].map((key, i) => {
    const value = snap[key];
    const row = node("tr");
    row.append(node("th", `${key.toUpperCase()} ${hex(0x70+i)}`));
    for (let b = 7; b >= 0; b--) {
      const cell = node("td", (value >> b) & 1);
      cell.classList.toggle("selected", b === bit);
      row.append(cell);
    }
    row.append(node("td", value));
    return row;
  }));
  waveform(history, index, pin);
  field("timeline").max = history.length - 1;
  field("timeline").value = index;
  field("timeline").setAttribute("aria-valuetext", `Такт ${snap.tick}, ${snap.time_ms} мс`);
  field("history-info").textContent = `Такты ${history[0].tick}–${history.at(-1).tick}. ` +
    (!previous && debug.evicted > 0 ? `Ранних тактов вне истории — ${debug.evicted}. ` : "") +
    (sample !== null || previous ? "Выбран снимок. Для управления вернитесь к текущему такту." : "");
  field("earlier").hidden = !debug.previous?.length;
  field("comparison").hidden = !debug.previous?.length;
  field("comparison").textContent = compareRuns(debug, snap.tick, pin);
  devices(snap, historical, oldCircuit || board.circuit);
}

function render(data, action) {
  const fresh = ["open", "retry", "select"].includes(action);
  if (fresh || action === "run") {
    sample = null;
    field("previous").checked = false;
    field("event").textContent = "";
    stale = false;
  }
  current = data;
  if (fresh) {
    field("content").hidden = false;
    field("title").textContent = current.title;
    field("topic").replaceChildren(...data.lessons.map(item => new Option(
      item.id === "irq" ? item.title + " · только ассемблер" : item.title, item.id)));
    field("topic").value = data.id;
    field("language").value = data.language;
    for (const stage of ["practice","transfer"]) field(stage).setAttribute("aria-pressed", String(data.stage === stage));
    field("instruction").textContent = data.instruction;
    renderGuide(data);
    field("code").value = data.code;
    field("note").value = "";
    field("project").open = false;
    field("line").replaceChildren(...data.ports.filter(digitalPin).map(pin => new Option(pin, pin)));
    board.load(data);
    field("line").value = data.circuit.wires.flat().find(digitalPin) || "P0";
    field("template").textContent = data.starter_circuit.wires.length ? "Готовая схема" : "Исходный набор";
    field("about").open = data.track === "adult";
  }
  renderHardware(field, data, action);
  if (action === "check") hooks?.onChecked?.();
  renderOutcome(data);
  if (action !== "poll" && action !== "event") {
    field("saved").textContent = action === "portfolio" && data.project_id ? "Схема и код сохранены в «Моих проектах»." : "";
    field("verification").hidden = !data.check;
    field("check-message").textContent = data.check?.message || "";
    renderObservations(field("check-table"), data.check?.rows || []);
  }
  if (action === "event") field("event").textContent = `Событие принято после такта ${data.debug.tick}.`;
  if (data.debug?.applied_seq && data.debug.applied_tick) {
    field("event").textContent = `Событие № ${data.debug.applied_seq} применено на такте ${data.debug.applied_tick}.`;
  }
  const error = action === "check" ? data.check?.error : data.debug?.error;
  if (error?.message) showError(error.message, error);
  if (fresh && !error?.message) field("title").focus();
  if (action === "check") field("check-title").focus();
  updateControls();
}

function get({ id, stage, track, language }) {
  return request("/api/lab?" + new URLSearchParams({ id, stage, track, language }));
}

function poll() {
  clearTimeout(polling);
  if (state.offline || state.view !== "lab" || current?.debug?.status !== "running") return;
  const before = current;
  polling = setTimeout(async () => {
    try {
      const data = await get(before);
      if (current !== before || busy) return;
      if (data.debug?.run_id !== before.debug.run_id || data.sha256 !== before.sha256) {
        throw new Error("Сеанс изменён в другой вкладке. Откройте лабораторию заново.");
      }
      render(data, "poll");
      poll();
    } catch (error) {
      if (current === before && !busy) showError(error.message, null, true);
    }
  }, 300);
}

function post(action, extra = {}) {
  const { id, stage, language, track, sha256, debug } = current;
  const payload = { action, id, stage, language, track, attempt_id: current.attempt_id, ...extra };
  if (["pause","continue","stop","frame","step","event"].includes(action)) {
    Object.assign(payload, { run_id: debug.run_id, seq: debug.seq + 1 });
  } else {
    Object.assign(payload, { sha256, code: field("code").value, circuit: board.circuit, prediction: prediction() });
    if (!["retry", "select"].includes(action) && reflectionChanged(field, current)) {
      payload.reflection = field("reflection").value;
      payload.previous_reflection = current.reflection;
    }
    if (!["retry", "select"].includes(action) && worksheetChanged()) {
      payload.worksheet = worksheet();
      payload.previous_worksheet = current.worksheet;
    }
  }
  return request("/api/lab", "POST", payload);
}

// Быстрые нажатие и отпускание должны дойти до одного запуска в строгом порядке.
function event(events) {
  if (!playing(current?.debug)) return;
  const run = current.debug.run_id;
  clearTimeout(polling);
  queue = queue.then(async () => {
    if (run !== current?.debug?.run_id || !playing(current.debug)) return;
    const data = await post("event", { events });
    if (run !== current?.debug?.run_id) return;
    render(data, "event");
    if (data.debug.status === "paused" && board.circuit.modules.some(m => m.type === "button" && Object.hasOwn(events, m.id))) {
      render(await post("frame"), "frame");
    }
  }).catch(error => showError(error.message)).finally(poll);
}

async function send(action, extra = {}) {
  if (busy || !current) return false;
  busy = action;
  showError("");
  board.release();
  updateControls();
  try {
    await queue;
    clearTimeout(polling);
    if (unsaved()) {
      if (dirty()) stale = Boolean(current.debug);
      render(await post("save"), "save");
    }
    if (action === "save") return true;
    if (action === "frame" && !playing(current.debug)) {
      action = "run";
      extra.paused = true;
    }
    render(await post(action, extra), action);
    return true;
  } catch (error) {
    showError(error.message);
    return false;
  } finally {
    busy = "";
    updateControls();
    poll();
  }
}

export async function leaveLab() {
  if (busy) return false;
  if (playing(current?.debug) && !await send("stop")) return false;
  if (unsaved() && !await send("save")) return false;
  clearTimeout(polling);
  current = null;
  return true;
}

export async function openLab(id = "lamp", stage = "practice", language = "python", { replace = false } = {}) {
  const target = labRoute(id, stage, language, current?.lessons);
  if (!await leaveLab()) {
    if (current) {
      field("topic").value = current.id;
      field("language").value = current.language;
    }
    return false;
  }
  busy = "open";
  route = { ...target, track: state.track };
  field("loading").hidden = false;
  field("content").hidden = true;
  showError("");
  updateControls();
  try {
    const data = await get(route);
    render(data, "open");
    hooks.onRoute(`#/lab/${data.id}/${data.stage}/${data.language}`, replace);
    return true;
  } catch (error) {
    field("title").textContent = "Не удалось открыть опыт";
    showError(error.message, null, true);
    return false;
  } finally {
    field("loading").hidden = true;
    busy = "";
    updateControls();
    poll();
  }
}

export async function importLabExample({ code, circuit, language }) {
  if (current?.id !== "free" || current.language !== language || playing(current.debug)) {
    showError("Остановите программу на свободном стенде и откройте проект ещё раз.");
    return false;
  }
  // Отдельная попытка гарантирует, что не будет перезаписана личная работа.
  if (!await send("retry")) return false;
  field("code").value = code;
  board.load({ ...current, circuit });
  if (!await send("save")) return false;
  field("event").textContent = "Копия сохранена. Проверьте код и схему перед запуском.";
  field("title").focus();
  return true;
}

export function bindLabEvents(callbacks) {
  hooks = callbacks;
  const change = () => {
    showError("");
    field("saved").textContent = "";
    updateControls();
  };
  board = new LabBoard({
    event, change, error: showError,
    inspect: pair => {
      field("line").value = pair.find(digitalPin) || field("line").value;
      showSnapshot();
    },
  });
  field("template").addEventListener("click", () => board.edit(data => Object.assign(data, structuredClone(current.starter_circuit))));
  field("code").addEventListener("input", change);
  field("inputs").addEventListener("input", change);
  field("code").addEventListener("keydown", e => {
    if (e.code === "KeyS" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      if (!field("save").disabled) send("save");
    }
  });
  field("location").addEventListener("click", () => {
    const editor = field("code");
    const pos = codePosition(editor.value, errorLocation.line, errorLocation.column);
    editor.focus();
    editor.setSelectionRange(pos, pos);
  });
  field("cpu-goto").addEventListener("click", () => {
    const editor = field("code");
    const start = codePosition(editor.value, current.debug.cpu.line, 1);
    const end = editor.value.indexOf("\n", start);
    editor.focus();
    editor.setSelectionRange(start, end === -1 ? editor.value.length : end);
  });
  bindHardware(field, () => current, send, updateControls);
  for (const button of field("mask-buttons").querySelectorAll("button")) {
    button.addEventListener("click", () => showMask(Number(button.value)));
  }
  field("replay").addEventListener("click", () => send("run", {
    replay: Number(field("scenario").value), paused: true,
  }));
  field("fork").addEventListener("click", async () => {
    const language = current.language;
    const copy = { language, code: field("code").value, circuit: structuredClone(board.circuit) };
    if (await openLab("free", "practice", language)) await importLabExample(copy);
  });
  field("forecast").addEventListener("change", updateControls);
  field("topic").addEventListener("change", e => openLab(e.target.value, "practice", current.language));
  field("language").addEventListener("change", e => openLab(current.id, current.stage, e.target.value));
  for (const id of ["practice","transfer","next"]) {
    field(id).addEventListener("click", () => openLab(current.id, id === "next" ? "transfer" : id, current.language));
  }
  for (const action of ["save","retry","check","run","stop","pause","continue","frame","step"]) {
    field(action).addEventListener("click", () => send(action));
  }
  field("portfolio").addEventListener("click", () => send("portfolio", { note: field("note").value }));
  field("note").addEventListener("input", updateControls);
  field("copy-note").addEventListener("click", () => {
    field("note").value = field("reflection").value.trim();
    field("note").focus();
    updateControls();
  });
  field("line").addEventListener("change", () => {
    const index = board.circuit.wires.findIndex(pair => pair.includes(field("line").value));
    board.selected = index < 0 ? null : index;
    showSnapshot();
  });
  field("previous").addEventListener("change", () => { sample = null; showSnapshot(); });
  field("live").addEventListener("click", () => {
    field("previous").checked = false;
    sample = null;
    showSnapshot();
  });
  field("timeline").addEventListener("input", e => {
    sample = Number(e.target.value);
    showSnapshot();
  });
  field("reload").addEventListener("click", () => openLab(route.id, route.stage, route.language));
  field("back").addEventListener("click", callbacks.onBack);
  window.addEventListener("beforeunload", e => {
    if (unsaved()) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}
