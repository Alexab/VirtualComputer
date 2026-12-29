import { $, decodeBase64, joinPath } from "./dom.js";
import { request, state } from "./api.js";

const pageBases = [0x100000, 0x300000];
const empty = new Uint8Array();
const decoded = new WeakMap();
let pageChoice = "visible";
let selectedColor = null;
let evicted = null;
let interval = 6;
let requestNumber = 0;
let source = null;
let pinned = null;

const normalize = path => /^[A-Za-z]:|^\\\\/.test(path) ? path.replaceAll("\\", "/").toLowerCase() : path;

export function placeInspector(view) {
  const slot = $(view === "portfolio" ? "portfolio-inspector-slot" : "lesson-inspector-slot");
  const panel = $("inspector");
  if (panel.previousElementSibling !== slot) slot.after(panel);
  panel.hidden = true;
  ++requestNumber;
}

function bytes(snap, key) {
  if (!decoded.has(snap)) decoded.set(snap, {});
  const cache = decoded.get(snap);
  if (!cache[key]) {
    try {
      cache[key] = decodeBase64(snap[key]);
    } catch {
      cache[key] = empty;
    }
  }
  return cache[key];
}

function numberText(value, width = 2) {
  return `${value} (0x${value.toString(16).padStart(width, "0").toUpperCase()})`;
}

export function rgbFor(index, palette, mode) {
  if (!Number.isInteger(index) || index < 0 || index > 255) return null;
  if (mode === 2) {
    // Match palette.rgb332_palette(), which uses integer division.
    return [Math.floor((index >> 5) * 255 / 7), Math.floor(((index >> 2) & 7) * 255 / 7), (index & 3) * 85];
  }
  const offset = index * 3;
  return palette.length >= offset + 3 ? [palette[offset], palette[offset + 1], palette[offset + 2]] : null;
}

function rgbText(rgb) {
  return rgb ? `RGB(${rgb.join(", ")})` : "цвет не записан";
}

function paletteInfo(index, palette) {
  const rgb = rgbFor(index, palette, 1);
  return `Индекс ${numberText(index)}. PALETTE + ${index} × 3 = ${numberText(0x100 + index * 3)}. ${rgbText(rgb)}.`;
}

export function geometry(snap) {
  const { mode, width, height, columns, rows, font_height: font, scale = 1 } = snap;
  const side = (n) => Number.isInteger(n) && n > 0 && n <= 2048;
  if (![0, 1, 2].includes(mode) || !side(width) || !side(height) || width * height > 0x200000) return null;
  if (mode === 0) {
    if (![8, 16].includes(font) || columns !== Math.floor(width / 8) || rows !== Math.floor(height / font)) return null;
    return { width, height, nx: columns, ny: rows, step: 1, cellW: 8, cellH: font, size: columns * rows * 4 };
  }
  if (!side(scale)) return null;
  const nx = Math.ceil(width / scale);
  const ny = Math.ceil(height / scale);
  return { width: nx, height: ny, nx, ny, step: scale, cellW: 1, cellH: 1, size: nx * ny };
}

function pageBytes(snap, page) {
  if (![0, 1].includes(snap.show_page) || ![0, 1].includes(page)) return empty;
  const visible = page === snap.show_page;
  const base = visible ? snap.page_base : snap.other_page_base;
  if (base !== pageBases[page]) return empty;
  return bytes(snap, visible ? "pixels" : "other_pixels");
}

