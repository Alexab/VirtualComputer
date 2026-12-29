"""Проверка из установленного пакета. python -m tools.hardware_audit --report путь.md"""

import argparse
from pathlib import Path

from vcomputer import __version__, asm_course, lab_course
from vcomputer.lab_runtime import simulate

from .course_audit import _cell

LOOP = ("loop: LOAD N\nJZ done\nSUB ONE\nSTORE N\nLOAD RESULT\nADD ONE\nSTORE RESULT\nJMP loop\n"
        "done: HALT\nN: .byte 3\nONE: .byte 1\nRESULT: .byte 0\n")
CPU = {
    "asm_01_store": (
        "LDI RED\nSTORE VIDEO0 + 2\nHALT\n", "LDI GREEN\nSTORE VIDEO0 + 7\nHALT\n"),
    "asm_02_sum": (
        "LOAD X\nADD Y\nSTORE RESULT\nHALT\nX: .byte 9\nY: .byte 4\nRESULT: .byte 77\n",
        "LOAD X\nADD Y\nADD Z\nSTORE RESULT\nHALT\nX: .byte 9\nY: .byte 4\nZ: .byte 2\nRESULT: .byte 77\n"),
    "asm_03_branch": (LOOP, LOOP.replace("ADD ONE", "ADD ONE\nADD ONE")),
    "asm_04_input": (
        "loop: LOAD KEY_STATE + KEY_SPACE\nSTORE VIDEO0 + 3\nWAIT\nJMP loop\n",
        "loop: LOAD KEY_STATE + KEY_RIGHT\nSTORE VIDEO0 + 3\nLOAD KEY_STATE + KEY_LEFT\n"
        "STORE VIDEO0 + 7\nWAIT\nJMP loop\n"),
}
CPU_FACTS = {
    "asm_01_store": "Изменение только нужного байта из восьми байтов двух клеток",
    "asm_02_sum": "Сумма по модулю 256 при подмене входов и исходного результата",
    "asm_03_branch": "Чтение N, изменения счётчика и результата, переходы и остановка при нуле",
    "asm_04_input": "Чтение состояния клавиш и байты обеих клеток на каждом кадре",
}
LAB_FACTS = {
    "lamp": ("Направление, выход, вход и свет одной лампы",
             "Включение второй лампы с сохранением первой"),
    "traffic": ("Порядок цветов и сохранность P7", "Порядок цветов после перестановки проводов и сохранность P7"),
    "button": ("Повтор уровня P2 на лампе P5", "Повтор уровня P1 на лампе P4"),
    "door": ("Свет при закрытой двери", "Свет при открытой двери"),
    "edge": ("Одно переключение при нажатии", "Одно переключение при отпускании"),
    "bounce": ("Смена уровня после трёх одинаковых отсчётов", "Смена уровня после четырёх одинаковых отсчётов"),
    "delay": ("Выключение через 2 с и реакция на кнопку во время отсчёта",
              "Выключение через 1 с и реакция на кнопку во время отсчёта"),
    "timer": ("Счёт и подтверждение событий с периодом 250 мс", "Счёт и подтверждение событий с периодом 100 мс"),
    "irq": ("Вход, подтверждение и возврат из прерывания каждые 250 мс",
            "Вход, подтверждение и возврат из прерывания каждые 500 мс"),
    "adc": ("Реакция лампы на границе порога АЦП", "Состояние лампы при смене направления движения ручки"),
    "pwm": ("Фронты ШИМ и яркость по коду АЦП", "Фронты ШИМ и яркость при обратной зависимости"),
    "uart": ("Порядок байтов, размер очереди и статус при переполнении", "Передача байта при каждом открывании двери"),
    "spi": ("Выбор первого индикатора и обмен байтами", "Выбор второго индикатора и обмен байтами"),
    "i2c": ("Адрес, поле, статус и данные датчика", "Адрес второго датчика, статус и ответ на запросы"),
    "alarm": ("Отсчёт после закрытия двери и независимый сигнал кнопки",
              "Повторный отсчёт и сигнал кнопки при другой полярности двери"),
}


def _validate_pair(views, stage, key, problems):
    a, b = views
    for view in views:
        if not view["question"] or not 0 <= view["answer"] < len(view["options"]):
            problems.append(f"{key} — нет проверяемого вопроса для прогноза")
        if len(view["hints"]) != (3 if stage == "practice" else 0):
            problems.append(f"{key} — число подсказок не соответствует этапу")
    if (a["instruction"], a.get("focus")) == (b["instruction"], b.get("focus")):
        problems.append(f"{key} — одинаковые инструкции двух маршрутов")


def audit():
    rows, problems = [], []
    tracks = ["junior", "adult"]
    for index, stage in enumerate(("practice", "transfer")):
        suffix = "_transfer" if index else ""
        for uid in asm_course.LESSONS:
            key = uid + suffix
            views = [asm_course.lesson(uid, track, stage) for track in tracks]
            _validate_pair(views, stage, key, problems)
            task = views[0]
            result = asm_course.grade(key, CPU[uid][index])
            if not result["passed"] or asm_course.grade(key, task["starter"])["passed"]:
                problems.append(f"{key} — проверьте пример и заготовку. {result['message']}")
            if index and asm_course.grade(key, CPU[uid][0])["passed"]:
                problems.append(f"{key} — перенос не требует правки")
            rows.append((key, "asm", task["version"], CPU_FACTS[uid], task["question"]))
        for uid in lab_course.LESSONS:
            if uid == "free":
                continue
            for language in (["asm"] if uid == "irq" else ["python", "asm"]):
                key = "board_" + uid + suffix
                label = f"{key} / {language}"
                views = [lab_course.spec(uid, track, stage, language) for track in tracks]
                _validate_pair(views, stage, label, problems)
                task = views[0]
                if views[1]["cases"] != task["cases"] or not task["cases"]:
                    problems.append(f"{label} — проверьте входные ряды")
                if lab_course.validate(uid, stage, task["solution_circuit"]):
                    problems.append(f"{label} — ошибка эталонной схемы")
                scenario = []
                for case in task["cases"]:
                    observed = simulate(language, task["solution"], task["solution_circuit"], case["inputs"])
                    checks = lab_course.observe(case, observed)
                    if not checks or any(not item["ok"] for item in checks):
                        problems.append(f"{label} — эталон не прошёл {case['label']}")
                    scenario.append(f"{case['label']} (тактов — {len(case['inputs'])})")
                criterion = LAB_FACTS[uid][index] + ". " + ", ".join(scenario)
                rows.append((key, language, task["version"], criterion, task["question"]))
    return rows, problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    rows, problems = audit()
    summary = f"Проверок с учётом языка и этапа — {len(rows)}. Представлений — {2 * len(rows)}. Ошибок — {len(problems)}."
    lines = [f"# Процессор и виртуальная лаборатория {__version__}", "", summary, "",
             "Два маршрута используют общие контрольные входы. Прогноз обсуждают после наблюдения.",
             "Свободные проекты и работа на физической плате не получают автоматический зачёт.", "",
             "| Задание | Язык | Версия | Автоматическая проверка | Вопрос для обсуждения |",
             "|---|---|---|---|---|"]
    lines.extend("| " + " | ".join(map(_cell, row)) + " |" for row in rows)
    if problems:
        lines.extend(["", "## Ошибки", ""] + ["- " + error for error in problems])
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(summary, *problems, sep="\n")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
