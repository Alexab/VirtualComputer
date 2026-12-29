"""Отдельные программы ассемблера, попытки, результаты и активная отладка."""

import hashlib
import re
import secrets
import threading
from dataclasses import asdict

from ..asm_course import LESSONS, SAMPLE, check_source, introduction, lesson
from ..asm_runtime import Debugger
from ..assembly import TABLE, AssemblyError
from ..file_lock import atomic_write_text, file_lock
from . import hardware_progress as hp
from .catalog import _MAX_CODE_BYTES, LearningError
from .experiment import ExperimentConflict, _check_track, _stamp


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _trace_note(debug, payload, digest):
    """Запись из трассы остановленной программы, без присланных клиентом значений."""
    if (not debug or debug["status"] == "running" or payload.get("run_id") != debug["run_id"]
            or payload.get("seq") != debug["seq"] or type(payload.get("step")) is not int):
        raise ExperimentConflict("Остановите программу и выберите строку текущей трассы.")
    step = next((row for row in debug["trace"] if row["step"] == payload["step"]), None)
    if not step:
        raise ExperimentConflict("Шаг уже недоступен. Выберите строку из текущей трассы.")
    return dict(step, run_id=debug["run_id"], source=digest, at=_stamp())


def _record_plan(facts, payload, task):
    pairs = payload.get("pairs")
    if pairs is None:
        return
    if (task != "asm_04_input_transfer" or not isinstance(pairs, list) or len(pairs) != 4
            or any(v not in ("00", "01", "10", "11", "unknown") for v in pairs)):
        raise LearningError("Выберите четыре пары фонов или «Пока не знаю».")
    if facts.get("pairs_locked") and pairs != facts["pairs"]:
        raise ExperimentConflict("Прогноз уже сохранён. Начните новую попытку, чтобы сделать другой.")
    facts["pairs"] = pairs
    facts["pairs_locked"] = payload["action"] in ("check", "assemble") or facts.get("pairs_locked", False)