// x, y are physical pixel coordinates or text column and row, never scaled byte offsets.
export function observe(snap, page, x, y) {
  const grid = geometry(snap);
  if (!grid || ![0, 1].includes(page)) return { missing: "Не удалось определить геометрию снимка." };
  const text = snap.mode === 0;
  if (!Number.isInteger(x) || !Number.isInteger(y) || x < 0 || y < 0 ||
      x >= (text ? grid.nx : snap.width) || y >= (text ? grid.ny : snap.height)) {
    return { missing: text ? "Здесь нет целой текстовой клетки." : "Точка вне экрана." };
  }
  const address = pageBases[page] + (text ? (y * grid.nx + x) * 4 : y * snap.width + x);
  const formula = text ? `(${y} × ${grid.nx} + ${x}) × 4` : `${y} × ${snap.width} + ${x}`;
  const label = `${text ? "Клетка" : "Пиксель"} (${x}, ${y}). VIDEO${page} + ${formula} = ${numberText(address)}.`;
  const pixels = pageBytes(snap, page);
  const size = text ? 4 : 1;
  const i = (y / grid.step * grid.nx + x / grid.step) * size;
  if (x % grid.step || y % grid.step || i + size > pixels.length) {
    return { address, missing: `${label} Нет наблюдения для этой точки.` };
  }
  const values = Array.from(pixels.subarray(i, i + size));
  const palette = bytes(snap, "palette");
  const raw = values.map((value) => numberText(value)).join(", ");
  let details;
  if (text) {
    const [low, high, fg, bg] = values;
    const code = low + 256 * high;
    const glyph = code === 0 ? "пустая клетка" : `«${String.fromCharCode(code)}»`;
    details = `${glyph}, код ${numberText(code, 4)}. Цвет текста ${fg}, ${rgbText(rgbFor(fg, palette, 1))}. ` +
      `Фон ${bg}, ${rgbText(rgbFor(bg, palette, 1))}.`;
  } else {
    details = snap.mode === 2 ? `RGB 3:3:2 → ${rgbText(rgbFor(values[0], palette, 2))}.` : paletteInfo(values[0], palette);
  }
  return { address, values, description: `${label} ${text ? "Байты" : "Байт"} ${raw}. ${details}` };
}

// Вкладка хранит одну точку. Ссылка на весь снимок помешала бы его вытеснению.
export function readPoint(snap, page, x, y) {
  const { address, values, missing } = observe(snap, page, x, y);
  if (missing) return { missing };
  const palette = bytes(snap, "palette");
  const indices = snap.mode === 0 ? values.slice(2) : values;
  const colors = indices.map(index => rgbFor(index, palette, snap.mode));
  const layout = [snap.mode, snap.width, snap.height, snap.mode === 0 ? snap.font_height : null];
  return { frame: snap.frame, final: snap.final, page, visible: page === snap.show_page,
    x, y, address, values, colors, layout, mode: snap.mode };
}

export function comparePoint(before, snap) {
  const after = readPoint(snap, before.page, before.x, before.y);
  if (after.missing) return { reason: after.missing };
  if (before.layout.some((value, i) => value !== after.layout[i]) || before.address !== after.address) {
    return { reason: "Размеры, шрифт или режим экрана изменились. Верните исходные настройки или запомните точку заново." };
  }
  const labels = before.mode === 0 ? ["Код знака, младший байт", "Код знака, старший байт", "Цвет знака", "Фон"]
    : [before.mode === 2 ? "Цвет RGB 3:3:2" : "Индекс цвета"];
  const rows = before.values.map((value, i) => ({
    label: labels[i], address: before.address + i, from: value, to: after.values[i],
  }));
  const effects = [];
  if (before.mode === 0) {
    const code = point => point.values[0] + 256 * point.values[1];
    effects.push(code(before) === code(after) ? "Код знака остался прежним."
      : `Код знака изменился с ${code(before)} на ${code(after)}.`);
  }
  for (const [i, color] of before.colors.entries()) {
    const next = after.colors[i];
    const row = rows[before.mode === 0 ? i + 2 : i];
    if (!color || !next) effects.push("Для сравнения цвета не хватает данных.");
    else if (color.some((value, channel) => value !== next[channel])) {
      effects.push(`${row.label} · ${rgbText(color)} → ${rgbText(next)}.`);
      if (row.from === row.to) effects.push("Индекс остался прежним. Изменился цвет в палитре.");
    } else if (row.from !== row.to) effects.push("Два разных индекса дают одинаковый цвет.");
  }
  if (before.visible !== after.visible) effects.push(after.visible
    ? "Эта страница теперь видна на экране." : "Эта страница теперь скрыта.");
  return { rows, effects };
}

