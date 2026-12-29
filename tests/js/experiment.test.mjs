import assert from "node:assert/strict";
import test from "node:test";

import { allowedAction, byteRows, decodeByte, explanation, instruction, predictionFeedback, sameAttempt } from "../../src/vcomputer/learn_ui/js/experiment.js";

test("the byte inspector decodes both cells and reveals a worked address only after success", () => {
  const example = { col: 3, row: 2, cols: 32, address: 0x10010c,
    result: { passed: false, comparable: true, mismatches: [],
      before: [16, 4, 7, 0, 17, 4, 7, 0], after: [16, 4, 7, 0, 17, 4, 7, 11] } };
  assert.deepEqual(decodeByte(example, 7), []);
  example.result.passed = true;
  assert.match(decodeByte(example, 0).join(" "), /1040 \(0x410\)/);
  const lines = decodeByte(example, 7).join(" ");
  assert.match(lines, /Клетка \(4, 2\) содержит «Б»/);
  assert.match(lines, /VIDEO0 \+ 275 = 1048851 \(0x100113\)/);
  assert.match(lines, /1041 \(0x411\)/);
  assert.match(lines, /Цвет буквы 7, фон 11/);
  assert.deepEqual(decodeByte(example, 8), []);
});

test("a missing or invalid file only allows navigating and creating a separate attempt", () => {
  const unavailable = { unavailable: "Файл main.py недоступен." };
  for (const action of ["select", "retry", "restart", "open", "close"]) {
    assert.ok(allowedAction(unavailable, action), action);
  }
  for (const action of ["run", "save", "predict", "hint", "next"]) {
    assert.ok(!allowedAction(unavailable, action), action);
    assert.ok(allowedAction({ unavailable: "" }, action), action);
  }
});

test("resuming a run requires the same active route and attempt", () => {
  const current = { track: "junior", attempt_id: "one", active: true, running: true };
  assert.ok(sameAttempt(current, { ...current, running: false }));
  assert.ok(!sameAttempt(current, { ...current, track: "adult" }));
  assert.ok(!sameAttempt(current, { ...current, attempt_id: "two" }));
  assert.ok(!sameAttempt(current, { ...current, active: false }));
});

test("the changed byte is explained after the observation, with a follow-up about its neighbour", () => {
  for (const track of ["junior", "adult"]) {
    const data = { stage: "predict", track, result: { passed: true } };
    for (const observation of [null, { correct: false }]) {
      const question = explanation({ ...data, observation }, ["+6"]);
      assert.match(question, /восьми/);
      assert.doesNotMatch(question, /\+\s*6|цвет Б/);
    }
    const feedback = explanation({ ...data, observation: { correct: true } }, ["+6"]);
    assert.match(feedback, /VIDEO0 \+ 6/);
    assert.match(feedback, /один байт правее/);
    if (track === "adult") assert.match(feedback, /1040.*Латинская A.*65/);
    const practice = explanation({ ...data, stage: "practice" }, ["+3"]);
    assert.match(practice, /только фон/);
    assert.doesNotMatch(practice, /\+7|VIDEO0/);
  }
});

test("the prediction prompt does not reveal the result in either route", () => {
  for (const track of ["junior", "adult"]) {
    const prompt = instruction({ stage: "predict", track });
    assert.match(prompt, /\?/);
    assert.doesNotMatch(prompt, /VIDEO0|\+\s*6|цвет Б|красной станет/);
  }
});

test("practice and transfer explain different goals without giving a byte address", () => {
  const practice = instruction({ stage: "practice", track: "junior", target_color: 12, target_name: "BLUE" });
  assert.match(practice, /левой буквы А/);
  assert.match(practice, /vc\.BLUE/);
  const transfer = instruction({
    stage: "transfer", track: "adult", cols: 32, row: 2, col: 3, target_color: 11, target_name: "GREEN",
  });
  assert.match(transfer, /правой буквы Б в клетке \(4, 2\)/);
  assert.match(transfer, /Число клеток в строке — 32/);
  assert.match(transfer, /vc\.GREEN/);
  assert.doesNotMatch(practice + transfer, /VIDEO0|0x100/);
});

test("byte comparison distinguishes an extra write from a missing change", () => {
  const pair = {
    address: 0x10010c,
    result: {
      comparable: true,
      before: [16, 4, 7, 0, 17, 4, 7, 0],
      after: [16, 4, 7, 11, 17, 4, 7, 0],
      mismatches: [3, 7],
    },
  };
  const rows = byteRows(pair);
  assert.equal(rows.length, 8);
  assert.deepEqual(rows.filter((item) => item.changed).map((item) => item.offset), [3]);
  assert.deepEqual(rows.filter((item) => item.mismatch).map((item) => item.offset), [3, 7]);
  assert.equal(rows[7].address, 0x100113);
  assert.equal(rows[7].name, "Фон");
  pair.result.comparable = false;
  assert.deepEqual(byteRows(pair), []);
  pair.result.before = null;
  pair.result.comparable = true;
  assert.deepEqual(byteRows(pair), []);
  assert.deepEqual(byteRows({ result: null }), []);
});

test("feedback refers to the prediction attached to the run, including an unknown answer", () => {
  const data = { stage: "predict", prediction: "left", result: { passed: true, prediction: "right" } };
  assert.match(predictionFeedback(data), /только Б\. Прогноз подтвердился/);
  data.result.prediction = "unknown";
  assert.equal(predictionFeedback(data), "Ваш прогноз — пока не знаю.");
  data.result.prediction = "left";
  assert.match(predictionFeedback(data), /только А\. Сравните/);
  assert.equal(predictionFeedback({ ...data, result: null }), "");
});

test("a failed transfer reveals only relative positions, including attempts with old mismatch data", () => {
  for (const track of ["junior", "adult"]) {
    const data = {
      stage: "transfer", track, address: 0x100114,
      result: { comparable: true, passed: false, mismatches: [7],
        before: [16, 4, 7, 0, 17, 4, 7, 0], after: [16, 4, 7, 0, 17, 4, 7, 0] },
    };
    const initial = byteRows(data);
    assert.deepEqual(initial.map(row => row.offset), [0, 1, 2, 3, 4, 5, 6, 7]);
    assert.ok(initial.every(row => row.address === null && !row.mismatch && !row.changed));
    data.result.mismatches = [3, 7];
    data.result.after[3] = 11;
    assert.deepEqual(byteRows(data).filter(row => row.mismatch).map(row => row.offset), [3]);
    data.result.mismatches = [];
    data.result.after[3] = 0;
    data.result.after[7] = 11;
    data.result.passed = true;
    assert.equal(byteRows(data)[7].address, 0x10011b);
  }
});

test("the transfer debrief explains the address after comparison and leaves the spoken answer for review", () => {
  const attempt = { stage: "transfer", track: "junior", row: 2, col: 3, cols: 32,
    address: 0x10010c, result: { passed: false } };
  for (const track of ["junior", "adult"]) {
    const first = explanation({ ...attempt, track }, ["+3", "+7"]);
    assert.match(first, /Сравните обе клетки/);
    assert.doesNotMatch(first, /Опыт завершён|VIDEO0|0x100113|275|\+7|= 68/);
  }
  attempt.result.passed = true;
  const done = explanation(attempt, ["+7"]);
  assert.match(done, /2 × 32 \+ 4 = 68/);
  assert.match(done, /VIDEO0 \+ 275 = 0x100113/);
  assert.match(done, /Объясните вслух/);
  assert.match(done, /объяснение она не оценивала/);
});
