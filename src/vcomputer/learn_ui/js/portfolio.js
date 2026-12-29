import { $, joinPath, parseSkills } from "./dom.js";
import { request, state } from "./api.js";
import { saveCode } from "./editor.js";
import { bindProjectExport, projectRequirements, reviewProject } from "./project-export.js";
import { renderProgress } from "./catalog.js";
import { showFeedback } from "./results.js";

let pollRunHook = null;
let ensureProjectHook = null;
let skillNames = {};
let suggestedSkill = null;
let assessing = null;
let saving = false;
// Черновики живут только в открытой вкладке, отдельно для каждого проекта и навыка.
const drafts = new Map();
const draftKey = (skill) => JSON.stringify([assessing.id, skill]);

export function setPortfolioHooks({ pollRun, ensureProject }) {
  pollRunHook = pollRun;
  ensureProjectHook = ensureProject;
}

export function setPortfolioMessage(message, kind = "") {
  const box = $("portfolio-feedback");
  if (!box) return;
  box.textContent = message || "";
  box.className = `feedback ${kind}`;
}

export function initialSkill(project, names, suggested) {
  const known = (id) => Object.hasOwn(names, id);
  if (suggested && known(suggested)) return suggested;
  const saved = (project.assessments || []).filter((entry) => known(entry.skill_id));
  return saved.find((entry) => entry.changed)?.skill_id || saved[0]?.skill_id ||
    (project.skills || []).find(known) || "";
}

export function assessmentAnswers(where, why) {
  return { where: where.trim(), why: why.trim() };
}

export function suggestApplication(skillId) {
  suggestedSkill = skillId || null;
  const prompt = $("portfolio-assessment-prompt");
  prompt.hidden = !suggestedSkill;
  if (suggestedSkill) {
    prompt.textContent = `Навык «${skillNames[skillId] || skillId}». Выберите свой проект и нажмите «Самооценка». Можно создать новый проект и вернуться к самооценке позже.`;
    const target = $("portfolio-list").querySelector(".assessment-open") || $("new-project-title");
    target.focus();
  }
}

export async function refreshProjectSkills() {
  const progress = await request("/api/progress");
  state.progress = progress;
  renderProgress();
}

async function fetchProjects() {
  const data = await request("/api/portfolio");
  state.portfolio = data.projects || [];
  skillNames = data.skill_names || state.progress?.skill_names || {};
}

function renderAssessmentList(list, project) {
  const entries = project.assessments || [];
  list.hidden = !entries.length;
  list.replaceChildren(...entries.map((item) => {
    const row = document.createElement("li");
    row.dataset.skillId = item.skill_id;
    row.dataset.changed = item.changed;
    const skill = Object.hasOwn(skillNames, item.skill_id) ? skillNames[item.skill_id] : item.skill_id;
    row.textContent = item.changed ? `${skill} — проект изменён после самооценки` : `${skill} · самооценка`;
    return row;
  }));
}

function assessmentMessage(message, kind = "") {
  $("assessment-status").textContent = message;
  $("assessment-status").className = `feedback ${kind}`;
}

function chosenAssessment() {
  return (assessing.assessments || []).find((item) => item.skill_id === $("assessment-skill").value);
}

function renderAnswers() {
  const skill = $("assessment-skill").value;
  const entry = chosenAssessment();
  const draft = drafts.get(draftKey(skill));
  for (const name of ["where", "why"]) {
    const input = $(`assessment-${name}`);
    input.disabled = !skill;
    input.value = draft?.[name] ?? entry?.[name] ?? "";
    input.setCustomValidity("");
  }
  $("assessment-changed").hidden = !entry?.changed;
  $("assessment-remove").hidden = !entry;
  $("assessment-save").disabled = !skill;
  assessmentMessage(draft ? "В этой вкладке есть несохранённый черновик." : "");
}

function openAssessment(id) {
  assessing = state.portfolio.find((item) => item.id === id);
  const picker = $("assessment-skill");
  $("assessment-title").textContent = `Навык в проекте «${assessing.title}»`;
  picker.replaceChildren(new Option("Выберите навык", ""));
  for (const [skill, label] of Object.entries(skillNames)) {
    picker.append(new Option(label, skill));
  }
  picker.value = initialSkill(assessing, skillNames, suggestedSkill);
  renderAnswers();
  $("assessment-dialog").showModal();
  picker.focus();
}

