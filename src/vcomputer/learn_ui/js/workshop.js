import { $ } from "./dom.js";
import { request, state } from "./api.js";
import { allowedAction, renderExperimentProgress, sameAttempt } from "./experiment.js";

const field = (name) => $(`workshop-${name}`);
const stages = { predict: "Прогноз", practice: "Практика", transfer: "Новая задача" };
const labels = Object.keys(stages);
const unknown = "Пока не знаю";
const selected = () => field("choices").querySelector("input:checked")?.value;
let current = null;
let pendingSave = null;
let saveTimer;
let operation = "";

export function attemptLabels(attempts) {
  // Новые попытки приходят первыми. Номер прошлой работы остаётся прежним.
  return attempts.map((attempt, i) => ({
    ...attempt, number: attempts.length - i,
    label: `№ ${attempts.length - i} · ${stages[attempt.stage]}${attempt.passed ? " · пройдена" : ""}`,
  }));
}

export function predictionSummary({ stage, options, result, answer }) {
  if (stage !== "predict" || !result?.prediction) return "";
  const choice = result.prediction;
  const text = choice === "unknown" ? unknown : options[Number(choice)];
  if (!result.passed || !Number.isInteger(answer)) return `Ваш прогноз — «${text}».`;
  if (choice === String(answer)) return `Ваш прогноз подтвердился — «${text}».`;
  const start = choice === "unknown" ? "" : `Ваш прогноз — «${text}». `;
  return `${start}Получилось — «${options[answer]}».`;
}

export function workshopStatus(data, choice, code) {
  const predict = data.stage === "predict";
  const dirty = !predict && !data.unavailable && code !== data.code.replace(/\r\n?/g, "\n");
  const needsPrediction = predict && (!choice || choice !== data.prediction);
  const changed = Boolean(data.result && (dirty || data.changed_after_run || needsPrediction));
  const ready = Boolean(!data.running && !data.unavailable && !needsPrediction);
  return { dirty, needsPrediction, changed, ready, passed: ready && !changed && Boolean(data.result?.passed) };
}

const status = () => workshopStatus(current, selected(), field("code").value);

function renderEntry() {
  const { attempts, title, completed } = current;
  field("open").textContent = `${attempts.length ? "Продолжить опыт" : "Короткий опыт"} · ${title}`;
  field("summary").textContent = completed.includes("transfer")
    ? "Новая задача решена" : completed.length ? `Выполнено шагов — ${completed.length} из 3`
      : "Прогноз, практика и новая задача. Работа урока сохранится отдельно.";
}

function updateControls() {
  const { stage, unavailable, running, hints_used: used } = current;
  const waiting = running && !unavailable;
  const locked = Boolean(operation || waiting);
  const predict = stage === "predict";
  const last = stage === "transfer";
  const { dirty, needsPrediction, changed, ready, passed } = status();
  field("dialog").setAttribute("aria-busy", String(locked));
  field("code").readOnly = Boolean(locked || predict || unavailable);
  field("status").textContent = operation === "run" || waiting ? "Проверяю программу…"
    : pendingSave ? "Сохраняю…" : dirty ? "Есть несохранённые изменения"
      : predict ? "Пример для чтения" : "Сохранено";
  field("save").hidden = predict;
  field("save").disabled = locked || !dirty;
  field("forecast").disabled = locked;
  field("predict").hidden = !predict;
  field("predict").disabled = locked || !selected() || !needsPrediction;
  field("predict").textContent = needsPrediction ? "Сохранить прогноз" : "Прогноз сохранён";
  field("run").disabled = locked || !ready;
  field("changed").hidden = !changed;
  field("hint").disabled = locked || used >= 3;
  field("hint").textContent = used >= 3 ? "Все подсказки открыты" : `Подсказка ${used + 1} из 3`;
  field("next").hidden = !passed || last;
  field("next").textContent = predict ? "Перейти к практике" : "Решить новую задачу";
  field("finish").hidden = field("apply").hidden = !passed || !last;
  for (const id of ["next", "finish", "projects", "retry", "restart", "attempt", "close"]) {
    field(id).disabled = locked;
  }
}

function text(tag, value) {
  const el = document.createElement(tag);
  el.textContent = value;
  return el;
}

export function renderObservations(table, rows) {
  table.hidden = !rows.length;
  table.tBodies[0].replaceChildren(...rows.map(({ label, before, after, ok, note }) => {
    const row = document.createElement("tr");
    row.classList.toggle("mismatch", !ok);
    const heading = text("th", label);
    heading.scope = "row";
    const verdict = document.createElement("td");
    verdict.append(text("strong", ok ? "Верно" : "Проверьте"));
    if (note) verdict.append(text("span", note));
    row.append(heading, text("td", before), text("td", after), verdict);
    return row;
  }));
}

