"""Atomic file writes via tmp-file + rename."""

from pathlib import Path


def atomic_write_text(path: Path, content: str) -> None:
    """Write ``content`` to ``path`` atomically.

    Creates parent directories if needed. Writes to ``path.tmp`` first,
    then renames to ``path``. On success, no ``.tmp`` file remains. If
    the process crashes mid-write, the target file is either unchanged
    or a stale ``.tmp`` is left behind (callers should clean these up
    with their own sweep).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.rename(path)