function renderComparison(snap, point) {
  const pin = $("pin-point");
  if (!pin) return;
  const active = pinned && normalize(pinned.source) === normalize(source);
  pin.disabled = !source || !point?.values || selectedColor !== null;
  pin.textContent = active ? "Заменить отметку" : "Запомнить точку";
  $("point-guide").hidden = Boolean(active);
  $("point-diff").hidden = $("forget-point").hidden = !active;
  if (!active) return;
  const before = pinned.point;
  const caption = before.mode === 0 ? "Клетка" : "Пиксель";
  $("point-caption").textContent = `${caption} (${before.x}, ${before.y}) · VIDEO${before.page}`;
  const stamp = (id, frame) => `запуск ${id || "без номера"}, кадр ${frame.frame}${frame.final ? " (конец)" : ""}`;
  $("point-source").textContent = `Отметка — ${stamp(pinned.runId, before)}. Сейчас — ${stamp(state.inspectorRunId, snap)}.`;
  const comparison = comparePoint(before, snap);
  const list = $("point-values");
  list.replaceChildren();
  for (const row of comparison.rows || []) {
    const entry = document.createElement("div");
    const changed = row.from !== row.to;
    entry.className = changed ? "changed" : "";
    entry.textContent = `${row.label} · ${changed ? "изменился" : "без изменений"}`;
    const code = document.createElement("code");
    code.textContent = `${numberText(row.address)} · ${numberText(row.from)} → ${numberText(row.to)}`;
    entry.append(code);
    list.append(entry);
  }
  $("point-effects").textContent = comparison.reason || comparison.effects.join(" ");
}

export function difference(previous, snap, page, selection) {
  if (!previous) return "Для сравнения нужен предыдущий сохранённый снимок.";
  const grid = geometry(snap);
  const beforeGrid = geometry(previous);
  if (!grid || !beforeGrid || previous.mode !== snap.mode || previous.width !== snap.width ||
      previous.height !== snap.height || grid.step !== beforeGrid.step || grid.cellH !== beforeGrid.cellH) {
    return "Изменились режим, размеры экрана, шрифт или шаг выборки. Сравнение недоступно.";
  }
  const before = pageBytes(previous, page);
  const after = pageBytes(snap, page);
  const count = Math.min(before.length, after.length, grid.size);
  if (!count) return `Для страницы ${page} нет пары наблюдений.`;
  let changed = 0;
  for (let i = 0; i < count; i++) if (before[i] !== after[i]) changed++;
  const lines = [`Кадры ${previous.frame} → ${snap.frame}, страница ${page}. Изменилось байтов в выборке: ${changed} из ${count}.`];
  if (count < grid.size) lines.push("Сравнены только записанные байты.");
  if (selection) {
    const { x, y } = selection;
    const a = observe(previous, page, x, y).values;
    const b = observe(snap, page, x, y).values;
    lines.push(a && b ? `В выбранной точке: ${a.join(" ")} → ${b.join(" ")}.` : "Для выбранной точки нет пары наблюдений.");
  }
  if (snap.mode !== 2 && previous.palette && snap.palette && previous.palette !== snap.palette) {
    lines.push("Палитра изменилась. Цвет мог измениться при том же индексе.");
  }
  return lines.join(" ");
}

function selectedPage(snap) {
  return pageChoice === "visible" ? snap.show_page : Number(pageChoice);
}

function pageMenu() {
  const row = document.createElement("div");
  row.className = "inspector-heading";
  const label = document.createElement("label");
  label.textContent = "Видеостраница";
  const menu = document.createElement("select");
  menu.id = "inspector-page";
  for (const [value, title] of [["visible", "Видимая"], ["0", "0 · VIDEO0"], ["1", "1 · VIDEO1"]]) {
    menu.append(new Option(title, value));
  }
  menu.addEventListener("change", () => {
    pageChoice = menu.value;
    selectedColor = null;
    renderInspector();
  });
  label.append(menu);
  row.append(label);
  $("inspector-note").before(row);
}

