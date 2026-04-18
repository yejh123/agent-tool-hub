"""Integration tests: enrich routes reads through LocalRepoStore when given one."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from agent_tool_hub.enrich.frontmatter import enrich_item_descriptions
from agent_tool_hub.enrich.readme import enrich_readme_descriptions
from agent_tool_hub.fetch.clones import LocalRepoStore
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata


def _repo() -> RepoMetadata:
    return RepoMetadata(
        full_name="owner/repo",
        name="repo",
        owner="owner",
        description="",
        stars=0,
        forks=0,
        license=None,
        language=None,
        topics=[],
        updated_at=None,
        created_at=None,
        html_url="https://github.com/owner/repo",
        default_branch="main",
    )


def _skill_item(path: str = "skills/foo") -> AgentExtensionItem:
    return AgentExtensionItem(
        item_id=f"tree:owner/repo:{path}",
        item_type=AgentExtensionType.SKILL,
        name="foo",
        description=None,
        repo_description="orig",
        author="owner",
        source_url=f"https://github.com/owner/repo/tree/main/{path}",
        repo_full_name="owner/repo",
        path_in_repo=path,
    )


def _checkpoint() -> MagicMock:
    cp = MagicMock()
    cp.load_partial.return_value = {}
    return cp


@pytest.mark.asyncio
async def test_enrich_item_descriptions_prefers_local_store(tmp_path: Path):
    clone_dir = tmp_path / "owner/repo"
    (clone_dir / "skills/foo").mkdir(parents=True)
    (clone_dir / "skills/foo/SKILL.md").write_text(
        "---\nname: foo-local\ndescription: From local clone\n---\n",
        encoding="utf-8",
    )
    store = LocalRepoStore(base_dir=tmp_path)
    store.register(slug="owner/repo", local_path=clone_dir)

    gh = MagicMock()
    gh.fetch_raw_file = AsyncMock(side_effect=AssertionError("API must not be called"))

    async with httpx.AsyncClient() as client:
        result = await enrich_item_descriptions(
            items=[_skill_item()],
            repos={"owner/repo": _repo()},
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert result[0].description == "From local clone"
    assert result[0].name == "foo-local"
    assert gh.fetch_raw_file.await_count == 0


@pytest.mark.asyncio
async def test_enrich_item_descriptions_does_not_api_when_slug_cloned_but_file_missing(
    tmp_path: Path,
):
    """If the slug is in local_store, a local miss means 'file doesn't exist'.

    Trust the clone; don't waste an API call double-checking. The item
    description stays None.
    """
    clone_dir = tmp_path / "owner/repo"
    clone_dir.mkdir(parents=True)
    store = LocalRepoStore(base_dir=tmp_path)
    store.register(slug="owner/repo", local_path=clone_dir)

    gh = MagicMock()
    gh.fetch_raw_file = AsyncMock(side_effect=AssertionError("API must not be called"))

    async with httpx.AsyncClient() as client:
        result = await enrich_item_descriptions(
            items=[_skill_item()],
            repos={"owner/repo": _repo()},
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert result[0].description is None
    assert gh.fetch_raw_file.await_count == 0


@pytest.mark.asyncio
async def test_enrich_item_descriptions_falls_back_to_api_when_slug_unregistered(
    tmp_path: Path,
):
    """When local_store exists but the slug isn't in it, hit the API."""
    store = LocalRepoStore(base_dir=tmp_path)
    # NOT registered: owner/repo

    gh = MagicMock()
    gh.fetch_raw_file = AsyncMock(
        return_value="---\nname: foo-api\ndescription: From API\n---\n"
    )

    async with httpx.AsyncClient() as client:
        result = await enrich_item_descriptions(
            items=[_skill_item()],
            repos={"owner/repo": _repo()},
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert result[0].description == "From API"
    assert gh.fetch_raw_file.await_count >= 1


@pytest.mark.asyncio
async def test_enrich_readme_descriptions_does_not_api_when_slug_cloned_but_missing(
    tmp_path: Path,
):
    """Same contract for README enrichment: cloned slug + local miss = no API."""
    clone_dir = tmp_path / "owner/repo"
    clone_dir.mkdir(parents=True)
    store = LocalRepoStore(base_dir=tmp_path)
    store.register(slug="owner/repo", local_path=clone_dir)

    gh = MagicMock()
    gh.fetch_raw_file = AsyncMock(side_effect=AssertionError("API must not be called"))
    gh.fetch_readme = AsyncMock(side_effect=AssertionError("API must not be called"))

    async with httpx.AsyncClient() as client:
        result = await enrich_readme_descriptions(
            items=[_skill_item()],
            repos={"owner/repo": _repo()},
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert result[0].readme_description is None
    assert gh.fetch_raw_file.await_count == 0


@pytest.mark.asyncio
async def test_enrich_readme_descriptions_prefers_local_store(tmp_path: Path):
    clone_dir = tmp_path / "owner/repo"
    (clone_dir / "skills/foo").mkdir(parents=True)
    (clone_dir / "skills/foo/README.md").write_text(
        "# Title\n\nLocal readme first line.\n",
        encoding="utf-8",
    )
    store = LocalRepoStore(base_dir=tmp_path)
    store.register(slug="owner/repo", local_path=clone_dir)

    gh = MagicMock()
    gh.fetch_raw_file = AsyncMock(side_effect=AssertionError("API must not be called"))
    gh.fetch_readme = AsyncMock(side_effect=AssertionError("API must not be called"))

    async with httpx.AsyncClient() as client:
        result = await enrich_readme_descriptions(
            items=[_skill_item()],
            repos={"owner/repo": _repo()},
            gh=gh,
            client=client,
            checkpoint=_checkpoint(),
            local_store=store,
        )

    assert result[0].readme_description == "Local readme first line."
    assert gh.fetch_raw_file.await_count == 0
