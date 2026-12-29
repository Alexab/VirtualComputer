import assert from "node:assert/strict";
import test from "node:test";

import { state } from "../../src/vcomputer/learn_ui/js/api.js";
import {
  bindInspectorEvents, comparePoint, describeCellAt, difference, geometry, loadInspector, observe, readPoint, rgbFor,
} from "../../src/vcomputer/learn_ui/js/inspector.js";

const encode = (values) => Buffer.from(values).toString("base64");
function snapshot(overrides = {}) {
  return {
    frame: 6, mode: 1, width: 2, height: 2, show_page: 0, draw_page: 1, scale: 1,
    page_base: 0x100000, other_page_base: 0x300000,
    pixels: encode([1, 0, 0, 1]), other_pixels: encode([0, 1, 1, 0]),
    palette: encode([7, 8, 9, 10, 11, 12]), ...overrides,
  };
}

test("A zero was observed, a truncated byte and an old hidden page were not", () => {
  const snap = snapshot({ pixels: encode([0]), other_pixels: undefined });
  assert.deepEqual(observe(snap, 0, 0, 0).values, [0]);
  assert.match(observe(snap, 0, 0, 0).description, /RGB\(7, 8, 9\)/);
  assert.match(observe(snap, 0, 1, 0).missing, /Нет наблюдения/);
  assert.match(observe(snap, 1, 0, 0).missing, /Нет наблюдения/);
  assert.match(observe(snapshot({ pixels: "**" }), 0, 0, 0).missing, /Нет наблюдения/);
  assert.equal(rgbFor(0, [], 1), null);
});

test("RGB332 matches the video card's integer division, independent of palette", () => {
  assert.deepEqual(rgbFor(0b01001011, [], 2), [72, 72, 255]);
  assert.deepEqual(rgbFor(255, [], 2), [255, 255, 255]);
});

test("The last sampled point uses the real row stride, gaps are unavailable", () => {
  const snap = snapshot({ width: 5, height: 3, scale: 2, other_pixels: encode([2, 1, 0, 2, 1, 42]) });
  assert.equal(geometry(snap).nx, 3);
  const point = observe(snap, 1, 4, 2);
  assert.deepEqual(point.values, [42]);
  assert.equal(point.address, 0x300000 + 14);
  assert.match(point.description, /VIDEO1 \+ 2 × 5 \+ 4 = 3145742 \(0x30000E\)/);
  assert.match(observe(snap, 1, 1, 0).missing, /Нет наблюдения/);
  assert.equal(geometry(snapshot({ width: 65535 })), null);
  assert.equal(geometry(snapshot({ scale: 0 })), null);
});

test("Text cell uses all four bytes and ignores the partial row below the grid", () => {
  const snap = snapshot({ width: 16, height: 24, mode: 0, columns: 2, rows: 1, font_height: 16,
    pixels: encode([0, 0, 0, 0, 22, 4, 1, 0]) });
  const point = observe(snap, 0, 1, 0);
  assert.deepEqual(point.values, [22, 4, 1, 0]);
  assert.match(point.description, /1048580 \(0x100004\)/);
  assert.match(point.description, /Ж.*1046 \(0x0416\)/);
  assert.match(point.description, /текста 1, RGB\(10, 11, 12\).*Фон 0, RGB\(7, 8, 9\)/);
  assert.match(observe(snap, 0, 1, 1).missing, /нет целой/i);
  assert.match(observe({ ...snap, pixels: encode([22, 4]) }, 0, 0, 0).missing, /Нет наблюдения/);
});

test("Switching visibility compares physical pages, never offsets in different pages", () => {
  const prev = snapshot();
  const next = snapshot({ frame: 12, show_page: 1, page_base: 0x300000, other_page_base: 0x100000,
    pixels: encode([0, 1, 1, 1]), other_pixels: prev.pixels });
  assert.match(difference(prev, next, 0), /0 из 4/);
  assert.match(difference(prev, next, 1, { x: 1, y: 1 }), /1 из 4.*0 → 1/);
  assert.match(difference(prev, { ...next, width: 3 }, 0), /Сравнение недоступно/);
  assert.match(difference({ ...prev, other_pixels: undefined }, next, 1), /нет пары/);
});

test("A pinned point stays on the same physical page when the display switches", () => {
  const first = snapshot({ final: true });
  const mark = readPoint(first, 0, 1, 0);
  assert.equal(mark.address, 0x100001);
  assert.ok(!("pixels" in mark) && !("palette" in mark));
  const after = snapshot({ show_page: 1, page_base: 0x300000, other_page_base: 0x100000,
    other_pixels: encode([1, 1, 1, 1]) });
  const diff = comparePoint(mark, after);
  assert.deepEqual(diff.rows.map(row => [row.from, row.to]), [[0, 1]]);
  assert.match(diff.effects.join(" "), /RGB.*скрыта/);
  assert.match(comparePoint(mark, { ...after, width: 3 }).reason, /изменились/);
  assert.match(comparePoint(mark, { ...after, other_pixels: null }).reason, /Нет наблюдения/);
});