function renderResult() {
  const { result, stage, changed_after_run: changed, challenge, explanation, skill_id: skill } = current;
  field("result").hidden = !result;
  field("expected").hidden = Boolean(result);
  field("expected").textContent = stage === "predict"
    ? "Сохраните прогноз и нажмите «Запустить опыт». Сравните результат в таблице со своим ответом."
    : "Измените код и нажмите «Запустить опыт». В таблице появятся результаты проверки.";
  renderObservations(field("table"), result?.rows || []);
  field("message").textContent = result?.message || "";
  field("message").className = result?.passed ? "success" : "error";
  field("details").hidden = !result?.details;
  field("details").textContent = result?.details || "";
  field("verdict").textContent = predictionSummary(current);
  field("explanation").textContent = result?.passed && !changed
    ? (stage === "predict" ? explanation : challenge) : "";
  const name = state.progress?.skill_names?.[skill] || current.title;
  field("application").textContent = `Где ещё пригодится навык «${name}»? Выберите свой проект и опишите пример. Это самооценка, её можно дополнить позже.`;
}

function renderAttempt() {
  const { stage, title, instruction, unavailable, attempts, code, prediction, options, completed } = current;
  const predict = stage === "predict";
  const choices = attemptLabels(attempts);
  const active = choices.find(item => item.active);
  Object.assign(field("dialog").dataset, {
    stage, attempt: current.attempt_id, variant: current.variant, unit: current.unit_id,
  });
  field("step").textContent = `${labels.indexOf(stage) + 1} из 3 · ${stages[stage]} · Попытка № ${active.number}`;
  field("title").textContent = title;
  field("instruction").textContent = instruction;
  field("instruction").hidden = field("layout").hidden = Boolean(unavailable);
  field("unavailable").hidden = !unavailable;
  field("unavailable").textContent = unavailable
    ? `${unavailable} Выберите другую работу или нажмите «Новая попытка». Прежняя работа останется на месте.` : "";
  field("attempt").replaceChildren(...choices.map(item =>
    new Option(item.label, item.attempt_id, false, item.active)));
  field("restart").hidden = predict;
  field("retry").textContent = stage === "transfer" ? "Новая попытка с другими условиями" : "Новая попытка";
  field("editor-label").textContent = predict ? "Программа опыта" : "Измените программу";
  field("editor-note").textContent = predict ? "Сначала прочитайте код. На следующем шаге вы сможете его изменить."
    : "Черновик сохраняется автоматически в отдельном файле. Код урока не изменится.";
  field("code").value = code;
  field("forecast").hidden = !predict;
  field("question").textContent = predict ? current.question : "";
  field("choices").replaceChildren();
  if (predict) {
    [...options, unknown].forEach((value, index) => {
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "workshop-prediction";
      radio.value = index < options.length ? String(index) : "unknown";
      radio.checked = radio.value === prediction;
      const label = document.createElement("label");
      label.append(radio, text("span", value));
      field("choices").append(label);
    });
  }
  field("hints").hidden = stage !== "practice";
  field("hint-list").replaceChildren(...current.hints.map(hint => text("li", hint)));
  renderExperimentProgress("workshop", current, labels.map(key => [stages[key], completed.includes(key)]));
  renderResult();
  renderEntry();
  updateControls();
}

function showError(error) {
  const alert = field(field("dialog").open ? "error" : "load-error");
  alert.textContent = error.message;
  alert.hidden = false;
  alert.scrollIntoView({ block: "nearest" });
}

function showDialog() {
  renderAttempt();
  if (!field("dialog").open) field("dialog").showModal();
  field("dialog").scrollTop = 0;
  field("title").focus({ preventScroll: true });
  if (current.running && !current.unavailable) poll(current);
}

function showResult() {
  field("observations").focus({ preventScroll: true });
  field("observations").scrollIntoView({ block: "nearest" });
}

const get = (id, track) => request(`/api/workshop?id=${encodeURIComponent(id)}&track=${encodeURIComponent(track)}`);
const post = (action, data = {}) => request("/api/workshop", "POST", {
  id: current.unit_id, track: current.track, attempt_id: current.attempt_id, action, ...data,
});

