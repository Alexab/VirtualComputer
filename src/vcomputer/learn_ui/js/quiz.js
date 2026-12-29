import { $ } from "./dom.js";

function storageKey(unitId) {
  return `vcomputer-quiz-${unitId}`;
}

function loadAnswers(unitId, questions) {
  try {
    const raw = sessionStorage.getItem(storageKey(unitId));
    if (!raw) return {};
    const saved = JSON.parse(raw);
    // Условия программного задания и вопросы самопроверки меняются независимо.
    // Никогда не переносим номер варианта на новый или переставленный вопрос.
    const restored = {};
    questions.forEach((question, i) => {
      const entry = saved?.[question.id];
      if (entry?.version !== question.version || entry?.prompt !== question.prompt ||
          typeof entry?.answer !== "string") return;
      const option = question.options.indexOf(entry.answer);
      if (option !== -1) restored[i] = option;
    });
    return restored;
  } catch (_) {
    return {};
  }
}

function saveAnswers(unitId, questions, answers) {
  try {
    const saved = {};
    questions.forEach((question, i) => {
      if (Number.isInteger(answers[i])) saved[question.id] = {
        version: question.version,
        prompt: question.prompt,
        answer: question.options[answers[i]],
      };
    });
    sessionStorage.setItem(storageKey(unitId), JSON.stringify(saved));
  } catch (_) { /* игнорируем, если хранилище ограничено */ }
}

export function renderQuiz(questions, unitId) {
  const panel = $("quiz-panel");
  const list = $("quiz-list");
  const scoreEl = $("quiz-score");
  if (!panel || !list) return;

  list.replaceChildren();
  const items = Array.isArray(questions) ? questions : [];
  panel.hidden = items.length === 0;
  if (!items.length) return;

  const answers = loadAnswers(unitId, items);

  function updateScore() {
    let answered = 0;
    let correct = 0;
    items.forEach((q, idx) => {
      const picked = answers[String(idx)];
      if (Number.isInteger(picked)) {
        answered += 1;
        if (picked === q.correct) correct += 1;
      }
    });
    if (scoreEl) {
      scoreEl.textContent = answered === 0
        ? `Отвечено: 0 / ${items.length}`
        : `Верно: ${correct} / ${items.length} (отвечено: ${answered})`;
    }
  }

  items.forEach((q, qIdx) => {
    const card = document.createElement("fieldset");
    card.className = "quiz-question";
    const legend = document.createElement("legend");
    legend.textContent = `${qIdx + 1}. ${q.prompt}`;
    card.append(legend);

    const optionsWrap = document.createElement("div");
    optionsWrap.className = "quiz-options";
    const explain = document.createElement("p");
    explain.className = "quiz-explanation";
    explain.setAttribute("aria-live", "polite");

    const buttons = [];

    function applySelection(optIdx) {
      const isRight = optIdx === q.correct;
      buttons.forEach((btn, idx) => {
        btn.classList.toggle("selected", idx === optIdx);
        btn.classList.toggle("correct", idx === optIdx && isRight);
        btn.classList.toggle("wrong", idx === optIdx && !isRight);
        btn.setAttribute("aria-pressed", String(idx === optIdx));
      });
      const reason = q.explanations[optIdx].trim();
      const verdict = isRight ? "Верно. " : "Пока нет. ";
      explain.textContent = /^(?:Неверно|Верно|Нет|Пока нет)(?:[.!:,]|\s)/iu.test(reason)
        ? reason : verdict + reason;
      explain.className = `quiz-explanation ${isRight ? "correct" : "wrong"}`;
      explain.hidden = false;
    }

    (q.options || []).forEach((optText, optIdx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "quiz-option";
      btn.textContent = optText;
      btn.setAttribute("aria-pressed", "false");
      btn.addEventListener("click", () => {
        answers[String(qIdx)] = optIdx;
        saveAnswers(unitId, items, answers);
        applySelection(optIdx);
        updateScore();
      });
      buttons.push(btn);
      optionsWrap.append(btn);
    });

    explain.hidden = true;
    card.append(optionsWrap, explain);
    list.append(card);

    if (Number.isInteger(answers[String(qIdx)])) {
      applySelection(answers[String(qIdx)]);
    }
  });

  updateScore();
}
