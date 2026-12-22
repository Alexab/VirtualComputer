export const $ = (id) => document.getElementById(id);

export function escapeText(value) {
  return String(value ?? "");
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function joinPath(base, leaf) {
  const sep = String(base || "").includes("\\") ? "\\" : "/";
  return `${String(base || "").replace(/[\\/]+$/, "")}${sep}${leaf}`;
}

export function parseSkills(value) {
  return String(value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function formatActivityTime(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const minutes = Math.floor(total / 60);
  const remainder = total % 60;
  return minutes ? `${minutes} мин ${remainder} с` : `${remainder} с`;
}

export function decodeBase64(value) {
  const raw = atob(value || "");
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}
