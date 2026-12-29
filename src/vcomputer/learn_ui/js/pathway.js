import { $ } from "./dom.js";
import { state } from "./api.js";
import { unitStatus } from "./catalog.js";

const branches = [
  ["Входы и выходы", "lamp", "traffic", "button", "door", "edge", "bounce"],
  ["Время и события", "delay", "timer", "irq"],
  ["Измерение и свет", "adc", "pwm"],
  ["Связь", "uart", "spi", "i2c"],
  ["Самостоятельная сборка", "alarm", "free"],
];
const bridges = {
  python_02_values: "В Python сумма 9 + 4 равна 13. Сначала сделайте три шага на процессоре. LDI помещает число в регистр A, STORE записывает байт по адресу, HALT останавливает программу. На каком шаге изменится память?",
  python_04_loops: "Сравните цикл на Python с меткой и переходом в программе процессора. Проверьте, как остановить цикл при нуле.",
  lesson_01_memory: "Сравните запись в память на Python с командой STORE. Найдите байт цвета соседней буквы.",
  lesson_11_keyboard: "Сначала предскажите два цвета при одновременном нажатии стрелок. Затем пройдите программу до следующего кадра.",
};
const proof = (source, id) => (state.progress?.evidence || []).filter(
  row => row.source === source && row.id === id && !row.previous_version);

function link(text, href) {
  const el = document.createElement("a");
  el.href = href;
  el.textContent = text;
  if (href.startsWith("/docs/")) {
    el.target = "_blank";
    el.rel = "noopener";
  }
  return el;
}

function cpu(id, title, stage = "practice") {
  return link(title || state.progress.pathway.cpu[id], "#/cpu/" + id + "/" + stage);
}

function lab(id, language = "python") {
  const lang = id === "irq" ? "asm" : language;
  const title = state.progress.pathway.lab[id] + (id === "irq" ? " (ассемблер)" : "");
  return link(title, "#/lab/" + id + "/practice/" + lang);
}

function progressLink(source, id, element) {
  const rows = proof(source, id);
  const transfer = rows.some(item => item.stage === "transfer");
  if (transfer || rows.some(item => item.stage === "practice")) {
    const status = transfer ? "Новая задача решена" : "Практика выполнена";
    element.setAttribute("aria-label", element.textContent + ". " + status);
    element.prepend(transfer ? "★ " : "✓ ");
  }
  return element;
}

export function knowsStore() {
  return proof("cpu", "asm_01_store").length > 0 ||
    proof("experiment", "lesson_01_memory").some(row => ["practice", "transfer"].includes(row.stage));
}

export function bridgeTask(id) {
  if (id === "python_02_values" && !knowsStore()) return "asm_01_store";
  return state.units.find(unit => unit.id === id)?.cpu;
}

export function renderBridges(id) {
  const task = bridgeTask(id);
  $("cpu-entry").hidden = !task;
  $("device-entry").hidden = id !== "lesson_11_keyboard";
  if (!task) return;
  $("cpu-bridge").textContent = task === "asm_02_sum"
    ? "В Python записано 9 + 4. Загрузите первое число в A и найдите в трассе момент, когда там появится 13."
    : bridges[id] || "Выполните программу по шагам.";
  $("cpu-sum-link").hidden = id !== "python_02_values" || task === "asm_02_sum";
  $("cpu-open").textContent = "К процессору · " + state.progress.pathway.cpu[task];
}

function group(parent, title, items) {
  const section = document.createElement("section");
  const heading = document.createElement("h3");
  heading.textContent = title;
  const links = document.createElement("div");
  links.className = "path-options";
  links.append(...items);
  section.append(heading, links);
  parent.append(section);
}

export function renderPathway() {
  const path = state.progress?.pathway;
  if (!path) return;
  const stages = $("path-stages");
  stages.replaceChildren();
  const cpuIds = Object.keys(path.cpu);
  const milestones = ["python_01_start", "python_02_values", "python_04_loops", "lesson_01_memory",
    "lesson_11_keyboard", "lesson_17_project", "lab_06_vm"];
  group(stages, "1 · Программа на Python", milestones.map(id =>
    link(state.units.find(unit => unit.id === id)?.title || id, "#/unit/" + id)));
  group(stages, "2 · Команды процессора", [
    ...cpuIds.map(id => progressLink("cpu", id, cpu(id))),
    cpu("asm_03_branch", "Написать цикл с нуля", "transfer"), cpu("free", "Своя программа"),
  ]);
  group(stages, "3 · Устройства", [link("От кнопки к MicroPython · необязательный практикум", "/docs/board.html")]);
  for (const [title, ...ids] of branches) {
    group(stages, title, ids.map(id => progressLink("lab", id, lab(id))));
  }
  const loop = proof("cpu", "asm_03_branch").find(row => row.stage === "transfer" && row.from_blank);
  $("path-loop").textContent = loop
    ? "Проверен цикл на ассемблере из пустого файла. Объясните, когда он остановится."
    : "Отдельная цель — написать цикл на ассемблере из пустого файла и объяснить его остановку.";
  const next = $("path-next");
  const practiced = new Set(state.units.filter(u => unitStatus(u, state.progress.evidence).completed).map(u => u.id));
  const first = state.units.find(u => !practiced.has(u.id));
  let step = first && link(first.title, "#/unit/" + first.id);
  const ready = (name, ids) => ids.every(id => proof(name, id).length);
  if (practiced.has("python_02_values") && (!knowsStore() || !proof("cpu", "asm_02_sum").length)) {
    step = cpu(bridgeTask("python_02_values"));
  } else if (practiced.has("python_04_loops") && !loop) {
    step = proof("cpu", "asm_03_branch").length
      ? cpu("asm_03_branch", "Цикл из пустого файла", "transfer") : cpu("asm_03_branch");
  } else if (practiced.has("lesson_11_keyboard")) {
    const nextLab = branches.flatMap(row => row.slice(1)).find(id => id !== "free" && !proof("lab", id).length);
    if (!proof("cpu", "asm_04_input").length) step = cpu("asm_04_input");
    else if (nextLab) step = lab(nextLab);
  }
  next.replaceChildren("Рекомендуем дальше", step || lab("free"));
  const hardware = location.hash.split("/");
  const id = hardware[2];
  if (state.view === "lab") {
    const language = hardware[4] || "python";
    const row = branches.find(group => group.includes(id));
    const following = row?.[row.indexOf(id) + 1];
    const links = $("lab-path");
    links.replaceChildren();
    if (following) links.append("Дальше", lab(following, language));
    if (id === "bounce") links.append(lab("delay", language));
    if (["irq", "pwm", "i2c"].includes(id)) links.append(lab("adc", language), lab("uart", language));
    if (id !== "alarm" && (id === "delay" || ready("lab", ["door", "edge", "delay"]))) links.append(lab("alarm", language));
    if (id === "alarm" || ready("lab", ["button", "door", "bounce", "alarm"])) {
      links.append(link("Попробовать MicroPython · по желанию", "/docs/board.html"));
    }
  } else if (state.view === "cpu") {
    const links = $("cpu-path");
    links.replaceChildren();
    if (id === "asm_01_store") links.append("После записи байта", cpu("asm_02_sum"));
    if (id === "asm_02_sum") links.append(link("Сравнить с Python", "#/unit/python_02_values"), cpu("asm_03_branch"));
    if (id === "asm_03_branch") links.append(link("Вспомнить цикл на Python", "#/unit/python_04_loops"), cpu("asm_04_input"));
    if (id === "asm_04_input") links.append("От клавиши к контакту", lab("lamp", "asm"));
  }
}
