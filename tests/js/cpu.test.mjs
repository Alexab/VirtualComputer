import assert from "node:assert/strict";
import test from "node:test";

import { actionPayload, codePosition, controls, forecastResult, hardwareCredits, stepLabel, traceText } from "../../src/vcomputer/learn_ui/js/cpu.js";

test("the first forecast is independent of autograding and actual observations", () => {
  const task = { options: ["погаснет", "горит"], prediction: "1", answer: 1, check: { passed: true } };
  assert.equal(forecastResult(task), "");
  const wrong = forecastResult({ ...task, forecast: { choice: "0", correct: false } });
  assert.match(wrong, /Первый прогноз — «погаснет».*отличается.*«горит».*пока нет/);
  const unsure = forecastResult({ ...task, forecast: { choice: "unknown", correct: null }, observation: { tick: 1 } });
  assert.match(unsure, /Пока не знаю/);
  assert.doesNotMatch(unsure, /отличается|Верно\.|пока нет/);
});

test("credits distinguish languages, old versions and unknown solution usage", () => {
  const credits = hardwareCredits({ credits: [
    { language: "python", stage: "transfer", previous_version: true, assisted: null },
    { language: "asm", stage: "practice", previous_version: false, assisted: true, full_solution: true },
  ] });
  assert.match(credits, /Python · новая задача · проверена прежняя версия · данных о подсказках нет/);
  assert.match(credits, /Ассемблер · практика · проверка пройдена · после открытия решения/);
});

const code = "LDI RED\nHALT\n";
const view = {
  code, id: "asm_01_store", track: "junior", stage: "practice", sha256: "source",
  debug: { status: "paused", seq: 4, run_id: "one" },
};

test("a step addresses a specific run with a serial number, saving addresses a draft", () => {
  const keys = new Set([32, 129]);
  const ids = { id: view.id, track: view.track, stage: view.stage };
  const expected = { ...ids, run_id: "one", seq: 5, keys: [32, 129] };
  for (const action of ["step", "frame", "continue", "pause", "stop", "reset", "keys"]) {
    assert.deepEqual(actionPayload(view, action, code, keys), { action, ...expected });
  }
  for (const action of ["save", "check", "assemble", "portfolio", "retry"]) {
    assert.deepEqual(actionPayload(view, action, code, keys), { action, ...ids, code, sha256: "source" });
  }
});

test("debug actions respect running and stopped states, edits invalidate an earlier session", () => {
  const status = (state) => controls({ ...view, debug: { status: state } }, code);
  const paused = status("paused");
  assert.ok(paused.step && paused.frame && paused.keys && paused.continue && !paused.pause);
  const running = status("running");
  assert.ok(!running.step && !running.assemble && running.pause && running.stop && running.keys);
  assert.ok(status("halted").reset && !status("halted").step);
  assert.ok(!status("stopped").reset && !status("stopped").step && !status("stopped").stop);
  assert.ok(!controls({ ...view, debug: null }, code).step);
  assert.ok(!controls({ ...view, id: "free" }, code).check);
  const dirty = controls(view, code + "; правка");
  assert.ok(dirty.dirty && dirty.save && dirty.stale && dirty.check && dirty.assemble && !dirty.keys);
  assert.ok(!controls({ ...view, changed: true }, code).step);
  assert.ok(!controls({ ...view, code: code.replaceAll("\n", "\r\n") }, code).dirty);
});

test("errors use one-based unicode columns within the reported line", () => {
  const source = "; заголовок\n🛰 ОШИБКА\nHALT";
  assert.equal(codePosition(source, 1, 1), 0);
  assert.equal(codePosition(source, 2, 3), source.indexOf("ОШИБКА"));
  assert.equal(codePosition(source, 2, 100), source.lastIndexOf("\n"));
  assert.equal(codePosition(source, 10, 50), source.length);
});

test("the trace preserves zero writes, pre-step reads, addresses and frame boundaries", () => {
  const row = { step: 5, frame: 2, line: 4, pc: 0x020004, next_pc: 0x020008, bytes: [3, 2, 0, 16],
    a: 0, next_a: 0, name: "STORE", address: 0x100002, read: 7, write: 0, reason: "step" };
  assert.deepEqual(traceText(row), [5, 2, 4, "STORE", "03 02 00 10", "0 → 0",
    "0x020004 → 0x020008", "0x100002 · 7 → 0", "—"]);
  assert.match(traceText({ ...row, write: null })[7], /чтение 7/);
  assert.match(traceText({ ...row, reason: "budget" })[8], /кадра/);
  assert.match(stepLabel(row), /Шаг 5, строка 4 · STORE · A 0 → 0 · PC 0x020004 → 0x020008 · 0x100002 · 7 → 0/);
  assert.doesNotMatch(stepLabel({ ...row, name: "LDI", address: null }), /null|0x100002/);
});
