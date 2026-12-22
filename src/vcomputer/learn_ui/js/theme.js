import { $ } from "./dom.js";

const CALM_KEY = "vcomputer-calm-mode";
const THEME_KEY = "vcomputer-theme";

export function setCalmMode(enabled) {
  document.body.classList.toggle("calm-mode", enabled);
  const input = $("calm-mode");
  if (input) input.checked = enabled;
  try {
    localStorage.setItem(CALM_KEY, enabled ? "true" : "false");
  } catch (_) { /* хранилище может быть недоступно */ }
}

export function resolveTheme(mode) {
  if (mode === "dark" || mode === "light") return mode;
  if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

export function setThemeMode(mode) {
  const normalized = mode === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = normalized;
  const toggle = $("theme-mode");
  if (toggle) {
    toggle.setAttribute("aria-pressed", String(normalized === "dark"));
    toggle.textContent = normalized === "dark" ? "Светлая тема" : "Тёмная тема";
  }
  try {
    localStorage.setItem(THEME_KEY, normalized);
  } catch (_) { /* хранилище может быть недоступно */ }
}

export function initTheme() {
  try {
    setCalmMode(localStorage.getItem(CALM_KEY) === "true");
  } catch (_) {
    setCalmMode(false);
  }
  let savedTheme = null;
  try {
    savedTheme = localStorage.getItem(THEME_KEY);
  } catch (_) {
    savedTheme = null;
  }
  setThemeMode(savedTheme ? resolveTheme(savedTheme) : resolveTheme("auto"));

  const calmInput = $("calm-mode");
  if (calmInput) {
    calmInput.addEventListener("change", (event) => setCalmMode(event.target.checked));
  }
  const themeButton = $("theme-mode");
  if (themeButton) {
    themeButton.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      setThemeMode(next);
    });
  }
}
