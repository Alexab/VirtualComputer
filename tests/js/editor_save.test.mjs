import assert from "node:assert/strict";
import test from "node:test";
import { state } from "../../src/vcomputer/learn_ui/js/api.js";
import { saveCode, setCodeLoading, setRouteLoading } from "../../src/vcomputer/learn_ui/js/editor.js";

// Hold the local HTTP response while the learner types or opens another file.
function editor(t, dirty = true) {
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id, {
      classList: { remove() {} },
      replaceChildren() {},
    });
    return elements.get(id);
  };
  const original = globalThis.fetch;
  const saved = { ...state };
  t.after(() => {
    globalThis.fetch = original;
    delete globalThis.document;
    Object.assign(state, saved);
  });
  globalThis.document = { getElementById: byId, querySelector: () => null };
  Object.assign(state, { active: "lesson", track: "adult", projectScript: "one/main.py",
    codeHash: "before", codeDirty: dirty, codeConflict: false });
  byId("code-editor").value = "first";
  const calls = [];
  globalThis.fetch = (url, options) => new Promise(resolve => {
    calls.push({
      url, payload: options.body && JSON.parse(options.body),
      respond: (data, status = 200) => resolve({
        status, ok: status === 200, json: async () => ({ verification: { checks: [] }, ...data }),
      }),
    });
  });
  return { calls, byId };
}

test("the lesson cannot switch stage until both route and code have finished loading", t => {
  const { byId } = editor(t);
  globalThis.document.querySelectorAll = () => [];
  for (const id of ["lesson", "units"]) byId(id).setAttribute = () => {};
  const actions = ["switch-stage", "resume-work", "hint-button", "code-editor", "track"];
  setRouteLoading(true);
  setCodeLoading(true);
  setCodeLoading(false);
  for (const id of actions) assert.equal(byId(id).disabled, true, id);
  state.hintLoading = true;
  setRouteLoading(false);
  for (const id of actions) assert.equal(byId(id).disabled, id === "hint-button", id);
  state.hintLoading = false;
  setCodeLoading(true);
  for (const id of actions) assert.equal(byId(id).disabled, true, id);
  setCodeLoading(false);
  for (const id of actions) assert.equal(byId(id).disabled, false, id);
});

test("a late save marks only the submitted draft as saved and advances its base hash", async t => {
  const { calls, byId } = editor(t);
  const save = saveCode();
  assert.equal(saveCode(), save);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].payload.content, "first");
  byId("code-editor").value = "second";
  calls[0].respond({ sha256: "written" });
  assert.equal(await save, false);
  assert.equal(state.codeDirty, true);
  assert.equal(state.codeHash, "written");
  assert.equal(byId("code-editor").value, "second");
  assert.match(byId("save-state").textContent, /Сохраните новые изменения/);
  const next = saveCode();
  assert.equal(calls[1].payload.content, "second");
  assert.equal(calls[1].payload.expected_sha256, "written");
  calls[1].respond({ sha256: "second-hash" });
  assert.equal(await next, true);
  assert.equal(state.codeDirty, false);
  assert.equal(state.codeHash, "second-hash");
});

test("an external refresh cannot overwrite edits typed while the read was pending", async t => {
  const { calls, byId } = editor(t, false);
  const load = saveCode();
  state.codeDirty = true;
  byId("code-editor").value = "still typing";
  calls[0].respond({ sha256: "outside", content: "external", script: state.projectScript });
  assert.equal(await load, false);
  assert.equal(byId("code-editor").value, "still typing");
  assert.equal(state.codeHash, "before");
  const save = saveCode();
  calls[1].respond({}, 409);
  assert.equal(await save, false);
  assert.equal(state.codeConflict, true);
  assert.equal(state.codeDirty, true);
});

test("responses for the previous attempt cannot update the new editor", async t => {
  const { calls, byId } = editor(t);
  const save = saveCode();
  state.projectScript = "two/main.py";
  byId("code-editor").value = "new file";
  calls[0].respond({ sha256: "old-file-hash" });
  assert.equal(await save, false);
  assert.equal(state.codeHash, "before");
  assert.equal(state.codeDirty, true);
  assert.equal(byId("code-editor").value, "new file");
});