function rememberDraft(event) {
  event.target.setCustomValidity("");
  const entry = chosenAssessment();
  const key = draftKey($("assessment-skill").value);
  const where = $("assessment-where").value;
  const why = $("assessment-why").value;
  if (where === (entry?.where || "") && why === (entry?.why || "")) {
    drafts.delete(key);
    assessmentMessage("");
  } else {
    drafts.set(key, { where, why });
    assessmentMessage("Есть несохранённый черновик. Он доступен в этой вкладке до перезагрузки.");
  }
}

async function submitAssessment(remove) {
  const skill = $("assessment-skill").value;
  if (saving || !skill) return;
  const body = { id: assessing.id, skill_id: skill };
  if (!remove) {
    const answers = assessmentAnswers($("assessment-where").value, $("assessment-why").value);
    for (const name of ["where", "why"]) {
      if (!answers[name]) {
        const input = $(`assessment-${name}`);
        input.setCustomValidity("Напишите ответ своими словами.");
        input.reportValidity();
        return;
      }
    }
    Object.assign(body, answers);
  }
  const form = $("assessment-form");
  saving = true;
  for (const control of form.elements) control.disabled = true;
  form.setAttribute("aria-busy", "true");
  assessmentMessage(remove ? "Отзываю самооценку…" : "Сохраняю самооценку…");
  try {
    await request(remove ? "/api/portfolio/unassess" : "/api/portfolio/assess", "POST", body);
    drafts.delete(draftKey(skill));
    await Promise.all([fetchProjects(), refreshProjectSkills()]);
    const updated = state.portfolio.find((item) => item.id === body.id);
    if (!updated) throw new Error("Проект недоступен. Закройте окно и обновите список.");
    assessing = updated;
    for (const card of $("portfolio-list").children) {
      if (card.dataset.projectId === body.id) renderAssessmentList(card.querySelector(".assessment-list"), assessing);
    }
    renderAnswers();
    assessmentMessage(remove ? "Самооценка отозвана. Проект сохранён." : "Самооценка сохранена в учебной папке.", "success");
  } catch (error) {
    assessmentMessage(error.message, "error");
  } finally {
    saving = false;
    for (const control of form.elements) control.disabled = false;
    form.setAttribute("aria-busy", "false");
    $("assessment-skill").focus({ preventScroll: true });
  }
}

export function projectSources(project) {
  const entry = project.entry || "main.py";
  return [entry, ...project.files.filter(name => name !== entry &&
    (/\.(py|asm|toml|md)$/i.test(name) || name === project.circuit))];
}

export function canOpenLab(project) {
  return !project.read_only && !project.compatibility_error &&
    project.device_profile === 3 && project.circuit === "circuit.json";
}

export async function readProjectText(project, name) {
  if (project.read_only) return project.sources[name];
  const result = await request("/api/portfolio/source", "POST", { id: project.id, name });
  return result.text;
}

function sourceView(project, body, expanded) {
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "button quiet";
  const viewer = document.createElement("div");
  viewer.className = "project-source";
  viewer.id = project.read_only ? "source-preview" : "source-" + project.id;
  toggle.setAttribute("aria-controls", viewer.id);
  const select = document.createElement("select");
  select.setAttribute("aria-label", `Файл для просмотра · ${project.title}`);
  for (const name of projectSources(project)) {
    select.add(new Option(name, name));
  }
  const code = document.createElement("pre");
  code.tabIndex = 0;
  code.setAttribute("aria-label", "Исходный текст, только чтение");
  const notice = document.createElement("p");
  notice.textContent = project.read_only ? "Только просмотр. Файлы остаются в архиве. После обновления откройте пакет снова."
    : project.language === "asm"
    ? "Проверьте команды и настройки виртуального компьютера перед запуском."
    : "Проверьте код и настройки перед запуском. Python получит доступ к файлам с вашими правами.";
  viewer.append(notice, select, code);
  body.append(toggle, viewer);
  let version = 0;
  async function read() {
    const ticket = ++version;
    code.textContent = "Читаю файл…";
    try {
      const text = await readProjectText(project, select.value);
      if (ticket === version) code.textContent = text || "Пустой файл";
    } catch (error) {
      if (ticket === version) code.textContent = error.message;
    }
  }
  function show(visible) {
    viewer.hidden = !visible;
    toggle.setAttribute("aria-expanded", String(visible));
    toggle.textContent = visible ? "Свернуть исходники" : "Посмотреть исходники";
    if (visible) read();
  }
  toggle.addEventListener("click", () => show(viewer.hidden));
  select.addEventListener("change", read);
  show(expanded);
}

