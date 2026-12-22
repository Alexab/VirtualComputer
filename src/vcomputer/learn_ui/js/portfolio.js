import { $, joinPath, parseSkills } from "./dom.js";
import { request, requestBlob, state } from "./api.js";
import { showFeedback } from "./results.js";

let pollRunHook = null;
let ensureProjectHook = null;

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

export async function loadPortfolio() {
  const data = await request("/api/portfolio");
  state.portfolio = data.projects || [];
  const list = $("portfolio-list");
  list.replaceChildren();
  if (!state.portfolio.length) {
    const empty = document.createElement("p");
    empty.className = "portfolio-empty";
    empty.textContent = "Пока нет сохранённых проектов. Создайте новый или добавьте работу из урока.";
    list.append(empty);
    return;
  }
  state.portfolio.forEach((project) => {
    const card = document.createElement("article");
    card.className = "portfolio-card";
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
    skills.textContent = `Навыки: ${(project.skills || []).join(", ") || "не указаны"}`;
    const path = document.createElement("p");
    path.textContent = `Файл запуска: ${joinPath(project.path, project.entry || "main.py")}`;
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
    body.append(title, description, skills, path, files);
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
    skillsInput.setAttribute("aria-label", "Навыки проекта через запятую");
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
    [["Открыть код", "open"], ["Запустить", "run"], ["Экспортировать .vcproject", "export"]].forEach(([label, action]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = action === "run" ? "button primary" : "button";
      button.textContent = label;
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
    body.append(form, actions);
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
        await loadPortfolio();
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
    if (action === "open") {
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
      const blob = await requestBlob("/api/portfolio/export", { id: project.id });
      const href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = href;
      link.download = `${project.id.slice(0, 10)}.vcproject`;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(href);
      setPortfolioMessage(`Пакет проекта «${project.title}» подготовлен.`, "success");
    }
  } catch (error) {
    setPortfolioMessage(error.message, "error");
  }
}

export async function addActiveProjectToPortfolio() {
  try {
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
    setPortfolioMessage(`Проект «${imported.title}» импортирован в новую папку. Просмотрите код перед запуском.`, "success");
    await loadPortfolio();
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