// F5 не повторяет запуск. Читаем результат именно той попытки, которую открыли.
function poll(attempt) {
  window.setTimeout(async () => {
    if (current !== attempt || !field("dialog").open) return;
    try {
      const incoming = await get(attempt.unit_id, attempt.track);
      if (current !== attempt || !field("dialog").open) return;
      if (!sameAttempt(attempt, incoming) || attempt.unit_id !== incoming.unit_id) {
        field("dialog").close();
        current = null;
        throw new Error("Опыт изменён в другой вкладке. Откройте его заново.");
      }
      if (incoming.running && !incoming.unavailable) return poll(attempt);
      current = incoming;
      renderAttempt();
      if (current.result) showResult();
    } catch (error) {
      if (current === attempt) {
        current.running = false;
        updateControls();
      }
      showError(error);
    }
  }, 600);
}

export async function loadWorkshop(unit, track) {
  const id = unit.id;
  field("entry").hidden = true;
  if (field("dialog").open) return;
  current = null;
  if (!state.units.find(item => item.id === id)?.workshop) return;
  field("open").disabled = true;
  field("open").textContent = "Открыть опыт";
  field("summary").textContent = "";
  field("load-error").hidden = field("error").hidden = true;
  try {
    const data = await get(id, track);
    if (state.active !== id || state.track !== track) return;
    current = data;
    renderEntry();
    field("entry").hidden = !data.available;
    if (data.active && data.available && location.hash !== "#/portfolio" && !$("experiment-dialog").open) showDialog();
  } catch (error) {
    if (state.active !== id || state.track !== track) return;
    field("entry").hidden = false;
    showError(error);
  } finally {
    field("open").disabled = false;
  }
}

// Не подставляем серверную копию в редактор: пользователь мог дописать строку за время запроса.
async function saveDraft() {
  if (pendingSave) await pendingSave;
  if (!status().dirty) return;
  pendingSave = post("save", { code: field("code").value, sha256: current.sha256 });
  updateControls();
  try {
    current = await pendingSave;
    field("error").hidden = true;
  } finally {
    pendingSave = null;
    updateControls();
  }
}

async function act(action, data = {}) {
  if (operation || current?.active && current.running && !current.unavailable) return;
  if (!current) {
    await loadWorkshop({ id: state.active }, state.track);
    if (!current || field("dialog").open) return;
  }
  if (!allowedAction(current, action)) return;
  clearTimeout(saveTimer);
  operation = action;
  field("open").disabled = true;
  field("load-error").hidden = field("error").hidden = true;
  if (field("dialog").open) updateControls();
  try {
    if (pendingSave) await pendingSave;
    if (action !== "run" && action !== "open") await saveDraft();
    if (action === "save") return;
    if (action === "run") data = { code: field("code").value, sha256: current.sha256, prediction: current.prediction };
    const incoming = await post(action, data);
    if (action === "open" && (incoming.unit_id !== state.active || incoming.track !== state.track ||
          state.view !== "learn" || $("experiment-dialog").open)) return;
    if (action === "run" && !sameAttempt(current, incoming)) {
      field("dialog").close();
      current = null;
      showError(new Error("Опыт изменён в другой вкладке. Откройте его заново."));
      return;
    }
    current = incoming;
    if (action === "close") {
      field("dialog").close();
      renderEntry();
    } else if (action === "run" || action === "predict" || action === "hint") {
      renderAttempt();
    } else showDialog();
  } catch (error) {
    field("attempt").value = current.attempt_id;
    showError(error);
    return;
  } finally {
    operation = "";
    field("open").disabled = false;
    if (field("dialog").open) updateControls();
  }
  if (action === "run") showResult();
  if (action === "predict") field("run").focus();
  if (action === "close") field("open").focus();
}

export function bindWorkshopEvents({ onProjects }) {
  for (const action of ["open", "close", "save", "run", "next", "retry", "restart", "hint"]) {
    field(action).addEventListener("click", () => act(action));
  }
  field("predict").addEventListener("click", () => act("predict", { prediction: selected() }));
  field("forecast").addEventListener("change", updateControls);
  field("attempt").addEventListener("change", event => act("select", { target_id: event.target.value }));
  field("finish").addEventListener("click", () => act("close"));
  field("projects").addEventListener("click", async () => {
    const skillId = current.skill_id;
    await act("close");
    if (!field("dialog").open && !state.offline) onProjects(skillId);
  });
  field("dialog").addEventListener("cancel", event => {
    event.preventDefault();
    act("close");
  });
  field("code").addEventListener("input", () => {
    updateControls();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => saveDraft().catch(showError), 650);
  });
  field("code").addEventListener("keydown", event => {
    if (!event.ctrlKey && !event.metaKey) return;
    if (event.code === "KeyS") {
      event.preventDefault();
      if (!field("save").disabled) act("save");
    } else if (event.key === "Enter" && !field("run").disabled) {
      event.preventDefault();
      act("run");
    }
  });
  window.addEventListener("beforeunload", event => {
    if (field("dialog").open && (status().dirty || pendingSave)) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}