export async function loadPortfolio(showSourceFor = null, preview = null) {
  await fetchProjects();
  const list = $("portfolio-list");
  list.replaceChildren();
  const projects = preview ? [preview, ...state.portfolio] : state.portfolio;
  if (!projects.length) {
    const empty = document.createElement("p");
    empty.className = "portfolio-empty";
    empty.textContent = "Пока нет сохранённых проектов. Создайте новый или добавьте работу из урока.";
    list.append(empty);
    return;
  }
  projects.forEach((project) => {
    const card = document.createElement("article");
    card.className = "portfolio-card";
    if (!project.read_only) card.dataset.projectId = project.id;
    if (project.preview) {
      const image = document.createElement("img");
      image.src = `data:image/png;base64,${project.preview}`;
      image.alt = `Снимок проекта «${project.title}»`;
      card.append(image);
    }
    const body = document.createElement("div");
    body.className = "portfolio-card-body";
    const title = document.createElement("h3");
    title.textContent = project.title;
    const description = document.createElement("p");
    description.textContent = project.description || "Описание не добавлено.";
    const skills = document.createElement("p");
    skills.className = "project-skills";
    const topics = (project.skills || []).map((s) => Object.hasOwn(skillNames, s) ? skillNames[s] : s);
    skills.textContent = `Темы проекта — ${topics.join(", ") || "не указаны"}`;
    const path = document.createElement("p");
    path.textContent = project.read_only ? `Исходник в архиве — ${project.entry}`
      : `Файл запуска: ${joinPath(project.path, project.entry || "main.py")}`;
    const files = document.createElement("details");
    const filesSummary = document.createElement("summary");
    filesSummary.textContent = `Файлы для пакета (${project.file_count || 0})`;
    const fileList = document.createElement("ul");
    (project.files || []).forEach((name) => {
      const item = document.createElement("li");
      item.textContent = name;
      fileList.append(item);
    });
    files.append(filesSummary, fileList);
    const version = document.createElement("p");
    version.className = "project-version";
    version.textContent = project.compatibility_error || projectRequirements(project);
    body.append(title, description, skills, path, version, files);
    sourceView(project, body, project.read_only || project.id === showSourceFor);
    if (project.read_only) {
      card.append(body);
      list.append(card);
      return;
    }
    const form = document.createElement("form");
    form.className = "portfolio-edit";
    const titleInput = document.createElement("input");
    titleInput.value = project.title;
    titleInput.maxLength = 80;
    titleInput.setAttribute("aria-label", "Название проекта");
    const descInput = document.createElement("textarea");
    descInput.value = project.description || "";
    descInput.maxLength = 2000;
    descInput.rows = 2;
    descInput.setAttribute("aria-label", "Описание проекта");
    const skillsInput = document.createElement("input");
    skillsInput.value = (project.skills || []).join(", ");
    skillsInput.maxLength = 500;
    skillsInput.setAttribute("aria-label", "Темы проекта через запятую");
    const save = document.createElement("button");
    save.type = "submit";
    save.className = "button quiet";
    save.textContent = "Сохранить описание";
    form.append(titleInput, descInput, skillsInput, save);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await request("/api/portfolio/update", "POST", {
          id: project.id,
          title: titleInput.value,
          description: descInput.value,
          skills: parseSkills(skillsInput.value),
        });
        setPortfolioMessage(`Описание проекта «${titleInput.value}» сохранено.`, "success");
        await loadPortfolio();
      } catch (error) {
        setPortfolioMessage(error.message, "error");
      }
    });
    const actions = document.createElement("div");
    actions.className = "portfolio-card-actions";
    const commands = [["Открыть код", "open"], ["Запустить", "run"], ["Экспортировать .vcproject", "export"]];
    if (canOpenLab(project)) {
      commands.unshift(["Открыть на стенде", "lab"]);
      const help = document.createElement("p");
      help.textContent = "На стенд перейдут схема и основной файл. Дополнительные файлы останутся в папке проекта.";
      body.append(help);
    }
    commands.forEach(([label, action]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = action === (canOpenLab(project) ? "lab" : "run") ? "button primary" : "button";
      button.textContent = label;
      button.disabled = Boolean(project.compatibility_error);
      button.addEventListener("click", () => runPortfolioAction(action, project));
      actions.append(button);
    });
    const previewInput = document.createElement("input");
    previewInput.type = "file";
    previewInput.accept = "image/png";
    previewInput.hidden = true;
    const previewLabel = document.createElement("label");
    previewLabel.className = "button";
    previewLabel.textContent = project.preview ? "Заменить снимок" : "Добавить снимок PNG";
    previewLabel.append(previewInput);
    previewInput.addEventListener("change", () => uploadPreview(project.id, previewInput.files[0]));
    actions.append(previewLabel);
    const assess = document.createElement("button");
    assess.className = "button assessment-open";
    assess.type = "button";
    assess.textContent = "Самооценка";
    assess.setAttribute("aria-label", `Самооценка проекта «${project.title}»`);
    assess.setAttribute("aria-haspopup", "dialog");
    assess.setAttribute("aria-controls", "assessment-dialog");
    assess.addEventListener("click", () => openAssessment(project.id));
    actions.append(assess);
    const attached = document.createElement("ul");
    attached.className = "assessment-list";
    attached.setAttribute("aria-label", "Применение навыков по самооценке");
    renderAssessmentList(attached, project);
    body.append(form, actions, attached);
    card.append(body);
    list.append(card);
  });
}

