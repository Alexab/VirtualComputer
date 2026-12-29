import { $ } from "./dom.js";
import { request, requestBlob, state } from "./api.js";

let active = null;
let loading = false;
let downloading = false;

const bytes = size => size.toLocaleString("ru-RU") + " Б";

export function projectRequirements(project) {
  const language = project.language === "asm" ? `Ассемблер · набор команд ${project.isa_version}` : "Python";
  const parts = [language, `профиль устройств ${project.device_profile || 2}`];
  if (project.required_devices?.length) parts.push(project.required_devices.join(", "));
  return `${parts.join(" · ")}. Нужен Virtual Computer ${project.minimum_vcomputer || "0.1.0"} или новее.`;
}

function updateSize() {
  const selected = active.rows.filter(row => row.input.checked);
  const total = selected.reduce((sum, row) => sum + row.size, 0);
  $("export-size").textContent = `Выбрано файлов — ${selected.length} из ${active.rows.length}. До сжатия — ${bytes(total)}.`;
}

function fileRow(file) {
  const row = document.createElement("label");
  const input = document.createElement("input");
  input.type = "checkbox";
  input.value = file.path;
  input.checked = true;
  input.disabled = file.required;
  const name = document.createElement("span");
  name.textContent = file.path;
  const size = document.createElement("small");
  size.textContent = bytes(file.size);
  row.append(input, name, size);
  return { row, input, size: file.size };
}

export async function reviewProject(project, onDownload) {
  if (loading || active) return;
  loading = true;
  try {
    const data = await request("/api/portfolio/export-preview", "POST", { id: project.id });
    if (state.view !== "portfolio") return;
    const rows = data.files.map(fileRow);
    const legend = document.createElement("legend");
    legend.textContent = "Файлы проекта";
    $("export-files").replaceChildren(legend, ...rows.map(item => item.row));
    $("export-description").textContent = [data.title, data.description, data.skills.join(", "),
      `Файл запуска — ${data.entry}. ${projectRequirements(data)}`]
      .filter(Boolean).join("\n");
    $("export-error").textContent = "";
    active = { id: project.id, title: data.title, fingerprint: data.fingerprint, rows, onDownload };
    updateSize();
    $("export-dialog").showModal();
  } finally {
    loading = false;
  }
}

async function download() {
  if (!active || downloading) return;
  const { id, title, fingerprint, rows, onDownload } = active;
  const exclude = rows.filter(item => !item.input.checked).map(item => item.input.value);
  downloading = true;
  $("export-files").disabled = $("export-confirm").disabled = $("export-cancel").disabled = true;
  try {
    const blob = await requestBlob("/api/portfolio/export", { id, fingerprint, exclude });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${id.slice(0, 10)}.vcproject`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    $("export-dialog").close();
    onDownload(title);
  } catch (error) {
    $("export-error").textContent = error.message;
  } finally {
    downloading = false;
    $("export-files").disabled = $("export-confirm").disabled = $("export-cancel").disabled = false;
    if ($("export-dialog").open) $("export-cancel").focus();
  }
}

export function bindProjectExport() {
  $("export-files").addEventListener("change", updateSize);
  $("export-confirm").addEventListener("click", download);
  $("export-cancel").addEventListener("click", () => $("export-dialog").close());
  $("export-dialog").addEventListener("cancel", event => {
    if (downloading) event.preventDefault();
  });
  $("export-dialog").addEventListener("close", () => { active = null; });
}
