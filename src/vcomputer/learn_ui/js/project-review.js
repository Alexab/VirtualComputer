import { $ } from "./dom.js";
import { request, state } from "./api.js";
import { renderProgress } from "./catalog.js";

const guidance = {
  junior: [
    "Чего нужно добиться? Как управлять героем и начать заново?",
    "Я нажал… Изменилось число… На экране стало видно…",
    "Какое правило я поменял? Что происходило раньше и что получилось теперь?",
  ],
  adult: [
    "Опишите цель, управление, условие окончания и повторный запуск.",
    "Проследите событие, переход состояния и запись по адресу или вызов функции вывода.",
    "Сравните поведение до и после изменения правила. Как проверили сохранение данных?",
  ],
};

let review = null;
let writing = null;
let verificationNotice;

export function projectStatus(result) {
  const status = result?.project_status;
  const checked = review?.run_id && !state.codeDirty && !state.notesDirty;
  const runs = status ? status.runs && status.output : checked;
  const notes = status ? status.described : review?.values?.every(text => text.trim().length >= 12);
  const shown = checked && review?.assessed;
  $("project-status").textContent = [
    runs ? "Запускается и выводит изображение" : "Запуск и вывод нужно проверить",
    notes && !state.notesDirty ? "Записка заполнена" : "Записку нужно заполнить и сохранить",
    shown ? "Демонстрация отмечена учеником" : "Демонстрация пока не отмечена",
  ].join(" · ");
}

function message(text, reload = false) {
  $("review-state").textContent = text;
  $("review-reload").hidden = !reload;
}

function fieldValues() {
  return Array.from($("review-fields").querySelectorAll("textarea"), field => field.value);
}

function showAssessment() {
  projectStatus();
  $("review-rubric").hidden = !review?.run_id || state.notesDirty || state.codeDirty;
  $("review-criteria").replaceChildren();
  for (const criterion of review?.rubric || []) {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = box.disabled = review.assessed;
    label.append(box, " ", criterion);
    $("review-criteria").append(label);
  }
  $("review-assess").disabled = !!review?.assessed;
  $("review-assess").textContent = review?.assessed
    ? "Игра завершена по самооценке" : "Записать самооценку";
}

export function displayReview(data) {
  review = data;
  state.notesDirty = false;
  $("project-review").hidden = !data;
  if (!data) return;
  $("review-fields").replaceChildren();
  $("review-save").disabled = true;
  showAssessment();
  if (data.error) {
    message(data.error, true);
    return;
  }
  data.headings.forEach((heading, index) => {
    const label = document.createElement("label");
    const hint = document.createElement("span");
    const field = document.createElement("textarea");
    hint.textContent = guidance[state.track][index];
    field.value = data.values[index];
    field.rows = 3;
    field.addEventListener("input", () => {
      state.notesDirty = true;
      projectStatus();
      $("review-save").disabled = false;
      $("review-rubric").hidden = true;
      message("Есть несохранённые изменения в записке.");
    });
    label.append(heading, hint, field);
    $("review-fields").append(label);
  });
  message(data.sha256 ? "Записка сохранена." : "Файл появится при первом сохранении.");
}

async function submit(action) {
  const active = review;
  const values = fieldValues();
  const answers = Array.from($("review-criteria").querySelectorAll("input"), box => box.checked);
  try {
    const result = await request("/api/project-review", "POST", {
      action, ...(action === "save" ? { values } : { answers }), sha256: active.sha256, run_id: active.run_id,
      track: state.track, script: state.projectScript,
    });
    if (active !== review) return false;
    review = result.review;
    verificationNotice(result.verification);
    if (values.some((value, i) => value !== fieldValues()[i])) return false;
    state.notesDirty = false;
    $("review-save").disabled = true;
    showAssessment();
    message(action === "save" ? "Записка сохранена. Проверьте запуск и записку."
      : "Самооценка сохранена для этой версии. Теперь можно показать игру из портфолио.");
    if (action === "assess") {
      state.progress = await request("/api/progress");
      renderProgress();
    }
    return true;
  } catch (error) {
    if (review === active) message(error.message, true);
    return false;
  }
}

export function saveNotes() {
  if (!writing) writing = submit("save").finally(() => { writing = null; });
  return writing;
}

export function bindReview(updateNotice) {
  verificationNotice = updateNotice;
  $("review-save").addEventListener("click", saveNotes);
  $("review-fields").addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      if (state.notesDirty) saveNotes();
    }
  });
  $("review-assess").addEventListener("click", () => submit("assess"));
  $("code-editor").addEventListener("input", () => {
    if (!review) return;
    $("review-rubric").hidden = true;
    projectStatus();
  });
  $("review-reload").addEventListener("click", async () => {
    if (state.notesDirty && !window.confirm("Заменить текст полей содержимым project.md с диска?")) return;
    const current = review;
    const values = fieldValues();
    try {
      const data = await request(`/api/code?id=lesson_17_project&track=${state.track}`);
      if (current !== review || values.some((v, i) => v !== fieldValues()[i])) return;
      if (data.script !== state.projectScript) {
        message("Попытка изменилась. Скопируйте текст и откройте нужную попытку.", true);
        return;
      }
      displayReview(data.review);
      verificationNotice(data.verification);
    } catch (error) {
      if (current === review) message(error.message, true);
    }
  });
}
