"""Локальный учебный помощник Virtual Computer."""

from .catalog import (
    ACHIEVEMENTS,
    LearningError,
    _ACTIVITY_EVENTS,
    _ID,
    _MAX_BODY,
    _MAX_CODE_BODY,
    _MAX_CODE_BYTES,
    _MAX_OUTPUT,
    _MAX_PACKAGE_BODY,
    _MAX_PREVIEW_BODY,
    _assignment_prompt,
    _catalog,
    _course_resource,
    _file_digest,
    _quizzes,
    _split_hints,
)
from .desktop import _launch_idle, _open_editor, _open_workspace_folder, start_learning
from .runner import RunSession, _kill_process_tree
from .server import LearningService
from .workspace import LearningWorkspace

__all__ = [
    "ACHIEVEMENTS",
    "LearningError",
    "LearningService",
    "LearningWorkspace",
    "RunSession",
    "start_learning",
]