export async function loadSampleProjects() {
  const data = await request("/api/portfolio/samples");
  const list = $("sample-project-list");
  list.replaceChildren();
  (data.samples || []).forEach((sample) => {
    const card = document.createElement("article");
    card.className = "sample-project-card";
    const title = document.createElement("strong");
    title.textContent = sample.title;
    const description = document.createElement("p");
    description.textContent = sample.description;
    const skills = document.createElement("p");
    skills.textContent = `Навыки: ${(sample.skills || []).join(", ")}`;
    const button = document.createElement("button");
    button.className = "button quiet";
    button.type = "button";
    button.textContent = "Добавить в мои проекты";
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const imported = await request("/api/portfolio/sample", "POST", { id: sample.id });
        setPortfolioMessage(`Образец «${imported.title}» добавлен. Просмотрите main.py перед запуском.`, "success");
        await loadPortfolio(imported.id);
      } catch (error) {
        setPortfolioMessage(error.message, "error");
        button.disabled = false;
      }
    });
    card.append(title, description, skills, button);
    list.append(card);
  });
}

export async function runPortfolioAction(action, project) {
  try {
    if (action === "lab") {
      const sample = await request("/api/portfolio/lab", "POST", { id: project.id });
      if (await window.openLabExample(sample)) setPortfolioMessage("");
    } else if (action === "open") {
      await request("/api/portfolio/open", "POST", { id: project.id });
      setPortfolioMessage(`Файл ${joinPath(project.path, project.entry || "main.py")} открыт в редакторе.`, "success");
    } else if (action === "run") {
      state.inspectorAuto = true;
      const result = await request("/api/portfolio/run", "POST", {
        id: project.id,
        inspector: $("portfolio-inspector").checked,
      });
      state.activityRunContext = state.progress?.activity_enabled
        ? { screen: "portfolio", unit_id: null, track: state.track }
        : null;
      setPortfolioMessage(`Запущен сохранённый файл ${result.path}.`, "success");
      $("portfolio-run-output").classList.add("visible");
      $("portfolio-run-output").querySelector("code").textContent = `Запуск процесса ${result.pid}…`;
      $("portfolio-stop").disabled = false;
      if (pollRunHook) pollRunHook();
    } else {
      await reviewProject(project, title => setPortfolioMessage(`Пакет проекта «${title}» подготовлен.`, "success"));
    }
  } catch (error) {
    setPortfolioMessage(error.message, "error");
  }
}

