"""Мелкие помощники."""

import sys


def say(message, stream=None):
    """Печать сообщения в консоль без падения на символах, которых нет в её кодировке."""
    stream = stream or sys.stderr
    if stream is None:          # pythonw без консоли
        return
    try:
        stream.write(message + "\n")
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        stream.write(message.encode(enc, "replace").decode(enc) + "\n")
    try:
        stream.flush()
    except (OSError, ValueError):
        pass
