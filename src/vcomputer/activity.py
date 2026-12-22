"""Bounded, opt-in and local-only activity journal for course pilots."""

import json
import math
import os
import re
import threading
import time
from pathlib import Path

from .file_lock import atomic_write_bytes, file_lock

_ID = re.compile(r"^[a-z0-9_]{1,80}$")
_EVENT_FIELDS = {
    "session_start": ("track",),
    "route_changed": ("track",),
    "screen_opened": ("track", "screen", "unit_id"),
    "active_time": ("track", "screen", "unit_id", "seconds"),
    "first_edit_detected": ("track", "unit_id"),
    "run_result": ("track", "screen", "unit_id", "outcome"),
    "hint_used": ("track", "unit_id", "hint_index"),
    "check_result": ("track", "unit_id", "task_id", "level", "passed"),
    "achievement_earned": ("track", "unit_id", "achievement_id"),
}


def _safe_timestamp(value, default=0.0):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


class ActivityJournal:
    """Append small course events and export them without absolute timestamps or paths."""

    MAX_BYTES = 1024 * 1024
    MAX_EVENT_BYTES = 4096

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def append(self, event):
        row = dict(event)
        row["schema_version"] = 1
        encoded = (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(encoded) > self.MAX_EVENT_BYTES:
            raise ValueError("activity event exceeds the size limit")
        with self.lock, file_lock(self.path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            existing = self.path.read_bytes() if self.path.is_file() else b""
            if len(existing) + len(encoded) <= self.MAX_BYTES:
                with self.path.open("ab") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                return
            lines = existing.splitlines(keepends=True)
            size = len(existing)
            while lines and size + len(encoded) > self.MAX_BYTES:
                size -= len(lines.pop(0))
            compacted = b"".join(lines) + encoded
            if len(compacted) > self.MAX_BYTES:
                compacted = encoded
            atomic_write_bytes(self.path, compacted)

    def events(self):
        with self.lock, file_lock(self.path):
            if not self.path.is_file():
                return []
            raw = self.path.read_bytes()
        if len(raw) > self.MAX_BYTES:
            raw = raw[-self.MAX_BYTES:]
        result = []
        for line in raw.splitlines():
            try:
                row = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue  # Ignore a partial final line after an interrupted write.
            if isinstance(row, dict) and row.get("schema_version") == 1:
                result.append(row)
        return result

    def export(self):
        """Return the shareable subset; never include path, code, output, or wall-clock time."""
        events = self.events()
        sessions = {}
        starts = {}
        exported = []
        for event in events:
            name = event.get("event")
            if name not in _EVENT_FIELDS:
                continue
            session_id = str(event.get("session_id", "unknown"))
            if session_id not in sessions:
                sessions[session_id] = len(sessions) + 1
                starts[session_id] = _safe_timestamp(event.get("timestamp", 0.0))
            timestamp = _safe_timestamp(event.get("timestamp", starts[session_id]), starts[session_id])
            row = {
                "session": sessions[session_id],
                "elapsed_seconds": round(max(0.0, timestamp - starts[session_id]), 1),
                "event": name,
            }
            for key in _EVENT_FIELDS[name]:
                value = event.get(key)
                if key == "track" and value in ("junior", "adult"):
                    row[key] = value
                elif key == "screen" and value in ("lesson", "portfolio"):
                    row[key] = value
                elif key in ("unit_id", "task_id", "achievement_id") and isinstance(value, str) and _ID.fullmatch(value):
                    row[key] = value
                elif key == "seconds" and type(value) is int and 1 <= value <= 120:
                    row[key] = value
                elif key == "hint_index" and type(value) is int and 1 <= value <= 3:
                    row[key] = value
                elif key == "level" and value in ("practice", "transfer"):
                    row[key] = value
                elif key == "outcome" and value in ("success", "error", "stopped"):
                    row[key] = value
                elif key == "passed" and type(value) is bool:
                    row[key] = value
            exported.append(row)
        return {
            "format": "virtual-computer-pilot-activity",
            "schema_version": 1,
            "session_count": len(sessions),
            "event_count": len(exported),
            "privacy": {
                "local_only": True,
                "contains_absolute_time": False,
                "contains_code_paths_or_output": False,
                "description": ("Course screens, visible time, first-change detection, run/check outcomes, "
                                "hints and achievement IDs only."),
            },
            "events": exported,
        }

    def count(self):
        return len(self.events())

    def summary(self):
        """Aggregate the retained, allowlisted events for a local pilot overview."""
        events = [row for row in self.events() if row.get("event") in _EVENT_FIELDS]
        session_starts = {}
        for row in events:
            session = str(row.get("session_id", "unknown"))
            timestamp = _safe_timestamp(row.get("timestamp", 0.0))
            if row.get("event") == "session_start" or session not in session_starts:
                session_starts[session] = timestamp
        first_edit_delays = [
            max(0.0, _safe_timestamp(row.get("timestamp", 0.0)) -
                session_starts.get(str(row.get("session_id", "unknown")), 0.0))
            for row in events if row.get("event") == "first_edit_detected"
        ]
        return {
            "screen_openings": sum(row.get("event") == "screen_opened" for row in events),
            "lesson_openings": sum(row.get("event") == "screen_opened" and row.get("screen") == "lesson"
                                    for row in events),
            "portfolio_openings": sum(row.get("event") == "screen_opened" and row.get("screen") == "portfolio"
                                       for row in events),
            "active_seconds": sum(row.get("seconds", 0) for row in events
                                   if row.get("event") == "active_time" and
                                   type(row.get("seconds")) is int and 1 <= row["seconds"] <= 120),
            "hints": sum(row.get("event") == "hint_used" for row in events),
            "checks_passed": sum(row.get("event") == "check_result" and row.get("passed") is True
                                 for row in events),
            "checks_failed": sum(row.get("event") == "check_result" and row.get("passed") is False
                                 for row in events),
            "launch_errors": sum(row.get("event") == "run_result" and row.get("outcome") == "error"
                                 for row in events),
            "first_edits": len(first_edit_delays),
            "first_edit_delay_average_seconds": (round(sum(first_edit_delays) / len(first_edit_delays), 1)
                                                  if first_edit_delays else None),
            "achievements": sum(row.get("event") == "achievement_earned" for row in events),
        }
