"""Живая лаборатория. Отдельная машина для запуска, отдельные копии для проверок."""

import hashlib
import json
import re
import secrets
import threading
import time
from collections import deque

from .. import lab, lab_course
from ..assembly import OPS
from ..file_lock import atomic_write_text, file_lock
from ..lab_runtime import DeviceRun, project_files, simulate
from . import hardware_progress as hp
from .catalog import _MAX_CODE_BYTES, LearningError
from .experiment import ExperimentConflict, _check_track, _stamp

MODULES = {"button": "Кнопка", "switch": "Переключатель", "door": "Датчик двери",
           "led": "Светодиод", "traffic": "Светофор", "knob": "Ручка",
           "uart": "Терминал UART", "spi": "Индикатор SPI", "i2c": "Датчик I²C"}
PORTS = list(lab.PORT_NAMES)
TOPICS = ["lamp", "traffic", "button", "door", "edge", "bounce", "delay", "timer", "irq",
          "adc", "pwm", "uart", "spi", "i2c", "alarm", "free"]
RUNNING = ("paused", "running")
HISTORY = 400


def _digest(code, circuit, language):
    contents = project_files(language, code, circuit)
    return hashlib.sha256(json.dumps(contents, sort_keys=True).encode()).hexdigest()


def _result(code, message, rows=(), first=None):
    return {"code": code, "passed": code == 0, "message": message, "rows": list(rows),
            "first_sample": first}


def _sample(state):
    """Короткая запись реального такта, независимо от заполнения истории и результата проверки."""
    return {"tick": state["tick"], "time_ms": state["time_ms"], "modules": state["modules"],
            "inputs": state["in"], "outputs": state["out"], "direction": state["dir"],
            "connected": state["connected"], "values": state["values"]}


def _forecast_version(item, version):
    """Переформулировка вопроса не отменяет зачёт и историю подсказок той же работы."""
    revision = item.get("forecast_version", 1)
    if revision == version:
        return
    fields = ("prediction", "forecast", "observation", "worksheet")
    previous = {key: item.pop(key) for key in fields if key in item}
    if previous:
        item.setdefault("past_forecasts", []).append({"version": revision, **previous})
    item["forecast_version"] = version


def _update_worksheet(task, facts, payload):
    """Заполненные учеником ячейки таблицы не участвуют в оценке программы."""
    if "worksheet" not in payload:
        return
    worksheet = payload["worksheet"]
    editable = {f"{i}:{j}" for i, row in enumerate(task["table"]["rows"])
                for j, value in enumerate(row) if isinstance(value, str) and value.endswith("?")}
    if not isinstance(worksheet, dict) or not worksheet.keys() <= editable or any(
        not isinstance(value, str) or len(value) > 80 for value in worksheet.values()
    ):
        raise LearningError("Заполняйте только вопросы в таблице, не более 80 символов в клетке.")
    if payload.get("previous_worksheet", {}) != facts.get("worksheet", {}):
        raise ExperimentConflict("Таблица уже изменилась в другой вкладке. Скопируйте свои ответы и обновите страницу.")
    facts["worksheet"] = {key: value for key, value in worksheet.items() if value}


def check_project(task_id, script, config, timeout):
    """CLI проверяет самостоятельный проект на том же стенде, что и помощник."""
    uid = task_id.removeprefix("board_").removesuffix("_transfer")
    stage = "transfer" if task_id.endswith("_transfer") else "practice"
    if uid not in TOPICS or uid == "free":
        raise LearningError("Неизвестное задание стенда.")
    if not 0.1 <= timeout <= 120:
        raise LearningError("Задайте предел времени от 0,1 до 120 секунд.")
    if config.circuit is None:
        raise LearningError("Откройте проект со схемой и секцией [lab] в vcomputer.toml.")
    if script.suffix.lower() not in (".asm", ".py") or script.stat().st_size > _MAX_CODE_BYTES:
        raise LearningError("Нужен файл .py или .asm до 512 КиБ.")
    language = "asm" if script.suffix.lower() == ".asm" else "python"
    code = script.read_text(encoding="utf-8-sig")
    if language == "asm":
        from ..assembly import assemble
        assemble(code, config.isa)
    task = lab_course.spec(uid, "adult", stage, language)
    result = check_solution(uid, stage, language, code, config.circuit, task, timeout)
    result.update(task_id=task_id, language=language, source=_digest(code, config.circuit, language),
                  version=task["version"])
    return result


