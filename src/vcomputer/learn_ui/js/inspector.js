import { $, decodeBase64 } from "./dom.js";
import { request, state } from "./api.js";

function rgbFor(index, palette, mode) {
  if (mode === 2) {
    return [
      Math.round(((index >> 5) & 7) * 255 / 7),
      Math.round(((index >> 2) & 7) * 255 / 7),
      (index & 3) * 85,
    ];
  }
  const offset = index * 3;
  return [palette[offset] || 0, palette[offset + 1] || 0, palette[offset + 2] || 0];
}

function colorText(rgb) {
  return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
}

export function renderInspector() {
  const panel = $("inspector");
  const select = $("snapshot-select");
  const snapshots = state.inspectorSnapshots;
  panel.hidden = snapshots.length === 0;
  if (!snapshots.length) return;
  const snap = snapshots.find((item) => item.frame === state.inspectorFrame) || snapshots[snapshots.length - 1];
  state.inspectorFrame = snap.frame;
  select.replaceChildren();
  snapshots.forEach((item) => {
    const option = document.createElement("option");
    option.value = String(item.frame);
    option.textContent = `Кадр ${item.frame} · стр. ${item.show_page}`;
    option.selected = item.frame === snap.frame;
    select.append(option);
  });
  const pixels = decodeBase64(snap.pixels);
  const palette = decodeBase64(snap.palette);
  const canvas = $("screen-canvas");
  const context = canvas.getContext("2d", { alpha: false });
  canvas.width = snap.mode === 0 ? snap.width : Math.ceil(snap.width / snap.scale);
  canvas.height = snap.height === 0 ? 1 : (snap.mode === 0 ? snap.height : Math.ceil(snap.height / snap.scale));
  context.fillStyle = "#101820";
  context.fillRect(0, 0, canvas.width, canvas.height);
  if (snap.mode === 0) {
    const cols = snap.columns || Math.floor(snap.width / 8);
    const rows = snap.rows || Math.floor(snap.height / snap.font_height);
    const fontH = snap.font_height || 8;
    context.font = `${fontH}px monospace`;
    context.textBaseline = "top";
    for (let row = 0; row < rows; row += 1) {
      for (let col = 0; col < cols; col += 1) {
        const offset = (row * cols + col) * 4;
        if (offset + 3 >= pixels.length) continue;
        const code = pixels[offset] | (pixels[offset + 1] << 8);
        context.fillStyle = colorText(rgbFor(pixels[offset + 3], palette, 1));
        context.fillRect(col * 8, row * fontH, 8, fontH);
        context.fillStyle = colorText(rgbFor(pixels[offset + 2], palette, 1));
        context.fillText(String.fromCodePoint(code || 32), col * 8, row * fontH);
      }
    }
  } else {
    const image = context.createImageData(canvas.width, canvas.height);
    for (let i = 0; i < canvas.width * canvas.height; i += 1) {
      const rgb = rgbFor(pixels[i] || 0, palette, snap.mode);
      image.data[i * 4] = rgb[0];
      image.data[i * 4 + 1] = rgb[1];
      image.data[i * 4 + 2] = rgb[2];
      image.data[i * 4 + 3] = 255;
    }
    context.putImageData(image, 0, 0);
  }
  if (state.selectedCell) {
    const { x, y } = state.selectedCell;
    const rectW = snap.mode === 0 ? 8 : 1;
    const rectH = snap.mode === 0 ? snap.font_height : 1;
    context.strokeStyle = "#ffffff";
    context.lineWidth = 1;
    context.strokeRect(x - (snap.mode === 0 ? x % 8 : 0), y - (snap.mode === 0 ? y % rectH : 0), rectW, rectH);
  }
  $("inspector-note").textContent = snap.scale > 1
    ? `Кадр ${snap.frame}. Для крупного экрана показан каждый ${snap.scale}-й пиксель; адрес ниже соответствует выбранной точке выборки.`
    : `Кадр ${snap.frame}. Снимки берутся примерно каждые шесть кадров; пошаговое выполнение Python остаётся задачей внешнего отладчика.`;
  renderInspectorReadout(snap, pixels, palette);
}