function drawScreen(snap, page, grid) {
  const canvas = $("screen-canvas");
  if (!grid) {
    canvas.width = canvas.height = 1;
    canvas.hidden = true;
    return;
  }
  canvas.hidden = false;
  canvas.width = grid.width;
  canvas.height = grid.height;
  const pixels = pageBytes(snap, page);
  const palette = bytes(snap, "palette");
  const context = canvas.getContext("2d", { alpha: false });
  // Missing bytes keep a distinct placeholder, never a lookup of palette index zero.
  context.fillStyle = "#634059";
  context.fillRect(0, 0, canvas.width, canvas.height);
  if (snap.mode === 0) {
    context.font = `${grid.cellH}px monospace`;
    context.textBaseline = "top";
    for (let i = 0; i + 3 < Math.min(pixels.length, grid.size); i += 4) {
      const col = i / 4 % grid.nx;
      const row = Math.floor(i / 4 / grid.nx);
      const fg = rgbFor(pixels[i + 2], palette, 1);
      const bg = rgbFor(pixels[i + 3], palette, 1);
      if (!fg || !bg) continue;
      context.fillStyle = rgbText(bg);
      context.fillRect(col * 8, row * grid.cellH, 8, grid.cellH);
      context.fillStyle = rgbText(fg);
      context.fillText(String.fromCharCode((pixels[i] | pixels[i + 1] << 8) || 32), col * 8, row * grid.cellH, 8);
    }
  } else {
    const image = context.createImageData(grid.width, grid.height);
    const colors = Array.from({ length: 256 }, (_, i) => rgbFor(i, palette, snap.mode));
    for (let i = 0; i < grid.size; i++) {
      const rgb = colors[pixels[i]] || [99, 64, 89];
      image.data.set(rgb, i * 4);
      image.data[i * 4 + 3] = 255;
    }
    context.putImageData(image, 0, 0);
  }
  if (state.selectedCell) {
    const { x, y } = state.selectedCell;
    context.strokeStyle = "#ffffff";
    context.lineWidth = 1;
    context.strokeRect(x / grid.step * grid.cellW, y / grid.step * grid.cellH, grid.cellW, grid.cellH);
  }
}

function renderPalette(snap) {
  const swatches = $("palette-swatches");
  swatches.hidden = snap.mode === 2;
  if (swatches.hidden || swatches._palette === snap.palette) return;
  swatches._palette = snap.palette;
  const focused = document.activeElement?.parentElement === swatches;
  const cursor = focused ? Number(document.activeElement.dataset.color) : selectedColor ?? 0;
  swatches.replaceChildren();
  const palette = bytes(snap, "palette");
  for (let index = 0; index < 256; index++) {
    const rgb = rgbFor(index, palette, 1);
    if (!rgb) break;
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.color = String(index);
    button.tabIndex = index === cursor ? 0 : -1;
    button.style.backgroundColor = rgbText(rgb);
    button.title = paletteInfo(index, palette);
    button.setAttribute("aria-label", button.title);
    button.addEventListener("click", () => {
      for (const other of swatches.children) other.tabIndex = other === button ? 0 : -1;
      selectedColor = index;
      $("pixel-info").textContent = button.title;
      $("pin-point").disabled = true;
    });
    swatches.append(button);
  }
  if (focused) swatches.children[cursor]?.focus({ preventScroll: true });
}

function registers(snap) {
  const keys = bytes(snap, "keys");
  const sound = bytes(snap, "sound");
  const held = [];
  keys.forEach((pressed, code) => { if (pressed) held.push(code); });
  const mouse = snap.mouse;
  const lines = [
    `Показ VID_SHOW = ${snap.show_page}, рисование VID_DRAW = ${snap.draw_page ?? "нет данных"}.`,
    mouse ? `Мышь (${mouse.x}, ${mouse.y}), кнопки ${mouse.buttons}, ${mouse.inside ? "внутри" : "вне"} экрана.` : "Мышь не записана.",
    keys.length === 256 ? `Нажаты коды клавиш: ${held.slice(0, 12).join(", ") || "нет"}.` : "Клавиши не записаны.",
    sound.length >= 8 ? `Канал 0: ${sound[0] | sound[1] << 8} Гц, форма ${sound[3]}, ${sound[6] | sound[7] << 8} мс.` : "Звук не записан.",
  ];
  return lines.join(" ");
}