def check_solution(uid, stage, language, code, circuit, task, timeout=15):
    reason = lab_course.validate(uid, stage, circuit)
    if reason:
        return _result(1, reason)
    deadline = time.monotonic() + timeout
    rows = []
    first = None
    try:
        for case in task["cases"]:
            if deadline <= time.monotonic():
                raise TimeoutError("Не хватило времени на все сценарии.")
            history = simulate(language, code, circuit, case["inputs"], deadline - time.monotonic())
            if first is None and history:
                first = {**_sample(history[0]), "label": case["label"]}
            rows.extend(lab_course.observe(case, history))
            if len(history) != len(case["inputs"]):
                return _result(1, f"{case['label']}. Программа остановилась на такте {len(history)}.", rows, first)
    except TimeoutError as exc:
        return _result(3, str(exc), rows, first)
    except lab.LabError as exc:
        result = _result(2, str(exc), rows, first)
        if hasattr(exc, "detail"):
            result["error"] = exc.detail
        return result
    if not rows or not all(item["ok"] for item in rows):
        return _result(1, "Проверьте схему и показания на отмеченных тактах.", rows, first)
    return _result(0, "Схема и программа прошли проверку.", rows, first)


class LiveBoard:
    """Реальное время ограничивает скорость показа. События привязаны к тактам."""

    def __init__(self, language, code, circuit, paused, previous, replay=None, previous_circuit=None):
        self.run_id = secrets.token_hex(12)
        self.circuit = circuit
        self.previous_circuit = previous_circuit if previous and previous_circuit != circuit else None
        self.seq = 0
        self.status = "paused" if paused else "running"
        self.history = deque(maxlen=HISTORY)
        self.first = None
        self.replay = replay
        self.previous = previous
        self.error = None
        self._changes = deque()
        self.applied_seq = self.applied_tick = 0
        self._lock = threading.Condition()
        self._shutdown_lock = threading.Lock()
        self._momentary = {m["id"] for m in circuit["modules"] if m["type"] == "button"}
        self._last_request = time.monotonic()
        self._worker = None
        try:
            self._run = DeviceRun(language, code, circuit)
        except (lab.LabError, TimeoutError) as exc:
            self.current = lab.Board(bytearray(256), circuit).snapshot()
            self.status = "error"
            self.error = getattr(exc, "detail", {"line": 1, "column": 1, "message": str(exc)})
            return
        self.current = self._run.current
        self._step = False
        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

    def _loop(self):
        try:
            while True:
                with self._lock:
                    self._lock.wait_for(lambda: self.status != "paused" or self._step)
                    if self.status not in RUNNING:
                        break
                    boundary = not self.current.get("cpu", {}).get("used")
                    seq, changes = self._changes.popleft() if self._changes and boundary else (None, {})
                    if self.replay is not None and boundary:
                        changes = self.replay["inputs"][self.current["tick"]]
                    single = self._step == "step"
                    # Отпускаем зависшие кнопки при потере связи только на свободном
                    # такте. Ручной шаг и события в очереди не зависят от времени ОС.
                    if (self.replay is None and self.status == "running" and boundary and seq is None
                            and time.monotonic() - self._last_request > 2):
                        changes.update({name: 0 for name in self._momentary})
                    started = time.monotonic()
                # Команды остановки и паузы доступны и при зависшем коде ученика.
                snapshot = self._run.step(changes, single=single)
                with self._lock:
                    if seq is not None:
                        self.applied_seq, self.applied_tick = seq, self.current["tick"] + 1
                    advanced = snapshot["tick"] > self.current["tick"]
                    self.current = snapshot
                    record = dict(snapshot, event_seq=self.applied_seq if self.applied_tick == snapshot["tick"] else None)
                    # Оставляем в истории только новые транзакции данного такта.
                    record["transactions"] = [
                        t for t in snapshot["transactions"]
                        if t["time_ms"] + (lab.TICK_MS if t["bus"] == "uart_rx" else 0) == snapshot["time_ms"]
                    ]
                    if "cpu" in record:
                        cpu = record["cpu"]
                        record["cpu"] = dict(cpu, trace=cpu["trace"][-1:])
                    if advanced:
                        self.history.append(record)
                        if self.first is None:
                            self.first = _sample(record)
                    if self._run.halted:
                        self.status = "halted"
                    elif self.replay is not None and snapshot["tick"] >= len(self.replay["inputs"]):
                        self.status = "stopped"
                    self._step = False
                    self._lock.notify_all()
                    if self.status == "running":
                        self._lock.wait(timeout=max(0, .01 - (time.monotonic() - started)))
        except (lab.LabError, OSError, TimeoutError) as exc:
            with self._lock:
                if self.status != "stopped":
                    self.status = "error"
                    self.error = self._run.error or {"message": str(exc), "line": 1, "column": 1}
                self._lock.notify_all()
        finally:
            # На Windows Process.close освобождает дескриптор, которым
            # одновременно мог бы воспользоваться kill из команды остановки.
            with self._shutdown_lock:
                self._run.close()

    def close(self):
        if self._worker is None:
            return
        with self._lock:
            if self.status in RUNNING:
                self.status = "stopped"
            self._lock.notify_all()
        self._worker.join(.3)
        if self._worker.is_alive():
            with self._shutdown_lock:
                proc = self._run.proc
                if proc and proc.is_alive():
                    proc.kill()
            self._worker.join(3)

    def command(self, action, payload, circuit):
        with self._lock:
            if (self.run_id != payload.get("run_id") or type(payload.get("seq")) is not int
                    or self.seq + 1 != payload["seq"]):
                raise ExperimentConflict("Команда относится к прежнему состоянию стенда.")
            if self.status not in RUNNING and action != "stop":
                raise LearningError("Программа уже остановлена.")
            self._last_request = time.monotonic()
            if action == "event":
                if self.replay is not None:
                    raise LearningError("Входы задаёт сценарий. Для ручного управления начните обычный запуск.")
                events = payload.get("events")
                lab.Board(bytearray(256), circuit).apply(events)
                if len(self._changes) >= 64:
                    raise LearningError("Очередь событий заполнена. Продвиньте время стенда.")
                self._changes.append((payload["seq"], dict(events)))
            if action == "continue":
                self.status = "running"
            elif action == "pause":
                self.status = "paused"
            elif action in ("frame", "step"):
                if action == "step" and "cpu" not in self.current:
                    raise LearningError("Шаг по командам доступен на ассемблере.")
                self.status = "paused"
                self._step = action
            self.seq += 1
            self._lock.notify_all()
            if action in ("frame", "step"):
                self._lock.wait_for(lambda: not self._step or self.status not in RUNNING, timeout=15)
        if action == "stop":
            self.close()

    def snapshot(self):
        with self._lock:
            self._last_request = time.monotonic()
            replay = None
            if self.replay is not None:
                inputs = self.replay["inputs"]
                tick = self.current["tick"]
                replay = {"label": self.replay["label"], "ticks": len(inputs),
                          "changes": inputs[tick] if tick < len(inputs) else None}
            return dict(self.current, status=self.status, run_id=self.run_id, seq=self.seq,
                        applied_tick=self.applied_tick, applied_seq=self.applied_seq,
                        history=list(self.history), previous=self.previous, first=self.first, replay=replay,
                        previous_circuit=self.previous_circuit,
                        evicted=self.current["tick"] - len(self.history), error=self.error)


