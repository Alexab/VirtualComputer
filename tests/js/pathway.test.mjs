import assert from "node:assert/strict";
import test from "node:test";

import { state } from "../../src/vcomputer/learn_ui/js/api.js";
import { bridgeTask } from "../../src/vcomputer/learn_ui/js/pathway.js";

test("offer the three-step demo before the sum only while the byte write is new", () => {
  state.units = [
    { id: "python_02_values", cpu: "asm_02_sum" },
    { id: "python_04_loops", cpu: "asm_03_branch" },
  ];
  const letters = { source: "experiment", id: "lesson_01_memory", stage: "practice", track: "adult" };
  const target = (...evidence) => {
    state.progress = { evidence };
    return bridgeTask("python_02_values");
  };
  assert.equal(target(), "asm_01_store");
  assert.equal(target({ ...letters, stage: "predict" }), "asm_01_store");
  assert.equal(target({ ...letters, previous_version: true }), "asm_01_store");
  assert.equal(target(letters), "asm_02_sum");
  assert.equal(target({ ...letters, stage: "transfer" }), "asm_02_sum");
  assert.equal(target({ source: "cpu", id: "asm_01_store", stage: "practice" }), "asm_02_sum");
  assert.equal(bridgeTask("python_04_loops"), "asm_03_branch");
});
