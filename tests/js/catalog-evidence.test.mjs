import assert from "node:assert/strict";
import test from "node:test";

import { evidenceLabel, skillStatus, unitStatus } from "../../src/vcomputer/learn_ui/js/catalog.js";

const unit = {id: "python_03_conditions", completed: true, mastered: true};
const old = {id: unit.id, source: "lesson", stage: "transfer", previous_version: true, skills: []};
const practice = {...old, stage: "practice", previous_version: false, skills: ["python_conditions"]};

test("the third lesson hint is a review, not a judgement of independence", () => {
  const hint = {...practice, assisted: true, hints_used: 1};
  assert.match(evidenceLabel(hint), /с подсказками/);
  assert.match(evidenceLabel({...hint, hints_used: 3}), /открыт разбор/);
  assert.doesNotMatch(evidenceLabel(practice), /разбор|подсказк/);
});

test("legacy credits remain history, even when the new practice has passed", () => {
  const progress = {mastered_skills: ["keyboard_input", "python_conditions"], evidence: [old]};
  assert.deepEqual(unitStatus(unit, [old]), {completed: false, mastered: false, history: true});
  assert.equal(skillStatus("keyboard_input", progress).status, "Есть в истории");
  progress.evidence.push(practice);
  assert.deepEqual(unitStatus(unit, progress.evidence), {completed: true, mastered: false, history: true});
  assert.equal(skillStatus("python_conditions", progress).status, "В практике");
  assert.equal(skillStatus("keyboard_input", progress).practiced, false);
  assert.equal(skillStatus("python_loops", progress).status, "Впереди");
});

test("current transfer counts across tracks, workshop proof never marks a lesson itself", () => {
  const exercise = {...practice, stage: "transfer", track: "adult", source: "workshop", assisted: true};
  const current = {id: unit.id, track: "junior"};
  assert.deepEqual(unitStatus(current, [exercise]), {completed: false, mastered: false, history: false});
  assert.equal(skillStatus("python_conditions", {evidence: [exercise]}).status, "Подтверждён");
  const lesson = {...exercise, source: "lesson"};
  assert.deepEqual(unitStatus(current, [lesson]), {completed: true, mastered: true, history: false});
});

test("technical check, self-assessment and teacher review are distinct from an automated skill check", () => {
  const project = {id: "lesson_17_project", category: "project"};
  const technical = {id: project.id, source: "project", stage: "technical", skills: []};
  assert.deepEqual(unitStatus(project, [technical]), {completed: true, mastered: false, history: false});
  const skill = "independent_project";
  assert.equal(skillStatus(skill, {evidence: [technical]}).status, "Впереди");
  for (const [source, label] of [["self", "Самооценка"], ["teacher", "Отзыв преподавателя"]]) {
    const review = {id: project.id, title: "Моя игра", skills: [skill], stage: "applied", source};
    const result = skillStatus(skill, {evidence: [technical, review]});
    assert.equal(result.status, "Есть оценка проекта");
    assert.equal(result.practiced, false);
    assert.ok(result.applications[0].text.includes(label));
    assert.equal(skillStatus(skill, {evidence: [{...review, previous_version: true}]}).status, "Есть в истории");
  }
});

test("a portfolio assessment appears once, with its source and state", () => {
  const skill = "memory_addressing";
  const entry = {id: "one", stage: "applied", source: "teacher", skills: [skill]};
  const assessment = {skill_id: skill, source: "teacher", project_id: entry.id, title: "Дверь", changed: true};
  const result = skillStatus(skill, {evidence: [entry], project_assessments: [assessment]});
  assert.equal(result.applications.length, 1);
  assert.match(result.applications[0].text, /Дверь.*изменён после отзыва/);
  assert.equal(result.status, "Есть в истории");
});
