"""Tests for fetch_repo_trees local_store integration."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from agent_tool_hub.fetch.clones import LocalRepoStore
from agent_tool_hub.fetch.repo_trees import fetch_repo_trees


def _checkpoint() -> MagicMock:
    cp = MagicMock()
    cp.load_partial.return_value = {}
    return cp


@pytest.mark.asyncio
async def test_fetch_repo_trees_reads_from_local_store_when_available(tmp_path: Path):
    clone_dir = tmp_path / "owner/repo"
    (clone_dir / "skills/x").mkdir(parents=True)
    (clone_dir / "skills/x/SKILL.md").write_text("body", encoding="utf-8")
    (clone_dir / "README.md").write_text("readme", encoding="utf-8")
    store = LocalRepoStore(base_dir=tmp_path)
    store.register(slug="owner/repo", local_path=clone_dir)

    gh = MagicMock()
    gh.fetch_tree = AsyncMock(side_effect=AssertionError("API must not be called"))

    async with httpx.AsyncClient() as client:
        trees = await fetch_repo_trees(
            slugs=["owner/repo"],
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    paths = sorted(e["path"] for e in trees["owner/repo"])
    assert paths == ["README.md", "skills/x/SKILL.md"]
    assert gh.fetch_tree.await_count == 0


@pytest.mark.asyncio
async def test_fetch_repo_trees_falls_back_to_api_when_slug_not_in_local_store(
    tmp_path: Path,
):
    # Store is empty — slug not registered
    store = LocalRepoStore(base_dir=tmp_path)

    gh = MagicMock()
    gh.fetch_tree = AsyncMock(
        return_value=[{"path": "skills/a/SKILL.md", "type": "blob"}]
    )

    async with httpx.AsyncClient() as client:
        trees = await fetch_repo_trees(
            slugs=["owner/repo"],
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert trees["owner/repo"] == [{"path": "skills/a/SKILL.md", "type": "blob"}]
    assert gh.fetch_tree.await_count == 1


@pytest.mark.asyncio
async def test_fetch_repo_trees_mixed_local_and_api(tmp_path: Path):
    # owner/local is cloned; owner/remote is not.
    clone_dir = tmp_path / "owner/local"
    clone_dir.mkdir(parents=True)
    (clone_dir / "a.md").write_text("a", encoding="utf-8")
    store = LocalRepoStore(base_dir=tmp_path)
    store.register(slug="owner/local", local_path=clone_dir)

    gh = MagicMock()
    gh.fetch_tree = AsyncMock(return_value=[{"path": "z.md", "type": "blob"}])

    async with httpx.AsyncClient() as client:
        trees = await fetch_repo_trees(
            slugs=["owner/local", "owner/remote"],
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert [e["path"] for e in trees["owner/local"]] == ["a.md"]
    assert trees["owner/remote"] == [{"path": "z.md", "type": "blob"}]
    # API called exactly once — for owner/remote only
    assert gh.fetch_tree.await_count == 1
