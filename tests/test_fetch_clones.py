"""Tests for agent_tool_hub.fetch.clones.LocalRepoStore."""

import json
import time
from pathlib import Path

import pytest

from agent_tool_hub.fetch.clones import LocalRepoStore, scan_existing_clones


@pytest.fixture
def store(tmp_path: Path) -> LocalRepoStore:
    """A LocalRepoStore rooted at tmp_path."""
    return LocalRepoStore(base_dir=tmp_path)


def _populate_fake_clone(base: Path, slug: str, files: dict[str, str]) -> Path:
    """Create a fake clone dir under base/{slug}/ with the given files.

    Returns the clone directory path.
    """
    clone_dir = base / slug
    clone_dir.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        target = clone_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return clone_dir


def test_read_file_returns_none_when_slug_not_registered(store: LocalRepoStore):
    result = store.read_file(slug="owner/not-cloned", path="README.md")
    assert result is None


def test_read_file_returns_content_for_registered_slug(
    store: LocalRepoStore, tmp_path: Path
):
    _populate_fake_clone(
        tmp_path, "owner/repo", {"skills/x/SKILL.md": "---\nname: x\n---\n"}
    )
    store.register(slug="owner/repo", local_path=tmp_path / "owner/repo")

    content = store.read_file(slug="owner/repo", path="skills/x/SKILL.md")
    assert content == "---\nname: x\n---\n"


def test_read_file_returns_none_for_missing_path_in_registered_slug(
    store: LocalRepoStore, tmp_path: Path
):
    _populate_fake_clone(tmp_path, "owner/repo", {"README.md": "hi"})
    store.register(slug="owner/repo", local_path=tmp_path / "owner/repo")

    assert store.read_file(slug="owner/repo", path="does-not-exist.md") is None


def test_read_file_refuses_path_escape(store: LocalRepoStore, tmp_path: Path):
    _populate_fake_clone(tmp_path, "owner/repo", {"README.md": "hi"})
    # Create a sibling file outside the clone
    (tmp_path / "evil.txt").write_text("secret", encoding="utf-8")
    store.register(slug="owner/repo", local_path=tmp_path / "owner/repo")

    # Path traversal should not reach outside the clone dir
    assert store.read_file(slug="owner/repo", path="../evil.txt") is None


def test_scan_tree_returns_blob_entries(store: LocalRepoStore, tmp_path: Path):
    _populate_fake_clone(
        tmp_path,
        "owner/repo",
        {
            "skills/a/SKILL.md": "a",
            "skills/b/SKILL.md": "b",
            "README.md": "r",
        },
    )
    store.register(slug="owner/repo", local_path=tmp_path / "owner/repo")

    entries = store.scan_tree(slug="owner/repo")
    assert entries is not None
    paths = sorted(e["path"] for e in entries)
    types = {e["type"] for e in entries}
    assert paths == ["README.md", "skills/a/SKILL.md", "skills/b/SKILL.md"]
    assert types == {"blob"}


def test_scan_tree_returns_none_for_unregistered_slug(store: LocalRepoStore):
    assert store.scan_tree(slug="owner/missing") is None


def test_scan_tree_skips_dot_git(store: LocalRepoStore, tmp_path: Path):
    _populate_fake_clone(
        tmp_path,
        "owner/repo",
        {
            "skills/a/SKILL.md": "a",
            ".git/HEAD": "ref: refs/heads/main",
            ".git/config": "[core]\n",
        },
    )
    store.register(slug="owner/repo", local_path=tmp_path / "owner/repo")

    entries = store.scan_tree(slug="owner/repo")
    assert entries is not None
    paths = [e["path"] for e in entries]
    assert ".git/HEAD" not in paths
    assert ".git/config" not in paths
    assert "skills/a/SKILL.md" in paths


def test_registered_slugs_returns_all(store: LocalRepoStore, tmp_path: Path):
    _populate_fake_clone(tmp_path, "a/b", {"x.md": "1"})
    _populate_fake_clone(tmp_path, "c/d", {"y.md": "2"})
    store.register(slug="a/b", local_path=tmp_path / "a/b")
    store.register(slug="c/d", local_path=tmp_path / "c/d")

    assert set(store.registered_slugs()) == {"a/b", "c/d"}


def _write_index(repo_dir: Path, cloned_at: float, slug: str, branch: str = "main") -> None:
    idx = repo_dir / "index.json"
    idx.write_text(
        json.dumps({"slug": slug, "branch": branch, "cloned_at": cloned_at}),
        encoding="utf-8",
    )


def test_scan_existing_clones_registers_fresh_only(tmp_path: Path):
    now = time.time()
    # Fresh clone (age 1 hour)
    _populate_fake_clone(tmp_path, "owner/fresh", {"README.md": "hi"})
    _write_index(tmp_path / "owner/fresh", cloned_at=now - 3600, slug="owner/fresh")
    # Stale clone (age 48 hours; TTL default 24h)
    _populate_fake_clone(tmp_path, "owner/stale", {"README.md": "old"})
    _write_index(tmp_path / "owner/stale", cloned_at=now - 48 * 3600, slug="owner/stale")

    store = scan_existing_clones(base_dir=tmp_path, ttl_hours=24)

    assert "owner/fresh" in store.registered_slugs()
    assert "owner/stale" not in store.registered_slugs()


def test_scan_existing_clones_ignores_dir_without_index(tmp_path: Path):
    _populate_fake_clone(tmp_path, "owner/noindex", {"README.md": "hi"})
    # No index.json written

    store = scan_existing_clones(base_dir=tmp_path, ttl_hours=24)
    assert store.registered_slugs() == []


def test_scan_existing_clones_returns_empty_for_missing_base_dir(tmp_path: Path):
    missing = tmp_path / "does-not-exist"
    store = scan_existing_clones(base_dir=missing, ttl_hours=24)
    assert store.registered_slugs() == []
