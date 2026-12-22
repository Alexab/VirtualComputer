import { $, formatActivityTime } from "./dom.js";
import { state } from "./api.js";

export function renderUnits(onSelectUnit) {
  const nav = $("units");
  nav.replaceChildren();
  const completed = state.units.filter((unit) => unit.completed).length;
  $("progress-count").textContent = `${completed} / ${state.units.length} · ${state.progress ? state.progress.mastered.length : 0} подтверждено`;
  let lastCategory = null;
  const categories = {
    python: "Основы Python",
    hardware: "Основной курс",
    project: "Самостоятельный проект",
    lab: "Лабораторные работы",
  };
  state.units.forEach((unit, index) => {
    if (unit.category !== lastCategory) {
      const heading = document.createElement("h3");
      heading.className = "unit-section-title";
      heading.textContent = categories[unit.category] || "Учебные блоки";
      nav.append(heading);
      lastCategory = unit.category;
    }
    const button = document.createElement("button");
    button.className = `unit-button${unit.completed ? " done" : ""}${unit.mastered ? " mastered" : ""}`;
    button.type = "button";
    button.disabled = state.codeLoading || state.routeLoading;
    button.setAttribute("aria-current", unit.id === state.active ? "step" : "false");
    const number = document.createElement("span");
    number.className = "unit-number";
    number.textContent = String(index + 1);
    const title = document.createElement("span");
    title.className = "unit-title";
    title.textContent = unit.title;
    const check = document.createElement("span");
    check.className = "unit-check";
    check.textContent = unit.mastered ? "★" : unit.completed ? "✓" : "";
    button.append(number, title, check);
    button.addEventListener("click", () => onSelectUnit(unit.id));
    nav.append(button);
  });
}

export function renderProgress() {
  if (!state.progress) return;
  $("workspace-path").textContent = state.progress.workspace_path || "Путь к папке недоступен.";
  const practiced = new Set(state.progress.practiced_skills || []);
  const mastered = new Set(state.progress.mastered_skills || []);
  const skills = new Map();
  state.units.forEach((unit) => (unit.skills || []).forEach((skill) => skills.set(skill, true)));
  const skillList = $("skills");
  skillList.replaceChildren();
  [...skills.keys()].forEach((skill) => {
    const row = document.createElement("div");
    row.className = "skill-item";
    row.dataset.practiced = practiced.has(skill);
    const label = document.createElement("strong");
    label.textContent = state.progress.skill_names[skill] || skill;
    const status = document.createElement("span");
    status.textContent = mastered.has(skill) ? "Подтверждён" : practiced.has(skill) ? "В практике" : "Впереди";
    row.append(label, status);
    skillList.append(row);
  });
  const earned = new Set(state.progress.achievements || []);
  const catalog = state.progress.achievement_catalog || [];
  $("achievement-count").textContent = `${earned.size} / ${catalog.length}`;
  const achievementList = $("achievements");
  achievementList.replaceChildren();
  catalog.forEach((item) => {
    const card = document.createElement("div");
    card.className = `achievement${earned.has(item.id) ? " earned" : ""}`;
    const title = document.createElement("span");
    title.className = "achievement-title";
    title.textContent = `${earned.has(item.id) ? "✓ " : "○ "}${item.title}`;
    const about = document.createElement("span");
    about.className = "achievement-about";
    about.textContent = item.about;
    card.append(title, about);
    achievementList.append(card);
  });
  const eventCount = state.progress.activity_event_count || 0;
  const summary = state.progress.activity_summary || {};
  $("activity-enabled").checked = Boolean(state.progress.activity_enabled);
  $("activity-export").disabled = eventCount === 0;
  $("activity-feedback").textContent = `Событий в локальном журнале: ${eventCount}. Экспорт выполняется только по нажатию.`;
  $("activity-summary").textContent = eventCount === 0
    ? "Сводка появится после включения локальной статистики."
    : `В сохранённой части журнала: уроки открыты ${summary.lesson_openings || 0} раз, портфолио — ${summary.portfolio_openings || 0}; активно ${formatActivityTime(summary.active_seconds || 0)}; подсказки — ${summary.hints || 0}; проверки — ${summary.checks_passed || 0} пройдены / ${summary.checks_failed || 0} не пройдены; запусков с ошибкой — ${summary.launch_errors || 0}; первые правки — ${summary.first_edits || 0}${summary.first_edit_delay_average_seconds === null || summary.first_edit_delay_average_seconds === undefined ? "" : `, в среднем через ${formatActivityTime(Math.round(summary.first_edit_delay_average_seconds))}`}; достижения — ${summary.achievements || 0}.`;
}

export function renderHints() {
  const panel = $("hint-panel");
  const list = $("hint-list");
  list.replaceChildren();
  panel.hidden = state.hints.length === 0;
  state.hints.slice(0, state.hintsUsed).forEach((hint, index) => {
    const item = document.createElement("div");
    item.className = "hint";
    const label = document.createElement("span");
    label.className = "hint-label";
    label.textContent = `Подсказка ${index + 1}`;
    const text = document.createElement("span");
    text.textContent = hint;
    item.append(label, text);
    list.append(item);
  });
  $("hint-button").hidden = state.hintsUsed >= state.hints.length;
  $("hint-button").textContent = `Показать подсказку ${state.hintsUsed + 1}`;
}

export function buildLessonToc() {
  const toc = $("lesson-toc");
  const content = $("content");
  if (!toc || !content) return;
  toc.replaceChildren();
  const headings = Array.from(content.querySelectorAll("h2"));
  toc.hidden = headings.length < 2;
  if (headings.length < 2) return;
  const label = document.createElement("span");
  label.className = "lesson-toc-label";
  label.textContent = "Разделы:";
  toc.append(label);
  headings.forEach((heading, idx) => {
    const id = `lesson-sec-${idx + 1}`;
    heading.id = id;
    const link = document.createElement("a");
    link.href = `#${id}`;
    link.textContent = heading.textContent.trim();
    link.addEventListener("click", (event) => {
      event.preventDefault();
      heading.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    toc.append(link);
  });
}
