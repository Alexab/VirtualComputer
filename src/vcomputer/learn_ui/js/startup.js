// Keep recovery independent of the application module graph. No API request
// (especially save, check or run) is replayed automatically.
const retry = document.getElementById("startup-retry");
retry.addEventListener("click", event => {
  event.preventDefault();
  window.location.reload();
});
document.getElementById("startup-course").addEventListener("click", event => {
  event.preventDefault();
  window.history.replaceState(null, "", "#/course");
  window.location.reload();
});

import("../app.js").catch(error => {
  console.error(error);
  document.getElementById("startup-message").textContent = "Не удалось загрузить учебный помощник";
  document.getElementById("startup-detail").textContent =
    "Откройте страницу ещё раз. Если это не поможет, заново откройте Virtual Computer.";
  retry.focus();
});
