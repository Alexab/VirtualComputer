"""Учебные опыты с прогнозом, практикой и переносом навыка. Старые задания и их проверки остаются независимыми."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .._version import HW_VERSION
from ..file_lock import atomic_write_bytes, atomic_write_text, file_lock
from . import evidence
from .catalog import _MAX_CODE_BYTES, LearningError, _course_resource
from .snapshots import SourceSnapshot

EXPERIMENT = "two_letters"
STAGES = ("predict", "practice", "transfer")
_ID = re.compile(r"[0-9a-f]{24}")


class ExperimentConflict(LearningError):
    """Текущая версия попытки изменилась в другом окне."""


def _check_track(track):
    if track not in ("junior", "adult"):
        raise LearningError("Выберите детский или взрослый маршрут.")


def _stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _attempt(stage, version, variant):
    return {"attempt_id": secrets.token_hex(12), "stage": stage, "version": version, "variant": variant,
            "created": _stamp(), "prediction": None, "passed": False, "result_id": None}


def _code(raw):
    if len(raw) > _MAX_CODE_BYTES:
        raise LearningError("Размер main.py превышает 512 КиБ.")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise LearningError("Сохраните main.py в UTF-8 во внешнем редакторе.") from None


class CourseExperiment:
    """Прогресс хранит ссылки на запуски. Код и наблюдения остаются в папке ученика."""

    def __init__(self, workspace, unit):
        self.ws = workspace
        self.unit = unit
        self.ident = f"workshop_{unit}" if unit else EXPERIMENT
        if unit:
            block = workspace.units[unit]
            self.spec = {"unit_id": unit, "skill_id": evidence.skills_for(unit, "workshop", "transfer")[0],
                         "version": block["workshop_version"]}
        else:
            self.spec = workspace._catalog_data["experiments"][EXPERIMENT]
        self.version = self.spec["version"]
        self.archive = workspace.state_dir / "experiments" / self.ident
        self.running = threading.Lock()
        self._running_id = None

    def _lesson(self, track, stage, variant):
        if self.unit:
            from ..experiment_tasks import spec
            return spec(self.unit, track, stage, variant)
        from ..experiments import describe, starter
        return dict(describe(stage, variant=variant), code=starter(stage, variant=variant),
                    hints=self.spec[f"{track}_hints"])

    def _task(self, stage):
        return f"{self.ident}_{stage}"

    def _state(self, progress, track):
        _check_track(track)
        store = progress.setdefault("experiments", {}).setdefault(self.ident, {
            "version": self.version, "completed": [], "routes": {},
        })
        if type(store.get("version")) is not int or store["version"] > self.version:
            raise LearningError("У этого опыта другая версия. Предыдущие записи сохранены.")
        if store["version"] < self.version:
            store.setdefault("history", []).append({
                "version": store["version"], "completed": store["completed"],
                "observed": store.get("observed", False),
                "routes": store["routes"], "archived_at": _stamp(),
            })
            store.update(version=self.version, completed=[], routes={}, observed=False)
        route = store["routes"].setdefault(track, {"active": False, "current": "new", "attempts": {}})
        return store, route

    def _folder(self, track, attempt_id):
        if not isinstance(attempt_id, str) or not _ID.fullmatch(attempt_id):
            raise LearningError("Не удалось определить папку опыта.")
        folder = self.ws.root / "work" / track / "experiments" / self.ident / attempt_id
        if folder.resolve() != folder:
            raise LearningError("Папка опыта не должна ссылаться на другую папку.")
        return folder

    def _create(self, store, track, stage):
        route = store["routes"][track]
        # У обоих маршрутов одна последовательность задач. Повторный запуск
        # или выбор прежней попытки сохраняет её собственные координаты.
        variant = 0
        if stage == "transfer":
            variant = sum(attempt["stage"] == stage for data in store["routes"].values()
                          for attempt in data["attempts"].values())
        item = _attempt(stage, self.version, variant)
        key = item["attempt_id"]
        folder = self._folder(track, key)
        folder.mkdir(parents=True, exist_ok=False)
        cfg = self._lesson(track, stage, variant)
        config = ('[computer]\nmode = "text"\nfont = 8\n'
                  f'width = {cfg.get("width", 320)}\nheight = {cfg.get("height", 240)}\n'
                  '[run]\nmain = "main.py"\n')
        atomic_write_text(folder / "vcomputer.toml", config)
        atomic_write_text(folder / "main.py", cfg["code"])
        route["attempts"][key] = item
        route["current"] = key
        route["active"] = True
        return item

    def _offered(self, track):
        if self.unit:
            return True
        # Предложение доступно и после правки во внешнем редакторе, независимо от журнала.
        unit = self.spec["entry_points"][0]
        folder = self.ws.project_dir(unit, track)
        if not folder:
            return False
        script = folder / "main.py"
        try:
            if script.is_symlink() or script.stat().st_size > _MAX_CODE_BYTES:
                return False
            return script.read_text(encoding="utf-8") != _course_resource(self.ws.units[unit]["starter"])
        except (OSError, UnicodeError):
            return False

    def _snapshot(self, track, item):
        # Даже одинаковый код может проверяться на разных парах клеток.
        scenario = f"{self._task(item['stage'])}:{item['variant']}"
        return SourceSnapshot.capture(self._folder(track, item["attempt_id"]), scenario, self.version)

    def _report(self, item):
        key = item.get("result_id")
        if key is None:
            return None
        if not isinstance(key, str) or not _ID.fullmatch(key):
            return None
        try:
            result = json.loads((self.archive / "runs" / f"{key}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None  # Код попытки по-прежнему можно открыть и повторно запустить.
        if (isinstance(result, dict) and result.get("attempt_id") == item["attempt_id"]
                and result.get("run_id") == key and result.get("version") == item["version"]
                and result.get("variant") == item.get("variant")
                and result.get("stage") == item["stage"] and type(result.get("passed")) is bool
                and isinstance(result.get("finished_at"), str)
                and isinstance(result.get("source_sha256"), str)
                and re.fullmatch(r"[a-f0-9]{64}", result["source_sha256"])):
            return result
        return None

    def _view(self, store, route, track):
        key = route["current"]
        item = route["attempts"].get(key)
        stage = item["stage"] if item else STAGES[0]
        variant = item["variant"] if item else 0
        lesson = self._lesson(track, stage, variant)
        pending = bool(item and self._running_id and item.get("last_started") == self._running_id
                       and item.get("result_id") != self._running_id)
        result = self._report(item) if item and not pending else None
        unavailable = ""
        changed = False
        if item:
            try:
                snapshot = self._snapshot(track, item)
                raw = snapshot.files["main.py"]
                code = _code(raw)
                changed = bool(result and result["source_sha256"] != snapshot.digest)
            except (LearningError, OSError) as exc:
                # Ученик может удалить или переместить файл в проводнике.
                # Оставляем доступ к списку попыток и созданию новой.
                unavailable = str(exc) if isinstance(exc, LearningError) else "Папка опыта или файл недоступны."
                code, raw, result = "", b"", None
        else:
            code = lesson["code"]
            raw = code.encode("utf-8")
        attempts = [
            {"attempt_id": ident, "stage": row["stage"], "passed": row["passed"], "active": ident == key}
            for ident, row in reversed(route["attempts"].items())
        ]
        used = item.get("hints_used", 0) if item else 0
        previous = []
        for record in reversed(store.get("history", [])):
            for name, old_route in record["routes"].items():
                for attempt in reversed(old_route["attempts"].values()):
                    report = self._report(attempt)
                    if report:
                        previous.append({"track": name, "version": record["version"],
                                         "stage": attempt["stage"], "passed": report["passed"],
                                         "finished_at": report["finished_at"], "message": report.get("message", "")})
        observation = item.get("observation") if item else None
        if not result or not observation or result["run_id"] != observation["run_id"]:
            observation = None
        public = {k: lesson[k] for k in ("title", "instruction", "question", "options", "challenge")} if self.unit else {
            k: v for k, v in lesson.items() if k not in ("hints", "code")
        }
        if self.unit and result and result["passed"] and not changed and stage == "predict":
            public.update(explanation=lesson["explanation"], answer=lesson["answer"])
        return {
            **public, "stage": stage, "variant": variant, "track": track, "version": self.version,
            "experiment_id": self.ident, "task_id": self._task(stage), "available": True,
            "unit_id": self.spec["unit_id"], "skill_id": self.spec["skill_id"],
            "applications": self.ws.portfolio.assessments(skill_id=self.spec["skill_id"]),
            "hints_used": used, "hints": lesson["hints"][:used],
            "running": pending, "unavailable": unavailable,
            "observation": observation, "observed": store.get("observed", False),
            "previous": previous,
            "folders": {name: f"work/{name}/experiments/{self.ident}/"
                        for name, data in store["routes"].items() if data["attempts"]},
            "offered": self._offered(track), "active": route["active"],
            "attempt_id": key, "attempts": attempts, "code": code,
            "sha256": "" if unavailable else hashlib.sha256(raw).hexdigest(),
            "prediction": item["prediction"] if item else None, "result": result,
            "changed_after_run": changed, "completed": list(store["completed"]),
        }

    def view(self, track):
        with self.ws.lock, file_lock(self.ws.progress_path):
            store, route = self._state(self.ws.load_progress(), track)
            return self._view(store, route, track)

    def _save(self, item, track, payload):
        code = payload.get("code")
        if not isinstance(code, str):
            raise LearningError("Передайте текст программы.")
        try:
            raw = code.encode("utf-8")
        except UnicodeEncodeError:
            raise LearningError("Не удалось сохранить текст в UTF-8.") from None
        _code(raw)
        if (
            self.unit and item["stage"] == "predict"
            and code.replace("\r\n", "\n") != self._lesson(track, "predict", 0)["code"].replace("\r\n", "\n")
        ):
            raise LearningError("В прогнозе запустите исходный пример. Менять код можно на следующем шаге.")
        snapshot = self._snapshot(track, item)
        if snapshot.script_sha256 != payload.get("sha256"):
            raise ExperimentConflict("Код изменён в другом окне. Скопируйте свои правки и откройте опыт заново.")
        if snapshot.files["main.py"].replace(b"\r\n", b"\n") != raw.replace(b"\r\n", b"\n"):
            snapshot.validate_replacement(raw)
            atomic_write_bytes(self._folder(track, item["attempt_id"]) / "main.py", raw)
            snapshot = self._snapshot(track, item)
            if snapshot.files["main.py"] != raw:
                raise ExperimentConflict("Файл изменился после сохранения. Повторно откройте опыт.")
        return snapshot

    def action(self, payload):
        if payload.get("action") != "run":
            return self._apply(payload)
        if not self.running.acquire(blocking=False):
            raise ExperimentConflict("Опыт ещё выполняется. Дождитесь его завершения.")
        try:
            return self._apply(payload)
        finally:
            self._running_id = None
            self.running.release()

    def _apply(self, payload):
        track, action = payload.get("track"), payload.get("action")
        with self.ws.lock, file_lock(self.ws.progress_path):
            progress = self.ws.load_progress()
            store, route = self._state(progress, track)
            key = route["current"]
            if payload.get("attempt_id") != key:
                raise ExperimentConflict("В другой вкладке выбрана другая попытка. Откройте опыт заново.")
            item = route["attempts"].get(key)
            if action == "open":
                if not item:
                    self._create(store, track, STAGES[0])
                route["active"] = True
            elif action == "close":
                route["active"] = False
            elif not item or not route["active"]:
                raise LearningError("Сначала откройте опыт.")
            elif action in ("retry", "restart"):
                self._create(store, track, item["stage"] if action == "retry" else STAGES[0])
            elif action == "select":
                target = payload.get("target_id")
                if not isinstance(target, str) or target not in route["attempts"]:
                    raise LearningError("Попытка не найдена в этом маршруте.")
                route["current"] = target
            elif action == "predict":
                choice = payload.get("prediction")
                choices = ("left", "right", "both")
                if self.unit:
                    choices = tuple(str(i) for i in range(len(self._lesson(track, "predict", 0)["options"])))
                if item["stage"] != "predict" or choice not in (*choices, "unknown"):
                    raise LearningError("Выберите прогноз или «Пока не знаю».")
                if item["prediction"] != choice:
                    item.update(prediction=choice, predicted_at=_stamp(), result_id=None, last_started=None)
            elif action == "hint":
                used = item.get("hints_used", 0)
                if item["stage"] != "practice" or used >= len(self._lesson(track, "practice", 0)["hints"]):
                    raise LearningError("На этом шаге нет следующей подсказки.")
                item["hints_used"] = used + 1
            elif action == "observe" and not self.unit:
                result, offset = self._report(item), payload.get("offset")
                if (item["stage"] != "predict" or not result or not result["passed"]
                        or result["run_id"] != payload.get("run_id")
                        or result["source_sha256"] != self._snapshot(track, item).digest):
                    raise ExperimentConflict("Запустите опыт ещё раз и сравните новые снимки.")
                if type(offset) is not int or not 0 <= offset < 8:
                    raise LearningError("Выберите номер байта от 0 до 7.")
                correct = result.get("differences") == [offset]
                item["observation"] = {"run_id": result["run_id"], "offset": offset,
                                       "correct": correct, "at": _stamp()}
                if correct:
                    store["observed"] = True
            elif action == "next":
                result = self._report(item)
                index = STAGES.index(item["stage"])
                if index + 1 == len(STAGES):
                    raise LearningError("Это последний шаг опыта.")
                if not result or not result["passed"] or result["source_sha256"] != self._snapshot(track, item).digest:
                    raise LearningError("Для перехода запустите и выполните текущий шаг.")
                self._create(store, track, STAGES[index + 1])
            elif action in ("save", "run"):
                if action == "run" and item["stage"] == "predict":
                    if not item["prediction"]:
                        raise LearningError("Перед запуском выберите прогноз или «Пока не знаю».")
                    if item["prediction"] != payload.get("prediction"):
                        raise ExperimentConflict("Прогноз изменён в другой вкладке. Откройте опыт заново.")
                snapshot = self._save(item, track, payload)
                if action == "run":
                    snapshot.archive(self.archive / "sources")
                    item["last_started"] = secrets.token_hex(12)
                    self._running_id = item["last_started"]
            else:
                raise LearningError("Неизвестное действие опыта.")
            self.ws.save_progress(progress)
            if action != "run":
                return self._view(store, route, track)
        # Во время выполнения Python сохранение из другой вкладки и чтение прогресса доступны.
        return self._execute(track, item, snapshot)

    def _execute(self, track, item, snapshot):
        stage = item["stage"]
        key = item["attempt_id"]
        run_id = item["last_started"]
        with TemporaryDirectory(prefix="vc-letters-") as directory:
            copy = Path(directory) / "project"
            snapshot.extract(copy)
            if self.unit:
                from ..experiment_tasks import execute
                result = execute(self._lesson(track, stage, item["variant"]), copy)
            else:
                from ..experiments import run_experiment
                result = run_experiment(stage, copy, variant=item["variant"])
        result.update(
            run_id=run_id, attempt_id=key, track=track, stage=stage, task_id=self._task(stage), variant=item["variant"],
            hardware_version=HW_VERSION, scenario=self.ident,
            version=self.version, prediction=item["prediction"], predicted_at=item.get("predicted_at"),
            hints_used=item.get("hints_used", 0),
            checked_sha256=snapshot.script_sha256, source_sha256=snapshot.digest, finished_at=_stamp(),
        )
        atomic_write_text(self.archive / "runs" / f"{run_id}.json", json.dumps(result, ensure_ascii=False))
        with self.ws.lock, file_lock(self.ws.progress_path):
            progress = self.ws.load_progress()
            store, route = self._state(progress, track)
            current = route["attempts"].get(key)
            if not current or current.get("last_started") != run_id:
                raise ExperimentConflict("Прогноз или запуск уже изменился. Откройте последний результат.")
            current["result_id"] = run_id
            if result["passed"]:
                # Последующий запуск, подсказка или правка не должны менять
                # сведения о программе, с которой пройден этот этап.
                source = "workshop" if self.unit else "experiment"
                record = evidence.proof(self.spec["unit_id"], source, stage, key, result["hints_used"])
                record.update(run_id=run_id, task_id=result["task_id"], version=self.version,
                              checked_at=result["finished_at"], source_sha256=snapshot.digest)
                successes = current.setdefault("successes", [])
                if successes and all(successes[-1][k] == record[k] for k in ("source_sha256", "hints_used")):
                    successes[-1] = record
                else:
                    successes.append(record)
                current["passed"] = True
                if self.unit and stage == "predict":
                    store["observed"] = True
                if stage not in store["completed"]:
                    store["completed"].append(stage)
            self.ws.save_progress(progress)
            return self._view(store, route, track)


class LetterExperiment(CourseExperiment):
    def __init__(self, workspace):
        super().__init__(workspace, None)