class ProcessorWorkshop:
    def __init__(self, workspace):
        self.ws = workspace
        self.debugger = Debugger()
        self.owner = self.digest = None
        self.lock = threading.RLock()

    def close(self):
        with self.lock:
            self.debugger.close()

    def _select(self, data, track, uid, stage):
        _check_track(track)
        state = data.setdefault("assembly", {"passed": {}, "routes": {}})
        route = state["routes"].setdefault(track, {"id": "asm_01_store", "stage": "practice", "attempts": {}})
        if uid is None:
            uid, stage = route["id"], route["stage"]
        stage = stage or "practice"
        if (not isinstance(uid, str) or uid not in (*LESSONS, "free")
                or stage not in ("practice", "transfer") or (uid == "free" and stage != "practice")):
            raise LearningError("Проверьте выбранное занятие и шаг.")
        task = uid if stage == "practice" else uid + "_transfer"
        route.update(id=uid, stage=stage)
        attempts = route["attempts"].setdefault(task, [])
        return state, route, task, attempts

    def _folder(self, track, task, attempt):
        if not isinstance(attempt, str) or not re.fullmatch(r"[a-f0-9]{24}", attempt):
            raise LearningError("Повреждён идентификатор попытки процессора.")
        folder = self.ws.root / "work" / track / "asm" / task / attempt
        if folder.resolve() != folder or any((folder / name).is_symlink() for name in ("main.asm", "vcomputer.toml")):
            raise LearningError("Проверьте папку работы. Ссылки не поддерживаются.")
        return folder

    def _read(self, track, task, attempt, starter):
        if not attempt:
            return starter
        path = self._folder(track, task, attempt["key"]) / "main.asm"
        if path.stat().st_size > _MAX_CODE_BYTES:
            raise LearningError("Размер main.asm превышает 512 КиБ.")
        return path.read_text(encoding="utf-8-sig")

    def view(self, track, uid=None, stage=None):
        with self.lock:
            try:
                state, route, task, _ = self._select(self.ws.load_progress(), track, uid, stage)
                uid, stage = route["id"], route["stage"]
                content = lesson(uid, track, stage)
                attempt = hp.active(route, task)
                code = self._read(track, task, attempt, content["starter"])
                debug = self.debugger.request() if self.owner == (track, task, attempt.get("key")) else None
                sha = _digest(code)
                if debug and debug["trace"] and self.digest == sha:
                    row = debug["trace"][0]
                    hp.observe(self.ws, "assembly", track, task, attempt, content["version"],
                               {"source": self.digest, "step": row["step"], "command": row["name"],
                                    "a": row["a"], "next_a": row["next_a"]})
                credits = hp.summary({"assembly": state})
                passed = {(c["id"], c["stage"]) for c in credits if not c["previous_version"]}
                lessons = [
                    {
                        "id": key, "title": title, "after": unit,
                        "practice": (key, "practice") in passed, "transfer": (key, "transfer") in passed,
                    }
                    for key, (title, unit) in LESSONS.items()
                ]
                details = hp.details(route, task, content, attempt.get("check", {}).get("checked_sha256") == sha)
                previous = attempt.get("evidence", {})
                facts = previous.get(str(content["version"]), {})
                details.update(
                    from_blank=attempt.get("from_blank", not attempt and task == "asm_03_branch_transfer"),
                    snapshots=facts.get("snapshots", []),
                    pairs=facts.get("pairs"), pairs_locked=facts.get("pairs_locked", False),
                    older_notes=[dict(version=v, reflection=f["reflection"]) for v, f in previous.items()
                                 if v != str(content["version"]) and f.get("reflection")],
                )
                if "answer" not in details:
                    content.pop("debrief")
                content.pop("answer")
                return dict(content, id=uid, track=track, stage=stage, code=code, sha256=sha, filename="main.asm",
                            lessons=lessons, operations=[asdict(op) for op in TABLE if op.version == 1],
                            demo=introduction() if uid not in ("free", "asm_01_store") else [],
                            debug=debug, language="asm", credits=[c for c in credits if c["id"] == uid],
                            changed=bool(debug and self.digest != sha), **details)
            except (OSError, UnicodeError, AssemblyError) as exc:
                raise LearningError(str(exc)) from None

    def action(self, payload):
        track, uid, stage, cmd = (payload.get(key) for key in ("track", "id", "stage", "action"))
        with self.lock:
            try:
                with self.ws.lock, file_lock(self.ws.progress_path):
                    progress = self.ws.load_progress()
                    state, route, task, _ = self._select(progress, track, uid, stage)
                    uid, stage = route["id"], route["stage"]
                    item = hp.active(route, task)
                    hp.ensure_active(item, payload)
                    owner = (track, task, item.get("key"))
                    if cmd in ("step", "frame", "pause", "continue", "stop", "reset", "keys"):
                        keys = payload.get("keys", [])
                        seq = payload.get("seq")
                        debug = self.debugger.last
                        if (self.owner != owner or not debug or payload.get("run_id") != debug["run_id"]
                                or type(seq) is not int or seq != debug["seq"] + 1):
                            raise ExperimentConflict("Команда устарела. Обновите состояние процессора.")
                        if not isinstance(keys, list) or not all(type(k) is int and 0 <= k < 256 for k in keys):
                            raise LearningError("Ожидаются коды клавиш от 0 до 255.")
                        self.debugger.request(cmd, payload["run_id"], seq, keys)
                        return self.view(track, uid, stage)
                    if cmd not in ("save", "retry", "check", "assemble", "portfolio", "select", "hint", "remember"):
                        raise LearningError("Неизвестная команда процессора.")
                    if cmd == "check" and uid == "free":
                        raise LearningError("Здесь можно запускать свои программы. Выберите упражнение для проверки.")
                    content = lesson(uid, track, stage)
                    starter = content["starter"]
                    saved = self._read(track, task, item, starter)
                    if payload.get("sha256") != _digest(saved):
                        raise ExperimentConflict("Сохранённый файл изменился. Скопируйте правки перед обновлением.")
                    if cmd == "select":
                        hp.select(route, task, payload.get("selected"))
                        self._read(track, task, hp.active(route, task), starter)
                        self.ws.save_progress(progress)
                        return self.view(track, uid, stage)
                    code = payload.get("code", saved)
                    if not isinstance(code, str) or len(code.encode("utf-8")) > _MAX_CODE_BYTES:
                        raise LearningError("Нужен текст программы до 512 КиБ.")
                    code = code.replace("\r\n", "\n").replace("\r", "\n")
                    new = not item or cmd == "retry"
                    if new:
                        if cmd == "retry":
                            code = starter
                            if uid == "free" and payload.get("example") is True:
                                code = SAMPLE
                        item = hp.new_attempt(route, task, content["version"])
                        item["from_blank"] = task == "asm_03_branch_transfer" and not starter
                    facts = hp.record(item, content, payload,
                                      predict=cmd in ("assemble", "check") and "prediction" in payload)
                    _record_plan(facts, payload, task)
                    if cmd == "remember":
                        if self.owner != owner or self.digest != _digest(code) or saved != code:
                            raise ExperimentConflict("Код изменился. Соберите его заново и выберите строку трассы.")
                        note = _trace_note(self.debugger.request(), payload, self.digest)
                        notes = facts.setdefault("snapshots", [])
                        if not any(n["step"] == note["step"] and n["run_id"] == note["run_id"] for n in notes):
                            facts["snapshots"] = (notes + [note])[-8:]
                    folder = self._folder(track, task, item["key"])
                    if new:
                        folder.mkdir(parents=True, exist_ok=False)
                        atomic_write_text(folder / "vcomputer.toml", '[run]\nmain = "main.asm"\nisa = 1\n')
                    if new or saved != code:
                        atomic_write_text(folder / "main.asm", code)
                    if cmd in ("check", "assemble"):
                        atomic_write_text(self.ws.state_dir / "assembly" / (_digest(code) + ".asm"), code)
                    if cmd == "portfolio":
                        project = self.ws.portfolio.add(folder, lesson(uid, track, stage)["title"])
                        item["project_id"] = project["id"]
                    self.ws.save_progress(progress)
                if cmd == "assemble":
                    try:
                        self.debugger.start(folder, code)
                        self.owner, self.digest = (track, task, item["key"]), _digest(code)
                    except AssemblyError as exc:
                        return dict(self.view(track, uid, stage), check={
                            "code": 2, "passed": False, "message": str(exc), "error": exc.detail, "rows": [],
                        })
                elif cmd == "check":
                    result = check_source(task, code)
                    with self.ws.lock, file_lock(self.ws.progress_path):
                        progress = self.ws.load_progress()
                        state, route, _, _ = self._select(progress, track, uid, stage)
                        current = hp.active(route, task)
                        if current["key"] != item["key"]:
                            raise ExperimentConflict("Открыта другая попытка.")
                        if self._read(track, task, current, starter) != code:
                            raise ExperimentConflict("Код изменился во время проверки. Проверьте свежую версию.")
                        blank = bool(current.get("from_blank") and task == "asm_03_branch_transfer" and result["passed"])
                        result.update(at=_stamp(), run_id=secrets.token_hex(12), from_blank=blank)
                        hp.checked(state, task, track, current, result, current["evidence"][str(content["version"])])
                        if blank:
                            state["passed"][task]["from_blank"] = True
                        self.ws.save_progress(progress)
                return self.view(track, uid, stage)
            except (OSError, UnicodeError, AssemblyError) as exc:
                raise LearningError(str(exc)) from None
