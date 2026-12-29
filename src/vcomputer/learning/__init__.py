"""Локальный учебный помощник Virtual Computer."""

# Сохраняем прежние пути импорта после разделения learning.py на модули.
from .catalog import _ACTIVITY_EVENTS as _ACTIVITY_EVENTS
from .catalog import _ID as _ID
from .catalog import _MAX_BODY as _MAX_BODY
from .catalog import _MAX_CODE_BODY as _MAX_CODE_BODY
from .catalog import _MAX_CODE_BYTES as _MAX_CODE_BYTES
from .catalog import _MAX_OUTPUT as _MAX_OUTPUT
from .catalog import _MAX_PACKAGE_BODY as _MAX_PACKAGE_BODY
from .catalog import _MAX_PREVIEW_BODY as _MAX_PREVIEW_BODY
from .catalog import (
    ACHIEVEMENTS,
    LearningError,
)
from .catalog import _catalog as _catalog
from .catalog import _course_resource as _course_resource
from .catalog import _file_digest as _file_digest
from .catalog import _quizzes as _quizzes
from .catalog import _split_hints as _split_hints
from .desktop import _launch_idle as _launch_idle
from .desktop import _open_editor as _open_editor
from .desktop import _open_workspace_folder as _open_workspace_folder
from .desktop import start_learning
from .runner import RunSession
from .runner import _kill_process_tree as _kill_process_tree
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