function currentSnapshot() {
  return state.inspectorSnapshots.find((item) => item.frame === state.inspectorFrame);
}

export function renderInspector() {
  const snapshots = state.inspectorSnapshots;
  const panel = $("inspector");
  panel.hidden = !snapshots.length;
  if (!snapshots.length) return;
  const snap = currentSnapshot() || snapshots.at(-1);
  if ($("inspector-source")) $("inspector-source").textContent = source ? `Источник снимков — ${source}` : "";
  state.inspectorFrame = snap.frame;
  const select = $("snapshot-select");
  select.replaceChildren();
  snapshots.forEach((item) => {
    const label = `Кадр ${item.frame}${item.final ? " · конец" : ""}`;
    select.append(new Option(label, String(item.frame), false, item.frame === snap.frame));
  });
  const grid = geometry(snap);
  const page = selectedPage(snap);
  const mode = ["текст", "палитра", "RGB 3:3:2"][snap.mode];
  const note = [
    `${snap.final ? "Конец программы" : "Снимок памяти"}, кадр ${snap.frame}.`,
    `Страница ${page} ${page === snap.show_page ? "видна на экране" : "скрыта"}.`,
  ];
  if (!grid) note.push("Геометрия снимка недоступна.");
  else {
    note.push(`${mode}, ${snap.width} × ${snap.height}${snap.mode === 0 ? `, сетка ${grid.nx} × ${grid.ny}` : ""}.`);
    if (grid.step > 1) note.push(`Шаг выборки по обеим осям — ${grid.step}. Промежуточные точки не записаны.`);
    if (pageBytes(snap, page).length < grid.size) note.push("Часть страницы или вся страница не записана.");
    if (snap.mode !== 2 && bytes(snap, "palette").length < 768) note.push("Нет полной палитры.");
  }
  if (evicted?.count) {
    note.push(`Вытеснено снимков: ${evicted.count} (кадры ${evicted.first_frame}–${evicted.last_frame}).`);
  }
  note.push(`Запись каждые ${interval} кадров. Между снимками байт мог измениться и вернуться к прежнему значению.`);
  $("inspector-note").textContent = note.join(" ");
  const point = state.selectedCell && observe(snap, page, state.selectedCell.x, state.selectedCell.y);
  if (point?.missing) state.selectedCell = null;
  if (snap.mode === 2) selectedColor = null;
  $("pixel-info").textContent = selectedColor !== null
    ? paletteInfo(selectedColor, bytes(snap, "palette"))
    : point?.description || point?.missing || "Выберите мышью или стрелками точку, чтобы увидеть адрес и байты.";
  drawScreen(snap, page, grid);
  renderPalette(snap);
  renderComparison(snap, point);
  $("register-info").textContent = registers(snap);
  $("difference-info").textContent = difference(snapshots[snapshots.indexOf(snap) - 1], snap, page, state.selectedCell);
}

export function describeCellAt(cx, cy) {
  const snap = currentSnapshot();
  const grid = snap && geometry(snap);
  if (!grid) return;
  selectedColor = null;
  state.selectedCell = {
    x: Math.floor(cx / grid.cellW) * grid.step,
    y: Math.floor(cy / grid.cellH) * grid.step,
  };
  renderInspector();
}

export function describeSelectedCell(event) {
  const canvas = $("screen-canvas");
  const rect = canvas.getBoundingClientRect();
  const x = event.clientX - rect.left - canvas.clientLeft;
  const y = event.clientY - rect.top - canvas.clientTop;
  if (x >= 0 && y >= 0 && x < canvas.clientWidth && y < canvas.clientHeight) {
    describeCellAt(x / canvas.clientWidth * canvas.width, y / canvas.clientHeight * canvas.height);
  }
}

export function moveInspectorSelection(key) {
  const snap = currentSnapshot();
  const grid = snap && geometry(snap);
  const delta = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[key];
  if (!delta || !grid) return;
  const selected = state.selectedCell || { x: 0, y: 0 };
  const x = Math.max(0, Math.min(grid.nx - 1, selected.x / grid.step + delta[0]));
  const y = Math.max(0, Math.min(grid.ny - 1, selected.y / grid.step + delta[1]));
  describeCellAt(x * grid.cellW, y * grid.cellH);
}