export async function addActiveProjectToPortfolio() {
  try {
    if (!await saveCode()) return;
    if (ensureProjectHook) await ensureProjectHook();
    const result = await request("/api/portfolio/add", "POST", {
      id: state.active,
      track: state.track,
      title: $("portfolio-add").dataset.title,
      description: $("portfolio-add").dataset.description,
      skills: parseSkills($("portfolio-add").dataset.skills),
    });
    showFeedback(`«${result.title}» добавлен в портфолио.`, "success");
    if (state.view === "portfolio") await loadPortfolio();
  } catch (error) {
    showFeedback(error.message, "error");
  }
}

export async function importProjectFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".vcproject") || file.size > 15 * 1024 * 1024) {
    setPortfolioMessage("Выберите .vcproject размером не более 15 МиБ.", "error");
    return;
  }
  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(new Error("Не удалось прочитать выбранный пакет."));
      reader.readAsDataURL(file);
    });
    const imported = await request("/api/portfolio/import", "POST", { package: dataUrl.split(",", 2)[1] });
    if (imported.read_only) {
      setPortfolioMessage(`Проект «${imported.title}» открыт только для чтения. ${imported.compatibility_error}`, "error");
      await loadPortfolio(null, imported);
    } else {
      setPortfolioMessage(`Проект «${imported.title}» импортирован в новую папку. Просмотрите код перед запуском.`, "success");
      await loadPortfolio(imported.id);
    }
    $("portfolio-list").querySelector(".project-source:not([hidden]) select")?.focus();
  } catch (error) {
    setPortfolioMessage(error.message, "error");
  } finally {
    $("import-project-file").value = "";
  }
}

export async function uploadPreview(projectId, file) {
  if (!file) return;
  if (file.type !== "image/png" || file.size > 1024 * 1024) {
    setPortfolioMessage("Снимок должен быть PNG размером не более 1 МиБ.", "error");
    return;
  }
  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(new Error("Не удалось прочитать снимок."));
      reader.readAsDataURL(file);
    });
    await request("/api/portfolio/preview", "POST", { id: projectId, image: dataUrl.split(",", 2)[1] });
    setPortfolioMessage("Снимок PNG сохранён в проекте.", "success");
    await loadPortfolio();
  } catch (error) {
    setPortfolioMessage(error.message, "error");
  }
}

export function bindPortfolioEvents() {
  bindProjectExport();
  $("assessment-skill").addEventListener("change", renderAnswers);
  $("assessment-where").addEventListener("input", rememberDraft);
  $("assessment-why").addEventListener("input", rememberDraft);
  $("assessment-form").addEventListener("submit", (event) => {
    event.preventDefault();
    submitAssessment(false);
  });
  $("assessment-remove").addEventListener("click", () => submitAssessment(true));
  $("assessment-close").addEventListener("click", () => $("assessment-dialog").close());
  $("assessment-dialog").addEventListener("cancel", (event) => {
    if (saving) event.preventDefault();
  });
  window.addEventListener("beforeunload", (event) => {
    if (drafts.size) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  $("portfolio-add").addEventListener("click", addActiveProjectToPortfolio);
  $("portfolio-refresh").addEventListener("click", () => loadPortfolio().catch((error) => setPortfolioMessage(error.message, "error")));
  $("portfolio-stop").addEventListener("click", async () => {
    try {
      const result = await request("/api/stop", "POST", {});
      setPortfolioMessage(result.stopped ? "Программа остановлена." : "Программа уже завершилась.");
      if (pollRunHook) pollRunHook();
    } catch (error) {
      setPortfolioMessage(error.message, "error");
    }
  });
  $("create-project-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await request("/api/portfolio/create", "POST", {
        title: $("new-project-title").value,
        description: $("new-project-description").value,
        skills: parseSkills($("new-project-skills").value),
      });
      $("create-project-form").reset();
      setPortfolioMessage(`Создан проект «${result.title}» в папке ${result.path}.`, "success");
      await loadPortfolio();
    } catch (error) {
      setPortfolioMessage(error.message, "error");
    }
  });
  $("import-project-file").addEventListener("change", (event) => importProjectFile(event.target.files[0]));
}
