import { $ } from "./dom.js";
import { state } from "./api.js";
import { bridgeTask } from "./pathway.js";

export function showCourseError(error) {
  if (state.offline) return;
  // Never leave an old editor attached to a partially loaded lesson.
  $("learning-app").hidden = true;
  $("startup-message").textContent = "Не удалось открыть курс";
  $("startup-detail").textContent = error.message || "Попробуйте открыть страницу ещё раз.";
  $("startup-course").hidden = !state.units.length;
  $("startup-status").hidden = false;
  $("startup-retry").focus();
}

const ERROR_PATTERNS = [
  {
    regex: /SyntaxError:([^\n]*)/,
    title: "Синтаксическая ошибка (SyntaxError)",
    tip: "Проверьте парные кавычки, скобки, двоеточие после if/elif/else/for/def и правильность написания команд.",
  },
  {
    regex: /IndentationError:([^\n]*)/,
    title: "Ошибка отступов (IndentationError)",
    tip: "Все строки внутри одного блока if, for, while или def должны начинаться с одинакового отступа (обычно 4 пробела).",
  },
  {
    regex: /NameError:\s*name\s+'([^']+)'\s+is not defined/,
    title: "Неизвестное имя (NameError)",
    tip: (m) => `Имя «${m[1]}» не объявлено выше этой строки. Проверьте опечатку, регистр букв или импорт модуля.`,
  },
  {
    regex: /TypeError:([^\n]*)/,
    title: "Несовместимые типы данных (TypeError)",
    tip: "Проверьте, не складываете ли Вы строку с числом, и все ли аргументы переданы функции.",
  },
  {
    regex: /IndexError:([^\n]*)/,
    title: "Выход за границы списка (IndexError)",
    tip: "Индексы начинаются с 0 и заканчиваются на len(list) - 1. Проверьте, не пуст ли список и не вышли ли Вы за край.",
  },
  {
    regex: /ValueError:([^\n]*)/,
    title: "Недопустимое значение (ValueError)",
    tip: "Проверьте диапазон аргументов (например, байт должен быть 0–255, цвет 0–255, а строка для int() — содержать только цифры).",
  },
  {
    regex: /ZeroDivisionError:/,
    title: "Деление на ноль (ZeroDivisionError)",
    tip: "Делитель оказался равен нулю. Проверьте условие перед делением.",
  },
  {
    regex: /FileNotFoundError:([^\n]*)/,
    title: "Файл не найден (FileNotFoundError)",
    tip: "Проверьте имя файла и используйте vc.disk.exists(...) перед чтением.",
  },
  {
    regex: /KeyError:\s*([^\n]+)/,
    title: "Ключ не найден в словаре (KeyError)",
    tip: "Такого ключа нет в словаре. Проверьте написание или используйте метод .get(key).",
  },
];

export function explainPythonError(text) {
  const source = String(text || "");
  if (!source) return null;
  for (const rule of ERROR_PATTERNS) {
    const match = source.match(rule.regex);
    if (match) {
      const tip = typeof rule.tip === "function" ? rule.tip(match) : rule.tip;
      return { title: rule.title, tip };
    }
  }
  return null;
}

export function formatDiagnosticsItems(items) {
  let group = null;
  const lines = [];
  (items || []).forEach((item) => {
    const current = item.group || "Проверка";
    if (current !== group) {
      group = current;
      lines.push("", `${group}:`);
    }
    lines.push(
      `  • ${[
        item.location,
        item.expected != null && item.expected !== "" && `ожидалось ${item.expected}`,
        item.actual != null && item.actual !== "" && `получено ${item.actual}`,
        item.message,
      ].filter(Boolean).join(" — ")}`
    );
  });
  return lines.join("\n").trim();
}

export function showFeedback(message, kind = "") {
  const box = $("feedback");
  if (!box) return;
  box.textContent = message || "";
  box.className = `feedback ${kind}`;
}

export function showCheckProgress() {
  const button = $("check");
  const label = button.textContent;
  const start = performance.now();
  button.textContent = "Проверяем…";
  $("output").classList.remove("visible");
  $("diagnostics-more").hidden = true;
  $("diagnostics-more").open = false;
  $("next-lesson-banner").hidden = true;
  renderErrorTip("");
  showFeedback("Проверяем сохранённый файл…");
  // Счётчик показывает время ожидания. Только проверяющий процесс знает,
  // успела ли программа завершиться в пределах отведённого времени.
  let step = 0;
  const timer = window.setInterval(() => {
    const seconds = Math.floor((performance.now() - start) / 1000);
    button.textContent = `Проверяем… ${seconds} с`;
    if (seconds >= 15 && step < 2) {
      showFeedback("Ждём ответ помощника. При высокой нагрузке проверка может занять больше времени.");
      step = 2;
    } else if (seconds >= 4 && step < 1) {
      showFeedback("Проверка идёт на копии программы. Отдельное окно не откроется. Результат появится здесь.");
      step = 1;
    }
  }, 1000);
  return () => {
    window.clearInterval(timer);
    button.textContent = label;
  };
}

