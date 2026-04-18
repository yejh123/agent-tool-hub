"""Tests for agent_tool_hub.utils.atomic_write."""

from pathlib import Path

from agent_tool_hub.utils.atomic_write import atomic_write_text


def test_atomic_write_creates_parent_dirs(tmp_path: Path):
    target = tmp_path / "sub" / "dir" / "file.json"
    atomic_write_text(path=target, content='{"ok": true}')
    assert target.read_text(encoding="utf-8") == '{"ok": true}'


def test_atomic_write_overwrites_existing(tmp_path: Path):
    target = tmp_path / "file.txt"
    target.write_text("old", encoding="utf-8")
    atomic_write_text(path=target, content="new")
    assert target.read_text(encoding="utf-8") == "new"


def test_atomic_write_leaves_no_tmp_on_success(tmp_path: Path):
    target = tmp_path / "file.txt"
    atomic_write_text(path=target, content="hello")
    tmp_files = list(tmp_path.glob("*.tmp"))
    assert tmp_files == []


def test_atomic_write_writes_utf8(tmp_path: Path):
    target = tmp_path / "unicode.txt"
    atomic_write_text(path=target, content="héllo 🌍")
    assert target.read_text(encoding="utf-8") == "héllo 🌍"


def test_atomic_write_replaces_lone_surrogates(tmp_path: Path):
    """Lone surrogate code points (invalid UTF-8) must not crash the write.

    PyYAML can emit these from upstream frontmatter; strict encoding
    would raise UnicodeEncodeError and kill the whole pipeline over
    one bad item.
    """
    target = tmp_path / "surrogate.txt"
    # \uD83D is the high surrogate of the emoji 🌍 — without its low
    # partner this is an invalid UTF-8 code point.
    bad = "prefix\uD83Dsuffix"
    atomic_write_text(path=target, content=bad)
    # File should exist and read back as valid UTF-8 (with ASCII `?`
    # substituted where the lone surrogate used to be — that's how
    # Python's ``str.encode("utf-8", errors="replace")`` handles
    # unencodable code points).
    got = target.read_text(encoding="utf-8")
    assert "prefix" in got
    assert "suffix" in got
    assert "?" in got
