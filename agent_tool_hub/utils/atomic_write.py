"""Atomic file writes via tmp-file + rename."""

from pathlib import Path


def atomic_write_text(path: Path, content: str) -> None:
    """Write ``content`` to ``path`` atomically.

    Creates parent directories if needed. Writes to ``path.tmp`` first,
    then renames to ``path``. On success, no ``.tmp`` file remains. If
    the process crashes mid-write, the target file is either unchanged
    or a stale ``.tmp`` is left behind (callers should clean these up
    with their own sweep).

    Lone Unicode surrogates (e.g. ``\\uD83D`` without its low surrogate)
    occasionally leak in from upstream YAML frontmatter; strict UTF-8
    encoding would raise on these. We encode with ``errors='replace'``
    to substitute the Unicode replacement char (``\\uFFFD``) rather
    than crashing the entire pipeline over one bad byte in one file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    encoded = content.encode("utf-8", errors="replace")
    tmp_path.write_bytes(encoded)
    tmp_path.rename(path)
