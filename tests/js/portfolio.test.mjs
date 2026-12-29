import assert from "node:assert/strict";
import test from "node:test";

import { assessmentAnswers, canOpenLab, initialSkill, projectSources, readProjectText } from "../../src/vcomputer/learn_ui/js/portfolio.js";
import { projectRequirements } from "../../src/vcomputer/learn_ui/js/project-export.js";
import { skillApplications } from "../../src/vcomputer/learn_ui/js/catalog.js";

const names = { memory_addressing: "Адреса памяти", sprites: "Спрайты", disk_files: "Файлы" };

test("the interactive board is offered only for compatible registered circuit projects", () => {
  const project = { device_profile: 3, circuit: "circuit.json" };
  assert.ok(canOpenLab(project));
  assert.ok(!canOpenLab({ ...project, read_only: true }));
  assert.ok(!canOpenLab({ ...project, compatibility_error: "Не поддерживается" }));
  assert.ok(!canOpenLab({ ...project, device_profile: 2 }));
  assert.ok(!canOpenLab({ device_profile: 3 }));
});

test("a read-only preview uses the verified archive texts without a registered project", async () => {
  const preview = { read_only: true, sources: { "main.asm": "HALT", "circuit.json": "{}" } };
  assert.equal(await readProjectText(preview, "main.asm"), "HALT");
  assert.equal(await readProjectText(preview, "circuit.json"), "{}");
});

test("imported projects show the entry first and technical requirements before launch", () => {
  const project = {
    language: "asm", entry: "опыт/экран.asm", isa_version: 2, device_profile: 3,
    minimum_vcomputer: "0.1.6", required_devices: ["button", "led"], circuit: "circuit.json",
    files: ["README.md", "main.py", "опыт/экран.asm", "circuit.json", "vcomputer.toml", "project.json", "assets/a.json"],
  };
  assert.deepEqual(projectSources(project), ["опыт/экран.asm", "README.md", "main.py", "circuit.json", "vcomputer.toml"]);
  const requirements = projectRequirements(project);
  for (const value of ["Ассемблер", "набор команд 2", "профиль устройств 3", "button, led", "0.1.6"]) {
    assert.ok(requirements.includes(value));
  }
  assert.deepEqual(projectSources({ files: ["lib.py", "main.py"] }), ["main.py", "lib.py"]);
  assert.match(projectRequirements({ minimum_vcomputer: "0.1.1" }), /Python.*0\.1\.1/);
});

test("the experiment suggests a course skill without assigning it automatically", () => {
  const project = { skills: ["мой навык", "sprites"], assessments: [] };
  assert.equal(initialSkill(project, names, "memory_addressing"), "memory_addressing");
  assert.equal(initialSkill(project, names), "sprites");
  assert.deepEqual(project.assessments, []);
  assert.equal(initialSkill({ skills: ["мой навык"] }, names, "unknown"), "");
  assert.equal(initialSkill({ skills: ["constructor"] }, names), "");
});

test("a changed project opens the skill that needs review first", () => {
  const project = { skills: ["sprites"], assessments: [
    { skill_id: "memory_addressing", changed: false },
    { skill_id: "disk_files", changed: true },
  ] };
  assert.equal(initialSkill(project, names), "disk_files");
  assert.equal(initialSkill(project, names, "memory_addressing"), "memory_addressing");
  project.assessments.pop();
  assert.equal(initialSkill(project, names), "memory_addressing");
});

test("free-form self-assessment answers trim only outer spaces", () => {
  const fields = assessmentAnswers("   \n", "  Одну строку\nи ещё одну.  ");
  assert.equal(fields.where, "");
  assert.equal(fields.why, "Одну строку\nи ещё одну.");
});

test("skill map and experiment show only project titles and self-assessment status", () => {
  const entries = [
    { skill_id: "memory_addressing", title: "Табло", changed: false, where: "личный ответ" },
    { skill_id: "disk_files", title: "Файл", changed: false },
    { skill_id: "memory_addressing", title: "Меню", changed: true, why: "личный ответ" },
  ];
  assert.deepEqual(skillApplications(entries, "memory_addressing"), [
    { changed: false, text: "Применён в проекте «Табло» · самооценка" },
    { changed: true, text: "«Меню» — проект изменён после самооценки" },
  ]);
  assert.deepEqual(skillApplications(undefined, "memory_addressing"), []);
  assert.deepEqual(skillApplications(entries, "sprites"), []);
});
