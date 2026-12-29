import { $, formatActivityTime } from "./dom.js";
import { state } from "./api.js";

// Старые списки сохраняются при обновлении, но не содержат версии проверенных условий.
export function unitStatus(unit, evidence = []) {
  const checks = evidence.filter(row => row.id === unit.id && row.source ===
    (unit.category === "project" ? "project" : "lesson"));
  const current = checks.filter(row => !row.previous_version);
  const mastered = unit.category !== "project" && current.some(row => row.stage === "transfer");
  const practice = unit.category === "project" ? "technical" : "practice";
  const completed = mastered || current.some(row => row.stage === practice);
  const history = checks.length > current.length || Boolean((unit.mastered && !mastered) || (unit.completed && !completed));
  return { completed, mastered, history };
}

export function renderUnits(onSelectUnit) {
  const nav = $("units");
  nav.replaceChildren();
  const results = state.units.map(unit => unitStatus(unit, state.progress?.evidence));
  const completed = results.filter(result => result.completed).length;
  const confirmed = results.filter(result => result.mastered).length;
  const archived = results.filter(result => result.history && !result.completed).length;
  $("progress-count").textContent = `${completed} / ${state.units.length} · ${confirmed} подтверждено` +
    (archived ? ` · в истории ${archived}` : "");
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
    const result = results[index];
    const button = document.createElement("button");
    button.className = `unit-button${result.completed ? " done" : ""}${result.mastered ? " mastered" : ""}`;
    button.type = "button";
    button.disabled = state.codeLoading || state.routeLoading;
    button.setAttribute("aria-current", unit.id === state.active ? "step" : "false");
    const number = document.createElement("span");
    number.className = "unit-number";
    number.textContent = String(unit.position || index + 1);
    if (unit.lesson_number) {
      button.title = `Шаг ${number.textContent} маршрута · Урок ${unit.lesson_number} основного курса`;
      number.setAttribute("aria-label", button.title);
    }
    const title = document.createElement("span");
    title.className = "unit-title";
    title.textContent = unit.title;
    const check = document.createElement("span");
    check.className = "unit-check";
    check.textContent = result.mastered ? "★" : result.completed ? "✓" : result.history ? "↺" : "";
    const label = result.mastered ? "Решена новая задача" : result.completed
      ? unit.category === "project" ? "Проверен запуск" : "Практика выполнена"
      : result.history ? "Зачёт сохранён в истории. Можно проверить текущую версию."
      : unit.viewed ? "Материал открыт" : "Ещё не открыто";
    check.setAttribute("aria-label", label);
    check.title = label;
    button.append(number, title, check);
    button.addEventListener("click", () => onSelectUnit(unit.id));
    nav.append(button);
  });
}

export function skillApplications(entries, skillId) {
  return (entries || []).filter((item) => item.skill_id === skillId).map((item) => {
    const teacher = item.source === "teacher";
    return {
      changed: item.changed,
      text: item.changed ? `«${item.title}» — проект изменён после ${teacher ? "отзыва" : "самооценки"}`
        : `Применён в проекте «${item.title}» · ${teacher ? "отзыв преподавателя" : "самооценка"}`,
    };
  });
}

export function skillStatus(skill, progress) {
  const entries = (progress.evidence || []).filter(row => row.skills?.includes(skill));
  const checks = entries.filter(row => row.stage !== "applied");
  const valid = checks.filter(row => !row.previous_version);
  const recent = valid.find(row => row.stage === "transfer") ||
    valid.find(row => row.stage === "practice") || valid[0] || checks[0];
  const history = progress.practiced_skills?.includes(skill) || progress.mastered_skills?.includes(skill);
  // Оценки проектов портфолио есть и в общей сводке, и в project_assessments.
  const applications = skillApplications(progress.project_assessments, skill);
  for (const row of entries.filter(entry => entry.stage === "applied")) {
    if (progress.project_assessments?.some(item => item.project_id === row.id && item.skill_id === skill)) continue;
    applications.push({ text: row.title + " · " + evidenceLabel(row), changed: Boolean(row.changed),
      previous: Boolean(row.previous_version) });
  }
  const applied = applications.some(item => !item.changed && !item.previous);
  const practiced = Boolean(recent && !recent.previous_version && ["practice", "transfer"].includes(recent.stage));
  const status = practiced ? (recent.stage === "transfer" ? "Подтверждён" : "В практике")
    : valid.length ? "Есть наблюдение" : applied ? "Есть оценка проекта"
    : history || recent || applications.length ? "Есть в истории" : "Впереди";
  return { status, practiced, recent, applications };
}

export function evidenceLabel(item) {
  const sources = { lesson: "Урок", project: "Проект", workshop: "Опыт", experiment: "Опыт с буквами",
    cpu: "Процессор", lab: "Виртуальный стенд", self: "Самооценка", teacher: "Отзыв преподавателя" };
  const stages = { practice: "практика", transfer: "новая задача", applied: "применение",
    predict: "наблюдение", technical: "запуск и записка" };
  const language = { asm: "Ассемблер", python: "Python" }[item.language];
  const route = { junior: "детский маршрут", adult: "взрослый маршрут" }[item.track];
  const openedReview = item.full_solution || (item.source === "lesson" && item.hints_used === 3);
  const help = openedReview ? "открыт разбор" : item.assisted ? "с подсказками"
    : item.assisted === false ? "без открытых подсказок" : "";
  const stage = item.source === "lesson" && item.id?.startsWith("lab_") && item.stage === "practice"
    ? "упражнение по образцу" : stages[item.stage];
  return [sources[item.source], language, route, stage, help,
    item.from_blank && "из пустого файла", item.explained && "есть своё объяснение",
    item.previous_version && "предыдущая версия задания",
    item.changed && "работа изменена"].filter(Boolean).join(" · ");
}

export function renderProgress() {
  if (!state.progress) return;
  $("workspace-path").textContent = state.progress.workspace_path || "Путь к папке недоступен.";
  const evidence = state.progress.evidence || [];
  const history = $("learning-evidence");
  if (history) {
    history.replaceChildren();
    if (!evidence.length) history.textContent = "Здесь появятся результаты проверок и самооценок.";
    for (const entry of evidence) {
      const item = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = entry.title;
      item.append(title, document.createElement("br"), evidenceLabel(entry));
      history.append(item);
    }
  }
  const skills = new Map();
  state.units.forEach((unit) => (unit.skills || []).forEach((skill) => skills.set(skill, true)));
  const skillList = $("skills");
  skillList.replaceChildren();
  [...skills.keys()].forEach((skill) => {
    const row = document.createElement("div");
    row.className = "skill-item";
    row.dataset.skillId = skill;
    const result = skillStatus(skill, state.progress);
    row.dataset.practiced = result.practiced;
    const label = document.createElement("strong");
    label.textContent = state.progress.skill_names[skill] || skill;
    const status = document.createElement("span");
    status.textContent = result.status;
    row.append(label, status);
    const { recent, applications } = result;
    if (recent || applications.length || status.textContent === "Есть в истории") {
      const note = document.createElement("small");
      note.className = "skill-application";
      if (recent) note.textContent = recent.title + " · " + evidenceLabel(recent);
      else if (!applications.length) note.textContent = "Отметка сохранена из истории обучения.";
      for (const application of applications) {
        if (note.childNodes.length) note.append(document.createElement("br"));
        note.append(application.text);
      }
      note.dataset.changed = applications.some(item => item.changed);
      row.append(note);
    }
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
    label.textContent = ["С чего начать", "Часть решения", "Разбор"][index];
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
