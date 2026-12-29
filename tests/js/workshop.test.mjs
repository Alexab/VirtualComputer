import assert from "node:assert/strict";
import test from "node:test";

import { attemptLabels, predictionSummary, workshopStatus } from "../../src/vcomputer/learn_ui/js/workshop.js";

test("the prediction must be saved before the launch, including option zero and unknown", () => {
  const data = { stage: "predict", prediction: null, code: 'print("Привет!")' };
  const status = (choice) => workshopStatus(data, choice, data.code);
  assert.ok(!status().ready);
  for (const choice of ["0", "1", "unknown"]) {
    assert.ok(status(choice).needsPrediction);
    assert.ok(!status(choice).ready);
    data.prediction = choice;
    assert.ok(status(choice).ready);
    assert.ok(!status(choice).passed);
  }
  data.result = { passed: true };
  assert.ok(status("unknown").passed);
  assert.ok(status("0").changed && !status("0").passed);
});

test("prediction feedback uses the recorded choice and never gives the answer in advance", () => {
  const data = { stage: "predict", prediction: "0", options: ["7", "4", "3"], answer: 0 };
  assert.equal(predictionSummary(data), "");
  data.result = { prediction: "2", passed: false };
  assert.doesNotMatch(predictionSummary(data), /7/);
  data.result.passed = true;
  assert.match(predictionSummary(data), /«3».*Получилось.*«7»/);
  data.result.prediction = "unknown";
  assert.match(predictionSummary(data), /^Получилось.*«7»/);
  data.result.prediction = "0";
  assert.match(predictionSummary(data), /подтвердился/);
  for (const stage of ["practice", "transfer"]) assert.equal(predictionSummary({ ...data, stage }), "");
});

test("a previous success, modified source or missing file cannot complete a new task", () => {
  for (const stage of ["practice", "transfer"]) {
    const data = { stage, code: "x = 0\r\n", completed: ["predict", "practice", "transfer"] };
    const status = (extra, code="x = 0\n") => workshopStatus({ ...data, ...extra }, undefined, code);
    assert.ok(!status().passed);
    data.result = { passed: true };
    assert.ok(status().passed && !status().dirty);
    assert.ok(!status({}, "x = 1\n").passed && status({}, "x = 1\n").dirty);
    assert.ok(!status({ changed_after_run: true }).passed);
    assert.ok(!status({ running: true }).ready);
    assert.ok(!status({ unavailable: "Нет файла" }).ready);
    assert.ok(!status({ result: { passed: false, code: 3 } }).passed);
  }
});

test("history numbering survives retries and an older selected attempt", () => {
  const first = [
    { stage: "practice", attempt_id: "b", active: true, passed: false },
    { stage: "predict", attempt_id: "a", active: false, passed: true },
  ];
  const retry = attemptLabels([{ stage: "practice", attempt_id: "c", passed: false }, ...first]);
  assert.deepEqual(retry.slice(1), attemptLabels(first));
  assert.equal(retry.find(item => item.active).number, 2);
  assert.deepEqual(retry.map(item => item.label), ["№ 3 · Практика", "№ 2 · Практика", "№ 1 · Прогноз · пройдена"]);
});