function renderInspectorReadout(snap, pixels, palette) {
  const swatches = $("palette-swatches");
  swatches.replaceChildren();
  swatches.hidden = snap.mode === 2;
  if (snap.mode !== 2) {
    const fragment = document.createDocumentFragment();
    for (let index = 0; index < 256; index += 1) {
      const rgb = rgbFor(index, palette, 1);
      const button = document.createElement("button");
      button.type = "button";
      button.style.backgroundColor = colorText(rgb);
      button.title = `Цвет ${index}: RGB ${rgb.join(", ")}; адрес PALETTE + ${index * 3}`;
      button.setAttribute("aria-label", button.title);
      button.addEventListener("click", () => {
        const address = 0x100 + index * 3;
        $("pixel-info").textContent = `Цвет палитры ${index}: RGB ${rgb.join(", ")}; байты ${rgb.join(" ")}; ` +
          `адрес PALETTE + ${index} × 3 = 0x${address.toString(16).toUpperCase()}.`;
      });
      fragment.append(button);
    }
    swatches.append(fragment);
  }
  const keys = decodeBase64(snap.keys);
  const sound = decodeBase64(snap.sound);
  const held = [];
  keys.forEach((pressed, code) => { if (pressed) held.push(code); });
  const frequency = sound[0] | (sound[1] << 8);
  const duration = sound[6] | (sound[7] << 8);
  $("register-info").textContent = `режим ${["текст", "палитровый", "RGB 3:3:2"][snap.mode] || snap.mode}; ` +
    `видимая страница ${snap.show_page}; мышь (${snap.mouse.x}, ${snap.mouse.y}), кнопки ${snap.mouse.buttons}, ` +
    `внутри экрана: ${snap.mouse.inside ? "да" : "нет"}; нажаты коды клавиш: ${held.slice(0, 12).join(", ") || "нет"}; ` +
    `звук канала 0: ${frequency} Гц, форма ${sound[3]}, ${duration} мс.`;
  const index = state.inspectorSnapshots.findIndex((item) => item.frame === snap.frame);
  const previous = index > 0 ? state.inspectorSnapshots[index - 1] : null;
  if (previous && previous.mode === snap.mode && previous.width === snap.width && previous.height === snap.height) {
    const before = decodeBase64(previous.pixels);
    let changed = 0;
    for (let i = 0; i < Math.min(before.length, pixels.length); i += 1) {
      if (before[i] !== pixels[i]) changed += 1;
    }
    $("difference-info").textContent = `Изменилось видимых байтов относительно кадра ${previous.frame}: ${changed}.`;
  } else {
    $("difference-info").textContent = "Для сравнения выберите кадр после первого снимка.";
  }
}

