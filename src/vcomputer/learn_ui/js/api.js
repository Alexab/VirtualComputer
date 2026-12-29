import { $ } from "./dom.js";

export const state = {
  track: "junior",
  units: [],
  active: null,
  timer: null,
  progress: null,
  hints: [],
  hintsUsed: 0,
  hintLoading: false,
  routeLoading: false,
  view: "learn",
  inspectorRunId: null,
  inspectorLastFrame: -1,
  inspectorFrame: null,
  inspectorSnapshots: [],
  inspectorAuto: true,
  selectedCell: null,
  portfolio: [],
  projectScript: null,
  codeHash: null,
  codeDirty: false,
  notesDirty: false,
  explanationDirty: false,
  study: null,
  codeLoading: false,
  codeConflict: false,
  editorEscapeTab: false,
  inputHistory: [],
  activityScreen: null,
  activityLastTick: null,
  activityElapsedMs: 0,
  activityQueue: Promise.resolve(),
  offline: false,
  instanceId: null,
  activityRunContext: null,
};

let progressRenderHook = null;

export function setProgressRenderHook(fn) {
  progressRenderHook = fn;
}

export function getToken() {
  const meta = document.querySelector('meta[name="vc-token"]');
  return meta ? meta.content : "";
}

export function markServiceOffline(reason = "stopped") {
  if (state.offline) return;
  state.offline = true;
  if (state.timer) window.clearTimeout(state.timer);
  state.timer = null;
  const panel = $("service-offline");
  const heading = $("service-offline-heading");
  const message = $("service-offline-message");
  if (reason === "restarted") {
    heading.textContent = "Учебный помощник перезапущен";
    message.textContent = "Помощник был запущен заново в другом окне или сеансе. Обновите страницу (F5), чтобы продолжить работу с актуальным сеансом.";
  }
  panel.hidden = false;
  for (const element of document.body.children) {
    if (element !== panel) element.inert = true;
  }
  heading.focus();
}

export async function localFetch(path, options) {
  if (state.offline) throw new Error("Учебный помощник остановлен.");
  try {
    return await fetch(path, options);
  } catch (error) {
    markServiceOffline("stopped");
    throw error;
  }
}

export async function request(path, method = "GET", body = undefined) {
  const headers = { "X-VC-Token": getToken() };
  const options = { method, headers, cache: "no-store" };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await localFetch(path, options);
  const data = await response.json();
  if (response.status === 403 && data && data.code === "token_invalid") {
    markServiceOffline("restarted");
    throw new Error("Сеанс помощника обновился. Перезагрузите вкладку.");
  }
  if (!response.ok) throw new Error(data.error || `Ошибка ${response.status}`);
  return data;
}

export async function requestBlob(path, body) {
  const response = await localFetch(path, {
    method: "POST",
    cache: "no-store",
    headers: { "X-VC-Token": getToken(), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    let message = `Ошибка ${response.status}`;
    try {
      const data = await response.json();
      if (response.status === 403 && data && data.code === "token_invalid") {
        markServiceOffline("restarted");
      }
      message = data.error || message;
    } catch (_) { /* файл ошибки может быть текстом */ }
    throw new Error(message);
  }
  return response.blob();
}

export function sendActivity(action, fields, keepalive = false) {
  if (state.offline || !state.progress || !state.progress.activity_enabled) return Promise.resolve(false);
  state.activityQueue = state.activityQueue
    .catch(() => false)
    .then(() => localFetch("/api/activity", {
      method: "POST",
      cache: "no-store",
      keepalive,
      headers: { "X-VC-Token": getToken(), "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...fields }),
    }))
    .then((response) => (response.ok ? response.json() : false))
    .then((result) => {
      if (result && state.progress && Number.isInteger(result.event_count)) {
        state.progress.activity_event_count = result.event_count;
      }
      if (result?.summary && state.progress) state.progress.activity_summary = result.summary;
      if (result?.recorded && state.progress && progressRenderHook) {
        $("activity-export").disabled = false;
        progressRenderHook();
      }
      if (result && state.progress) {
        $("activity-export").disabled = (state.progress.activity_event_count || 0) === 0;
        $("activity-feedback").textContent = `Событий в локальном журнале: ${state.progress.activity_event_count || 0}. Экспорт выполняется только по нажатию.`;
      }
      return result;
    })
    .catch(() => false);
  return state.activityQueue;
}

export function accrueVisibleTime() {
  if (!state.progress?.activity_enabled || !state.activityScreen || state.activityLastTick === null || document.hidden) return;
  const now = performance.now();
  state.activityElapsedMs += Math.max(0, now - state.activityLastTick);
  state.activityLastTick = now;
}

export function flushActivityTime(keepalive = false) {
  accrueVisibleTime();
  if (!state.activityScreen || !state.progress?.activity_enabled) return Promise.resolve(false);
  const seconds = Math.min(120, Math.floor(state.activityElapsedMs / 1000));
  if (seconds < 1) return Promise.resolve(false);
  state.activityElapsedMs -= seconds * 1000;
  return sendActivity("active_time", { ...state.activityScreen, seconds }, keepalive);
}

export function trackActivityScreen(screen, unitId = null, force = false) {
  const next = { screen, unit_id: unitId, track: state.track };
  const key = JSON.stringify(next);
  if (!force && state.activityScreen && JSON.stringify(state.activityScreen) === key) return;
  flushActivityTime();
  state.activityElapsedMs = 0;
  state.activityScreen = next;
  state.activityLastTick = document.hidden ? null : performance.now();
  sendActivity("screen_opened", next);
}

export function initActivityLifecycle() {
  window.setInterval(() => { flushActivityTime(); }, 15000);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      flushActivityTime();
      state.activityLastTick = null;
    } else {
      state.activityLastTick = state.activityScreen ? performance.now() : null;
    }
  });
  window.addEventListener("pagehide", () => { flushActivityTime(true); });
}
