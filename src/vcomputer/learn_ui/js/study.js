import { request, state } from "./api.js";
import { $ } from "./dom.js";

const routes = { junior: "детский", adult: "взрослый" };
let saving = null;

export function selection() {
  return { id: state.active, track: state.track, task: state.study?.task, script: state.projectScript };
}

// Подпись при наведении недоступна с сенсорного экрана и с клавиатуры.
export function renderTerms() {
  const terms = $("lesson-terms");
  const list = terms.querySelector("dl");
  list.replaceChildren();
  for (const word of $("content").querySelectorAll("abbr[data-term]")) {
    const term = document.createElement("dt");
    const definition = document.createElement("dd");
    term.textContent = word.dataset.term;
    definition.textContent = word.title;
    list.append(term, definition);
  }
  terms.hidden = !list.childElementCount;
  terms.open = false;
}

export function renderStudy(unit) {
  state.study = unit;
  const transfer = unit.check_level === "transfer";
  const links = $("prerequisites");
  links.replaceChildren();
  links.hidden = !unit.prerequisites.length;
  if (!links.hidden) links.append(unit.category === "lab" ? "Что пригодится — " : "Полезно вспомнить ");
  unit.prerequisites.forEach((id, i) => {
    const link = document.createElement("a");
    link.href = "#/unit/" + encodeURIComponent(id);
    link.textContent = state.units.find(item => item.id === id)?.title || id;
    if (i) links.append(", ");
    links.append(link);
  });
  $("result-location").textContent = unit.result_location;
  $("experience-link").textContent = unit.experiment_prompt + " Опыт выполняется отдельно, в своей копии кода.";
  $("work-title").textContent = unit.category === "project" ? "Соберите свою игру"
    : transfer ? "Решите новую задачу" : "Измените код и запустите";
  $("switch-stage").hidden = !unit.can_switch_stage;
  $("switch-stage").textContent = transfer ? "Вернуться к практике" : "Открыть новую задачу";
  $("study-stage").textContent = unit.can_switch_stage
    ? "При смене задания код в этой попытке сохраняется."
    : "Автоматическая проверка и самооценка показаны отдельно.";
  $("alternate-work").hidden = !unit.other_track;
  if (unit.other_track) {
    $("alternate-work-text").textContent =
      "У маршрутов общие навыки и разные файлы. Здесь можно начать с заготовки или продолжить свою попытку.";
    $("resume-work").textContent = "Продолжить работу · " + routes[unit.other_track] + " маршрут";
  }
  $("why-question").textContent = unit.why_question;
  $("why-details").open = false;
  $("why-text").value = unit.explanation;
  $("why-state").textContent = unit.explanation ? "Ответ сохранён" : "";
  $("why-save").disabled = true;
  state.explanationDirty = false;
}

async function writeExplanation() {
  const owner = state.study;
  const text = $("why-text").value;
  try {
    await request("/api/study", "POST", { ...selection(), action: "explain", text, previous: owner.explanation });
    if (owner !== state.study) return false;
    owner.explanation = text;
    state.explanationDirty = $("why-text").value !== text;
    $("why-save").disabled = !state.explanationDirty;
    $("why-state").textContent = state.explanationDirty ? "Есть новые изменения" : "Ответ сохранён";
    return !state.explanationDirty;
  } catch (error) {
    if (owner === state.study) {
      $("why-state").textContent = error.message;
      $("why-details").open = true;
      $("why-details").scrollIntoView({ block: "nearest" });
    }
    return false;
  }
}

export function saveExplanation() {
  if (!saving) saving = writeExplanation().finally(() => { saving = null; });
  return saving;
}

export function bindStudy({ saveCode, loadUnit, setCodeLoading, showFeedback }) {
  $("why-text").addEventListener("input", () => {
    state.explanationDirty = $("why-text").value !== state.study.explanation;
    $("why-save").disabled = !state.explanationDirty;
    $("why-state").textContent = state.explanationDirty ? "Ответ ещё не сохранён" : "";
  });
  $("why-save").addEventListener("click", saveExplanation);
  $("resume-work").addEventListener("click", () => {
    if (state.codeLoading || state.routeLoading || !state.study?.other_track) return;
    $("track").value = state.study.other_track;
    $("track").dispatchEvent(new Event("change"));
  });
  $("switch-stage").addEventListener("click", async () => {
    if (state.codeLoading || state.routeLoading) return;
    setCodeLoading(true);
    try {
      if (!await saveCode()) return;
      const stage = state.study.check_level === "transfer" ? "practice" : "transfer";
      await request("/api/study", "POST", { ...selection(), action: "stage", stage });
      await loadUnit(state.active, { managedLoading: true, skipHashUpdate: true });
      $("check-prompt").scrollIntoView({ block: "nearest" });
    } catch (error) {
      showFeedback(error.message, "error");
    } finally {
      setCodeLoading(false);
    }
  });
}
