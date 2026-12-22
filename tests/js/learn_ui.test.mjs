import assert from "node:assert/strict";
import test from "node:test";

import { escapeHtml, formatActivityTime, joinPath, parseSkills } from "../../src/vcomputer/learn_ui/js/dom.js";
import { highlightPython } from "../../src/vcomputer/learn_ui/js/editor.js";
import { explainPythonError, formatDiagnosticsItems } from "../../src/vcomputer/learn_ui/js/results.js";

test("joinPath preserves Windows and POSIX separators cleanly", () => {
  assert.equal(joinPath("C:\\Users\\Demo\\work", "main.py"), "C:\\Users\\Demo\\work\\main.py");
  assert.equal(joinPath("C:\\Users\\Demo\\work\\", "main.py"), "C:\\Users\\Demo\\work\\main.py");
  assert.equal(joinPath("/home/demo/work/", "main.py"), "/home/demo/work/main.py");
});

test("parseSkills trims commas and empty items", () => {
  assert.deepEqual(parseSkills(" графика,  циклы , , звук "), ["графика", "циклы", "звук"]);
  assert.deepEqual(parseSkills(""), []);
});

test("formatActivityTime formats seconds and minutes", () => {
  assert.equal(formatActivityTime(0), "0 с");
  assert.equal(formatActivityTime(45), "45 с");
  assert.equal(formatActivityTime(125), "2 мин 5 с");
});

test("escapeHtml escapes HTML special characters", () => {
  assert.equal(escapeHtml('<script>"&"</script>'), "&lt;script&gt;&quot;&amp;&quot;&lt;/script&gt;");
});

test("highlightPython wraps keywords, strings, comments, vc API and escapes HTML", () => {
  const html = highlightPython('import vcomputer as vc\n# <tag>\nvc.poke(0x10, 42)\nprint("hi")\n');
  assert.match(html, /<span class="tok-keyword">import<\/span>/);
  assert.match(html, /<span class="tok-comment"># &lt;tag&gt;<\/span>/);
  assert.match(html, /<span class="tok-vc">vc\.poke<\/span>/);
  assert.match(html, /<span class="tok-number">0x10<\/span>/);
  assert.match(html, /<span class="tok-builtin">print<\/span>/);
  assert.match(html, /<span class="tok-string">&quot;hi&quot;<\/span>/);
  assert.ok(!html.includes("<tag>"));
});

test("explainPythonError detects common beginner Python errors in «Вы» tone", () => {
  const syn = explainPythonError("SyntaxError: unterminated string literal");
  assert.ok(syn && syn.title.includes("SyntaxError"));
  assert.match(syn.tip, /Проверьте/);

  const name = explainPythonError("NameError: name 'Print' is not defined");
  assert.ok(name && name.tip.includes("Print"));

  const ind = explainPythonError("IndentationError: expected an indented block");
  assert.ok(ind && ind.title.includes("IndentationError"));

  assert.equal(explainPythonError("Всё выполнилось без ошибок"), null);
});

test("formatDiagnosticsItems groups mismatches cleanly", () => {
  const text = formatDiagnosticsItems([
    { group: "Пиксели", location: "(10, 10)", expected: "GREEN", actual: "BLACK" },
    { group: "Пиксели", location: "(11, 10)", expected: "GREEN", actual: "BLACK" },
  ]);
  assert.match(text, /^Пиксели:/);
  assert.equal((text.match(/ожидалось/g) || []).length, 2);
});