class Laboratory:
    def __init__(self, ws):
        self.ws = ws
        self.lock = threading.RLock()
        self.session = self.owner = self.digest = None

    def close(self):
        with self.lock:
            if self.session:
                self.session.close()

    def _open(self, track, uid, stage, language, progress=None):
        _check_track(track)
        if progress is None:
            progress = self.ws.load_progress()
        state = progress.setdefault("laboratory", {"passed": {}, "routes": {}})
        route = state["routes"].setdefault(track, {"attempts": {}})
        if uid is None:
            uid, stage, language = route.get("last", ["lamp", "practice", "python"])
        if uid not in TOPICS:
            raise LearningError("Нет такого опыта лаборатории.")
        task = lab_course.spec(uid, track, stage, language)
        route["last"] = [uid, stage, language]
        key = f"{uid}_{stage}_{language}"
        route["attempts"].setdefault(key, [])
        current = hp.active(route, key)
        code, circuit = task["code"], task["circuit"]
        filename = "main.asm" if language == "asm" else "main.py"
        if current:
            folder = self._folder(track, key, current["key"])
            code = (folder / filename).read_text(encoding="utf-8-sig")
            circuit = json.loads((folder / "circuit.json").read_text(encoding="utf-8-sig"))
            lab.validate_circuit(circuit)
        digest = _digest(code, circuit, language)
        owner = (track, key, current.get("key"))
        debug = self.session.snapshot() if owner == self.owner else None
        credits = hp.summary({"laboratory": state})
        passed = {(c["id"], c["stage"]) for c in credits if not c["previous_version"] and c["language"] == language}
        lessons = [
            {
                "id": name, "title": lab_course.LESSONS[name], "practice": (name, "practice") in passed,
                "transfer": (name, "transfer") in passed, "has_transfer": name != "free",
            }
            for name in TOPICS if name in lab_course.LESSONS
        ]
        catalog = [
            {
                "type": kind, "title": title,
                "ports": [{"name": pin, "role": role} for pin, role in lab.DEVICES[kind].items()],
            }
            for kind, title in MODULES.items()
        ]
        public = {k: task[k] for k in ("title", "instruction", "question", "options", "steps", "table", "forecast_version")}
        public.update(
            operations=[{"name": name, "description": OPS[name].description}
                        for name in task["opcodes"]],
            scenarios=[{"label": case["label"], "ticks": len(case["inputs"])} for case in task["cases"]],
            changed=bool(debug and self.digest != digest),
        )
        facts = current.get("evidence", {}).get(str(task["version"]), {})
        _forecast_version(facts, public["forecast_version"])
        public["previous_forecast"] = bool(facts.get("past_forecasts"))
        public["worksheet"] = facts.get("worksheet", {})
        details = hp.details(route, key, task, current.get("check", {}).get("source") == digest)
        if not details["observation"] and not (details["check"] or {}).get("first_sample"):
            details.pop("answer", None)
            if details["forecast"]:
                details["forecast"] = {k: v for k, v in details["forecast"].items() if k != "correct"}
        if "answer" in details:
            public["explanation"] = task["explanation"]
        view = dict(public, id=uid, stage=stage, track=track, language=language, code=code, filename=filename,
                    circuit=circuit, starter_circuit=task["circuit"], sha256=digest, catalog=catalog,
                    ports=PORTS, lessons=lessons, debug=debug, credits=[c for c in credits if c["id"] == uid], **details)
        return view, progress, key, route, task

    def _folder(self, track, key, attempt):
        if not isinstance(attempt, str) or not re.fullmatch(r"[a-f0-9]{24}", attempt):
            raise LearningError("Повреждён идентификатор попытки стенда.")
        folder = self.ws.root / "work" / track / "lab" / key / attempt
        if folder.resolve() != folder or folder.parent.name != key or any(
                (folder / name).is_symlink() for name in ("circuit.json", "main.py", "main.asm", "vcomputer.toml")):
            raise LearningError("Недопустимый путь к работе лаборатории.")
        return folder

    def view(self, track, uid=None, stage="practice", language="python"):
        with self.lock:
            try:
                view, _, key, route, task = self._open(track, uid, stage, language)
                debug = view["debug"]
                if debug and debug["first"] and not view["observation"]:
                    hp.observe(self.ws, "laboratory", track, key, hp.active(route, key), task["version"],
                               {"source": self.digest, **debug["first"]})
                    view = self._open(track, uid, stage, language)[0]
                return view
            except (OSError, ValueError) as exc:
                raise LearningError(f"Не удалось открыть опыт. {exc}") from None

    def action(self, payload):
        track, uid, stage, language, action = (payload.get(k) for k in ("track", "id", "stage", "language", "action"))
        with self.lock:
            try:
                with self.ws.lock, file_lock(self.ws.progress_path):
                    view, data, key, route, task = self._open(track, uid, stage, language)
                    item = hp.active(route, key)
                    hp.ensure_active(item, payload)
                    if action in ("event", "stop", "frame", "step", "pause", "continue"):
                        if not view["debug"]:
                            raise ExperimentConflict("Откройте актуальный запуск.")
                        self.session.command(action, payload, view["circuit"])
                        return self.view(track, uid, stage, language)
                    if action not in ("save", "check", "run", "portfolio", "retry", "select", "hint"):
                        raise LearningError("Неизвестное действие стенда.")
                    if payload.get("sha256") != view["sha256"]:
                        raise ExperimentConflict("Файл или схема изменились. Скопируйте свои правки и обновите страницу.")
                    if view["debug"] and view["debug"]["status"] in RUNNING:
                        raise LearningError("Перед изменениями остановите программу.")
                    if action == "select":
                        hp.select(route, key, payload.get("selected"))
                        selected = self._open(track, uid, stage, language, data)[0]
                        self.ws.save_progress(data)
                        return selected
                    code = payload.get("code", view["code"])
                    circuit = payload.get("circuit", view["circuit"])
                    if action == "retry":
                        code, circuit = task["code"], task["circuit"]
                    if not isinstance(code, str) or len(code.encode("utf-8")) > _MAX_CODE_BYTES:
                        raise LearningError("Программа должна занимать не больше 512 КиБ.")
                    code = code.replace("\r\n", "\n").replace("\r", "\n")
                    lab.validate_circuit(circuit)
                    if len(json.dumps(circuit).encode()) > 256 * 1024:
                        raise LearningError("Описание схемы превышает 256 КиБ.")
                    if any(m["type"] not in MODULES for m in circuit["modules"]):
                        raise LearningError("Эта версия лаборатории не содержит выбранного модуля.")
                    replay = None
                    if action == "run" and "replay" in payload:
                        index = payload["replay"]
                        if type(index) is not int or not 0 <= index < len(task["cases"]):
                            raise LearningError("Выберите сценарий этого опыта.")
                        reason = lab_course.validate(uid, stage, circuit)
                        if reason:
                            raise LearningError(reason)
                        replay = task["cases"][index]
                    new = not item or action == "retry"
                    if new:
                        item = hp.new_attempt(route, key, task["version"])
                    facts = hp.record(item, task, payload, predict=action in ("run", "check") and uid != "free")
                    facts["forecast_version"] = view["forecast_version"]
                    _update_worksheet(task, facts, payload)
                    if facts.get("forecast") and not view.get("forecast"):
                        facts["forecast"]["worksheet"] = facts.get("worksheet", {}).copy()
                    folder = self._folder(track, key, item["key"])
                    folder.mkdir(parents=True, exist_ok=not new)
                    files = project_files(language, code, circuit)
                    digest = _digest(code, circuit, language)
                    for name, value in files.items():
                        if new or view["sha256"] != digest:
                            atomic_write_text(folder / name, value)
                        if action in ("run", "check"):
                            atomic_write_text(self.ws.state_dir / "lab" / digest / name, value)
                    if action == "portfolio":
                        note = payload.get("note", "")
                        if not isinstance(note, str) or len(note) > 600:
                            raise LearningError("Пояснение должно занимать до 600 символов.")
                        project = self.ws.portfolio.add(folder, task["title"], note)
                        item["project_id"] = project["id"]
                    self.ws.save_progress(data)
                owner = (track, key, item["key"])
                if action == "run":
                    self.close()
                    previous = list(self.session.history) if self.owner == owner else []
                    previous_circuit = self.session.circuit if previous else None
                    self.owner = self.session = None
                    self.session = LiveBoard(language, code, circuit, replay is not None or payload.get("paused") is True,
                                             previous, replay=replay, previous_circuit=previous_circuit)
                    self.owner, self.digest = owner, digest
                elif action == "check":
                    if uid == "free":
                        raise LearningError("Выберите опыт с условиями для проверки.")
                    result = check_solution(uid, stage, language, code, circuit, task)
                    result.update(source=digest, at=_stamp(), run_id=secrets.token_hex(12),
                                  version=task["version"], language=language)
                    with self.ws.lock, file_lock(self.ws.progress_path):
                        data = self.ws.load_progress()
                        store = data["laboratory"]
                        current = hp.active(store["routes"][track], key)
                        if current["key"] != item["key"]:
                            raise ExperimentConflict("Открыта другая попытка.")
                        hp.checked(store, key, track, current, result, facts)
                        self.ws.save_progress(data)
                return self.view(track, uid, stage, language)
            except (OSError, ValueError, RecursionError) as exc:
                raise LearningError(str(exc)) from None