test("The fourth byte changes the background, and a palette change can leave all bytes intact", () => {
  const snap = snapshot({ mode: 0, width: 8, height: 8, columns: 1, rows: 1,
    font_height: 8, pixels: encode([22, 4, 1, 0]) });
  const mark = readPoint(snap, 0, 0, 0);
  const diff = comparePoint(mark, { ...snap, pixels: encode([22, 4, 1, 1]) });
  assert.deepEqual(diff.rows.filter(r => r.from !== r.to),
    [{ address: 0x100003, label: "Фон", from: 0, to: 1 }]);
  assert.match(diff.effects.join(" "), /Код знака остался прежним.*Фон.*RGB/);
  const paletteOnly = comparePoint(mark, { ...snap, palette: encode([4, 5, 6, 10, 11, 12]) });
  assert.ok(paletteOnly.rows.every(r => r.from === r.to));
  assert.match(paletteOnly.effects.join(" "), /Индекс остался прежним.*палитре/);
});

test("Run changes, same-frame program end and size evictions update the visible inspector", async (t) => {
  const elements = new Map();
  class Element {
    children = [];
    style = {};
    dataset = {};
    append(child) { this.children.push(child); }
    before() {}
    replaceChildren() { this.children = []; }
    set id(value) { elements.set(value, this); }
    addEventListener(event, callback) { this[event] = callback; }
    setAttribute() {}
    getContext() {
      return {
        fillRect() {}, strokeRect() {}, putImageData() {},
        createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
      };
    }
  }
  for (const id of ["inspector", "inspector-note", "snapshot-select", "screen-canvas", "pixel-info",
    "palette-swatches", "register-info", "difference-info", "enable-inspector", "portfolio-inspector",
    "pin-point", "forget-point", "point-guide", "point-diff", "point-values", "point-effects"]) {
    elements.set(id, new Element());
  }
  const responses = [];
  const paths = [];
  const globals = { document: globalThis.document, Option: globalThis.Option, fetch: globalThis.fetch };
  t.after(() => Object.assign(globalThis, globals));
  globalThis.document = { getElementById: (id) => elements.get(id), createElement: () => new Element(),
    querySelector: () => null };
  globalThis.Option = Element;
  globalThis.fetch = async (path) => {
    paths.push(path);
    return { ok: true, json: async () => responses.shift() };
  };
  bindInspectorEvents();
  responses.push({ run_id: "old", snapshots: [snapshot({ frame: 180 })] });
  await loadInspector();
  responses.push({ run_id: "new", snapshots: [snapshot({ frame: 1 })] });
  await loadInspector({ inspector_run_id: "new", inspector_available: true });
  assert.equal(paths.at(-1), "/api/inspector?after=-1&run_id=new");
  assert.deepEqual(state.inspectorSnapshots.map((s) => s.frame), [1]);
  const page = elements.get("inspector-page");
  page.value = "1";
  page.change();
  describeCellAt(0, 0);
  assert.match(elements.get("pixel-info").textContent, /VIDEO1.*0x300000.*Байт 0/);
  responses.push({ run_id: "new", first_frame: 6, last_frame: 6, snapshots: [snapshot()],
    evicted: { count: 1, first_frame: 1, last_frame: 1 } });
  await loadInspector();
  assert.deepEqual(state.inspectorSnapshots.map((s) => s.frame), [6]);
  assert.match(elements.get("inspector-note").textContent, /Страница 1 скрыта.*Вытеснено снимков: 1/);
  responses.push({ run_id: "new", final: true, last_frame: 6, snapshots: [] },
    { run_id: "new", final: true, last_frame: 6, snapshots: [snapshot({ final: true })] });
  await loadInspector();
  assert.match(elements.get("inspector-note").textContent, /Конец программы/);
  assert.match(elements.get("pixel-info").textContent, /VIDEO1.*0x300000.*Байт 0/);
  responses.push({ run_id: "short", snapshots: [] },
    { run_id: "short", snapshots: [snapshot({ frame: 1 })] });
  await loadInspector();
  assert.equal(paths.at(-1), "/api/inspector?after=-1");
  assert.equal(state.inspectorRunId, "short");
  assert.equal(state.inspectorLastFrame, 1);
  await loadInspector({ inspector_run_id: null, inspector_available: false });
  assert.equal(elements.get("inspector").hidden, true);
});