export function describeCellAt(cx, cy) {
  const snap = state.inspectorSnapshots.find((item) => item.frame === state.inspectorFrame);
  if (!snap) return;
  const canvas = $("screen-canvas");
  cx = Math.max(0, Math.min(canvas.width - 1, Math.floor(cx)));
  cy = Math.max(0, Math.min(canvas.height - 1, Math.floor(cy)));
  const pixels = decodeBase64(snap.pixels);
  const palette = decodeBase64(snap.palette);
  if (snap.mode === 0) {
    const col = Math.floor(cx / 8);
    const row = Math.floor(cy / snap.font_height);
    const offset = (row * snap.columns + col) * 4;
    const code = pixels[offset] | (pixels[offset + 1] << 8);
    const address = snap.page_base + offset;
    state.selectedCell = { x: col * 8, y: row * snap.font_height };
    $("pixel-info").textContent = `Клетка (${col}, ${row}), код ${code} (${String.fromCodePoint(code || 32)}), ` +
      `байты ${pixels[offset]} ${pixels[offset + 1]} ${pixels[offset + 2]} ${pixels[offset + 3]}; ` +
      `цвет текста ${pixels[offset + 2]}, фона ${pixels[offset + 3]}; адрес 0x${address.toString(16).toUpperCase()}.`;
  } else {
    const x = cx * snap.scale;
    const y = cy * snap.scale;
    const offset = cy * canvas.width + cx;
    const value = pixels[offset] || 0;
    const address = snap.page_base + y * snap.width + x;
    const rgb = rgbFor(value, palette, snap.mode);
    state.selectedCell = { x: cx, y: cy };
    $("pixel-info").textContent = `Пиксель (${x}, ${y}), байт ${value} (0x${value.toString(16).padStart(2, "0").toUpperCase()}), ` +
      `RGB ${rgb.join(", ")}; адрес VIDEO${snap.show_page} + ${y} × ${snap.width} + ${x} = 0x${address.toString(16).toUpperCase()}.`;
  }
  renderInspector();
}

export function describeSelectedCell(event) {
  const canvas = $("screen-canvas");
  const bounds = canvas.getBoundingClientRect();
  const cx = (event.clientX - bounds.left) / bounds.width * canvas.width;
  const cy = (event.clientY - bounds.top) / bounds.height * canvas.height;
  describeCellAt(cx, cy);
}

export function moveInspectorSelection(key) {
  const snap = state.inspectorSnapshots.find((item) => item.frame === state.inspectorFrame);
  if (!snap) return;
  const deltas = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  const delta = deltas[key];
  if (!delta) return;
  const canvas = $("screen-canvas");
  const selected = state.selectedCell || { x: 0, y: 0 };
  if (snap.mode === 0) {
    const fontH = snap.font_height || 8;
    const columns = snap.columns || Math.floor(canvas.width / 8);
    const rows = snap.rows || Math.floor(canvas.height / fontH);
    const col = Math.max(0, Math.min(columns - 1, Math.floor(selected.x / 8) + delta[0]));
    const row = Math.max(0, Math.min(rows - 1, Math.floor(selected.y / fontH) + delta[1]));
    describeCellAt(col * 8, row * fontH);
  } else {
    const x = Math.max(0, Math.min(canvas.width - 1, selected.x + delta[0]));
    const y = Math.max(0, Math.min(canvas.height - 1, selected.y + delta[1]));
    describeCellAt(x, y);
  }
}

export async function loadInspector() {
  const suffix = state.inspectorLastFrame >= 0 ? `?after=${state.inspectorLastFrame}` : "?after=-1";
  const data = await request(`/api/inspector${suffix}`);
  let changed = false;
  if (data.script && state.projectScript &&
      data.script.replaceAll("\\", "/").toLowerCase() !== state.projectScript.replaceAll("\\", "/").toLowerCase()) {
    $("inspector").hidden = true;
    return;
  }
  if (data.run_id !== state.inspectorRunId) {
    state.inspectorRunId = data.run_id;
    state.inspectorLastFrame = -1;
    state.inspectorFrame = null;
    state.inspectorSnapshots = [];
    state.inspectorAuto = true;
    changed = true;
  }
  if (data.snapshots && data.snapshots.length) {
    state.inspectorSnapshots = [...state.inspectorSnapshots, ...data.snapshots].slice(-12);
    state.inspectorLastFrame = Math.max(...state.inspectorSnapshots.map((snap) => snap.frame));
    if (state.inspectorAuto || !state.inspectorSnapshots.some((snap) => snap.frame === state.inspectorFrame)) {
      state.inspectorFrame = state.inspectorSnapshots[state.inspectorSnapshots.length - 1].frame;
    }
    changed = true;
  }
  if (changed) renderInspector();
}

export function bindInspectorEvents() {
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