export function showError(message, isOffline = false) {
  if (isOffline) return;
  const box = $("global-error");
  if (!box) return;
  box.textContent = message;
  box.hidden = false;
  window.setTimeout(() => { box.hidden = true; }, 7000);
}

export function renderErrorTip(text) {
  const tipBox = $("error-tip");
  if (!tipBox) return;
  const explanation = explainPythonError(text);
  if (!explanation) {
    tipBox.hidden = true;
    tipBox.replaceChildren();
    return;
  }
  tipBox.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = explanation.title;
  const body = document.createElement("span");
  body.textContent = explanation.tip;
  tipBox.append(title, body);
  tipBox.hidden = false;
}

export function renderDiagnostics(result) {
  const code = $("output").querySelector("code");
  const total = result.total_mismatches ?? result.diagnostics.length;
  const visible = result.diagnostics.slice(0, 8);
  const extra = result.diagnostics.slice(8);
  code.textContent = `Найдено расхождений: ${total}.\n\n${formatDiagnosticsItems(visible)}`;
  $("diagnostics-more").hidden = !extra.length && total <= result.diagnostics.length;
  $("diagnostics-more").open = false;
  $("diagnostics-extra").textContent = formatDiagnosticsItems(extra) +
    (total > result.diagnostics.length
      ? `\n\n… ещё ${total - result.diagnostics.length} расхождений не показано.`
      : "");
  $("output").classList.add("visible");
  renderErrorTip(result.details || code.textContent);
}

export function renderNextLessonBanner(units, activeId, result, onOpenUnit) {
  const banner = $("next-lesson-banner");
  if (!banner) return;
  if (!result || !result.passed) {
    banner.hidden = true;
    return;
  }
  const idx = units.findIndex((u) => u.id === activeId);
  const activeUnit = idx >= 0 ? units[idx] : null;
  const nextUnit = idx >= 0 && idx + 1 < units.length ? units[idx + 1] : null;
  banner.replaceChildren();

  const text = document.createElement("div");
  text.className = "next-lesson-text";
  const strong = document.createElement("strong");
  const note = document.createElement("span");

  if (activeUnit?.category === "project") {
    strong.textContent = "Запуск и записка проверены";
    note.textContent = "Теперь покажите управление и новое правило. Отметьте результат в самооценке под кодом.";
  } else if (activeUnit && result.task_id && result.task_id !== activeUnit.task) {
    const lab = activeUnit.category === "lab";
    strong.textContent = lab ? "Выполнено по образцу" : "Практика выполнена!";
    note.textContent = lab
      ? "Это зачёт практики. Проверьте функцию на новых данных в следующей задаче и объясните результат."
      : "Выше открылась новая задача. Предскажите результат до следующего запуска.";
    const nextTask = document.createElement("button");
    nextTask.type = "button";
    nextTask.className = "button quiet";
    nextTask.textContent = "Прочитать новое задание";
    nextTask.addEventListener("click", () => $("check-prompt").scrollIntoView({ block: "center" }));
    banner.append(nextTask);
  } else {
    strong.textContent = "Новая задача решена!";
    note.textContent = nextUnit
      ? `Отличный результат. Следующий шаг маршрута — «${nextUnit.title}».`
      : "Вы завершили последний блок маршрута!";
  }
  text.append(strong, note);
  banner.prepend(text);

  const task = bridgeTask(activeId);
  if (task && state.progress?.pathway?.cpu[task]) {
    const bridge = document.createElement("a");
    bridge.className = "button";
    bridge.href = "#/cpu/" + task + "/practice";
    bridge.textContent = "На процессоре · " + state.progress.pathway.cpu[task];
    banner.append(bridge);
  }
  if (activeId === "lesson_11_keyboard") {
    const board = document.createElement("a");
    board.className = "button";
    board.href = "#/lab/lamp/practice/python";
    board.textContent = "От клавиши к лампе";
    banner.append(board);
  }

  if (nextUnit) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "button primary";
    btn.textContent = `Следующий урок: ${nextUnit.title} →`;
    btn.addEventListener("click", () => onOpenUnit(nextUnit.id));
    banner.append(btn);
  }
  banner.hidden = false;
}