function resetInspector(runId) {
  state.inspectorRunId = runId;
  state.inspectorLastFrame = -1;
  state.inspectorFrame = null;
  state.inspectorSnapshots = [];
  state.inspectorAuto = true;
  state.selectedCell = null;
  pageChoice = "visible";
  selectedColor = null;
  source = null;
  evicted = null;
  const menu = $("inspector-page");
  if (menu) menu.value = pageChoice;
  $("inspector").hidden = true;
}

export async function loadInspector(status = null) {
  const ticket = ++requestNumber;
  const script = state.projectScript;
  const view = state.view;
  const runId = status?.inspector_run_id;
  if (runId !== undefined && runId !== state.inspectorRunId) resetInspector(runId);
  if (runId === null && !status.inspector_available) return;
  const after = state.inspectorLastFrame;
  const cursor = state.inspectorRunId ? `&run_id=${encodeURIComponent(state.inspectorRunId)}` : "";
  let data = await request(`/api/inspector?after=${after}${cursor}`);
  const stale = () => ticket !== requestNumber || script !== state.projectScript || view !== state.view;
  if (stale() || data.updating) return;
  const last = state.inspectorSnapshots.at(-1);
  // A short second run can finish before the first poll. Older helpers only
  // filter by frame. A final observation can also replace a periodic one.
  const rewound = Number.isInteger(data.last_frame) && data.last_frame < after;
  const replaced = data.final && data.last_frame === after && !last?.final;
  if (after >= 0 && (data.run_id !== state.inspectorRunId || replaced || rewound)) {
    data = await request("/api/inspector?after=-1");
    if (stale() || data.updating) return;
    if (rewound) resetInspector(data.run_id);
  }
  const known = view === "portfolio"
    ? state.portfolio.some(project => normalize(joinPath(project.path, project.entry || "main.py")) === normalize(data.script))
    : script && normalize(data.script) === normalize(script);
  if (data.script && !known) {
    resetInspector(null);
    return;
  }
  if (data.run_id !== state.inspectorRunId) resetInspector(data.run_id);
  source = data.script || null;
  const snapshots = data.snapshots || [];
  if (!snapshots.length && !state.inspectorSnapshots.length) return;
  if (!snapshots.length && (data.first_frame == null || data.first_frame === state.inspectorSnapshots[0]?.frame)) {
    if ($("inspector").hidden) renderInspector();
    return;
  }
  const kept = state.inspectorSnapshots.filter((item) => item.frame >= (data.first_frame ?? 0));
  const merged = new Map(kept.map((item) => [item.frame, item]));
  snapshots.forEach((item) => merged.set(item.frame, item));
  state.inspectorSnapshots = [...merged.values()].slice(-12);
  state.inspectorLastFrame = state.inspectorSnapshots.at(-1)?.frame ?? -1;
  evicted = data.evicted;
  interval = data.interval || 6;
  if (state.inspectorAuto || !currentSnapshot()) state.inspectorFrame = state.inspectorLastFrame;
  renderInspector();
}

export function bindInspectorEvents() {
  pageMenu();
  $("pin-point").addEventListener("click", () => {
    const snap = currentSnapshot();
    if (!snap || !source || !state.selectedCell) return;
    const { x, y } = state.selectedCell;
    const point = readPoint(snap, selectedPage(snap), x, y);
    if (point.missing) return;
    pinned = { point, source, runId: state.inspectorRunId };
    renderInspector();
  });
  $("forget-point").addEventListener("click", () => {
    pinned = null;
    renderInspector();
    $("screen-canvas").focus();
  });
  $("palette-swatches").addEventListener("keydown", event => {
    const buttons = $("palette-swatches").children;
    const current = Number(event.target.dataset.color);
    const delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -16, ArrowDown: 16,
      Home: -current, End: buttons.length - 1 - current }[event.key];
    if (!Number.isInteger(current) || !Number.isInteger(delta)) return;
    event.preventDefault();
    const next = buttons[Math.min(buttons.length - 1, Math.max(0, current + delta))];
    next.focus();
    next.click();
  });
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
}
