import assert from "node:assert/strict";
import test from "node:test";
import { state } from "../../src/vcomputer/learn_ui/js/api.js";
import { checkTask } from "../../src/vcomputer/learn_ui/js/service.js";

// Hold the existing /api/check POST and advance only the local UI clock.
async function pending(t) {
  const saved = { ...state };
  const originalFetch = globalThis.fetch;
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, {
      hidden: false, classList: new Set(), setAttribute() {}, append() {}, replaceChildren() {},
      querySelector: child => get(id + " " + child),
    });
    return elements.get(id);
  };
  get("output").classList.add("visible");
  get("output").classList.remove = get("output").classList.delete;
  get("check").textContent = "Проверить новый вариант";
  globalThis.document = {
    getElementById: get, querySelectorAll: () => [], querySelector: () => null, createElement: () => ({}),
  };
  let tick;
  globalThis.window = {
    setInterval(callback) { tick = callback; return 42; },
    clearInterval(id) { assert.equal(id, 42); tick = null; },
  };
  let elapsed = 0;
  t.mock.method(performance, "now", () => elapsed);
  Object.assign(state, {
    active: "exercise", codeLoading: false, codeDirty: false, routeLoading: false, codeHash: null,
  });
  let complete;
  let posts = 0;
  globalThis.fetch = async (path, options) => {
    if (path === "/api/check") {
      assert.equal(options.method, "POST");
      posts++;
      return new Promise(resolve => { complete = resolve; });
    }
    return { ok: true, json: async () => ({ units: [], script: "main.py" }) };
  };
  t.after(() => {
    globalThis.fetch = originalFetch;
    delete globalThis.window;
    delete globalThis.document;
    Object.assign(state, saved);
  });
  const result = checkTask();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(posts, 1);
  assert.equal(get("check").disabled, true);
  assert.equal(get("output").classList.has("visible"), false);
  assert.equal(get("diagnostics-more").hidden, true);
  assert.equal(get("next-lesson-banner").hidden, true);
  return {
    get,
    advance(ms) { elapsed = ms; tick(); },
    async respond(body, status = 200) {
      complete({ ok: status === 200, status, json: async () => body });
      await result;
      assert.equal(posts, 1);
      assert.equal(tick, null);
      assert.equal(get("check").disabled, false);
      assert.equal(get("check").textContent, "Проверить новый вариант");
    },
  };
}

test("elapsed time does not declare a timeout or submit a second copy", async t => {
  const { get, advance, respond } = await pending(t);
  advance(4000);
  assert.match(get("feedback").textContent, /копии программы/);
  await checkTask();
  advance(19000);
  assert.match(get("check").textContent, /19 с/);
  assert.match(get("feedback").textContent, /Ждём ответ/);
  await respond({ passed: false, code: 3, message: "Сценарий «Ввод». Время проверки истекло." });
  assert.equal(get("feedback").className, "feedback warning");
  assert.equal(get("feedback").textContent, "Сценарий «Ввод». Время проверки истекло.");
  assert.equal(get("output").classList.has("visible"), false);
});

test("a mismatch shows zero values and discloses truncated diagnostics", async t => {
  const { get, respond } = await pending(t);
  await respond({ passed: false, code: 1, message: "Проверьте цвет.",
    total_mismatches: 4, diagnostics: [{ group: "Цвет", expected: 0, actual: 8 }] });
  assert.equal(get("feedback").className, "feedback error");
  assert.match(get("output code").textContent, /ожидалось 0 — получено 8/);
  assert.equal(get("diagnostics-more").hidden, false);
  assert.match(get("diagnostics-extra").textContent, /ещё 3/);
});

test("a Python failure, frame limit and HTTP error keep their own messages", async t => {
  for (const [result, status] of [
    [{ code: 2, message: "Ошибка программы.", details: "SyntaxError: invalid syntax" }, 200],
    [{ code: 1, message: "Превышено число кадров.", details: "Предел: 60 кадров." }, 200],
    [{ error: "Не найден файл." }, 400],
  ]) {
    await t.test(result.message || result.error, async child => {
      const { get, respond } = await pending(child);
      await respond(result, status);
      assert.equal(get("feedback").textContent, result.message || result.error);
      if (result.details) assert.equal(get("output code").textContent, result.details);
      assert.equal(get("error-tip").hidden, result.code !== 2);
    });
  }
});
