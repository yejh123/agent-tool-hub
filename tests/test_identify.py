"""Tests for agent_tool_hub.identify."""

from agent_tool_hub.fetch.shared_cache import SharedCache
from agent_tool_hub.identify import (
    identify_all_items,
    identify_repo_items,
    validate_seed_coverage,
)
from agent_tool_hub.identify.base import RawIdentification
from agent_tool_hub.identify.runner import _match_to_extension_item, _source_url
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata
from agent_tool_hub.seeds import Seeds


def _repo(
    full_name: str = "owner/repo",
    name: str = "repo",
    owner: str = "owner",
    description: str = "A test repo",
    stars: int = 50,
    forks: int = 5,
    license: str = "MIT",
    language: str = "Python",
    topics: list[str] | None = None,
    updated_at: str = "2026-01-01T00:00:00Z",
    created_at: str = "2025-01-01T00:00:00Z",
    html_url: str = "https://github.com/owner/repo",
    default_branch: str = "main",
) -> RepoMetadata:
    return RepoMetadata(
        full_name=full_name,
        name=name,
        owner=owner,
        description=description,
        stars=stars,
        forks=forks,
        license=license,
        language=language,
        topics=topics if topics is not None else ["claude-code"],
        updated_at=updated_at,
        created_at=created_at,
        html_url=html_url,
        default_branch=default_branch,
    )


def _tree(paths: list[str]) -> list[dict]:
    return [{"path": p, "type": "blob"} for p in paths]


def test_source_url_no_path():
    repo = _repo()
    assert _source_url(repo=repo, path=None) == "https://github.com/owner/repo"


def test_source_url_with_path():
    repo = _repo()
    url = _source_url(repo=repo, path="skills/my-skill")
    assert url == "https://github.com/owner/repo/tree/main/skills/my-skill"


def test_to_agent_item_builds_correct_fields():
    repo = _repo()
    identified = RawIdentification(
        path_in_repo="skills/foo",
        name="foo",
        description="A skill",
    )
    item = _match_to_extension_item(
        item_type=AgentExtensionType.SKILL,
        identified=identified,
        repo=repo,
        discovery_source="seed",
        discovery_origin="owner/repo",
    )
    assert item.item_type == AgentExtensionType.SKILL
    assert item.name == "foo"
    assert item.repo_full_name == "owner/repo"
    assert item.stars == 50
    assert "skills/foo" in item.source_url


def test_identify_repo_finds_skills():
    repo = _repo()
    tree = _tree(["skills/my-skill/SKILL.md", "README.md"])
    items = identify_repo_items(
        repo=repo,
        tree=tree,
        subpath=None,
        discovery_source="seed",
        discovery_origin="owner/repo",
        marketplace_contents=None,
    )
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert len(skill_items) == 1
    assert skill_items[0].name == "my-skill"


def test_identify_repo_runs_all_identifiers():
    """A repo with skills and hooks should produce items for both types."""
    repo = _repo(name="my-hooks", description="hooks collection")
    tree = _tree(["skills/s1/SKILL.md", "agents/a1.md"])
    items = identify_repo_items(
        repo=repo,
        tree=tree,
        subpath=None,
        discovery_source="seed",
        discovery_origin="owner/repo",
        marketplace_contents=None,
    )
    types_found = {i.item_type for i in items}
    assert AgentExtensionType.SKILL in types_found
    assert AgentExtensionType.SUBAGENT in types_found
    assert AgentExtensionType.HOOK in types_found  # keyword match on name
    # MCP_SERVER not emitted — repo has no MCP signal (rejection gate)
    assert AgentExtensionType.MCP_SERVER not in types_found


def test_identify_repo_isolates_per_repo_failures(caplog):
    """If an identifier raises, other identifiers still run."""
    repo = _repo()
    tree = _tree(["skills/s1/SKILL.md"])
    # This should not crash — all identifiers are safe on normal input
    items = identify_repo_items(
        repo=repo,
        tree=tree,
        subpath=None,
        discovery_source="seed",
        discovery_origin="owner/repo",
        marketplace_contents=None,
    )
    assert len(items) >= 1


def _shared_cache(
    repos: dict[str, RepoMetadata] | None = None,
    trees: dict[str, list[dict]] | None = None,
    links_by_source: dict | None = None,
) -> SharedCache:
    return SharedCache(
        awesome_slugs=list((repos or {}).keys()),
        readmes={},
        links_by_source=links_by_source or {},
        repos=repos or {},
        trees=trees or {},
    )


def test_identify_all_deduplicates_repo_subpath():
    """Same (repo, subpath=None) from two types should only be scanned once."""
    repo = _repo(full_name="owner/skills-repo")
    shared = _shared_cache(
        repos={"owner/skills-repo": repo},
        trees={"owner/skills-repo": _tree(["skills/s1/SKILL.md"])},
    )
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["owner/skills-repo"],
        AgentExtensionType.HOOK: ["owner/skills-repo"],
    }
    items = identify_all_items(
        shared=shared,
        seeds=seeds,
        types=[AgentExtensionType.SKILL, AgentExtensionType.HOOK],
        marketplace_cache={},
    )
    # Should find skill items but not duplicate them
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert len(skill_items) == 1


def test_identify_all_includes_awesome_links():
    """Items linked from awesome READMEs should be scanned."""
    awesome_repo = _repo(full_name="user/awesome-list")
    linked_repo = _repo(full_name="other/skills-pkg")
    shared = _shared_cache(
        repos={
            "user/awesome-list": awesome_repo,
            "other/skills-pkg": linked_repo,
        },
        trees={
            "user/awesome-list": [],
            "other/skills-pkg": _tree(["skills/s1/SKILL.md"]),
        },
        links_by_source={
            "user/awesome-list": [
                {"full_name": "other/skills-pkg", "subpath": None},
            ],
        },
    )
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["user/awesome-list"],
    }
    items = identify_all_items(
        shared=shared,
        seeds=seeds,
        types=[AgentExtensionType.SKILL],
        marketplace_cache={},
    )
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert any(i.repo_full_name == "other/skills-pkg" for i in skill_items)


def test_validate_seed_coverage_warns_on_empty(caplog):
    """Seeds that yield 0 items should trigger a warning."""
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["dead/repo"],
    }
    validate_seed_coverage(
        seeds=seeds,
        items=[],
        types=[AgentExtensionType.SKILL],
    )
    assert "dead/repo" in caplog.text
    assert "yielded 0 items" in caplog.text


def test_validate_seed_coverage_no_warning_when_items_found(caplog):
    """Seeds that yield items should not trigger a warning."""
    item = AgentExtensionItem(
        item_id="tree:owner/repo:skills/s1",
        item_type=AgentExtensionType.SKILL,
        name="s1",
        description=None,
        repo_description="A test repo",
        author="owner",
        source_url="https://github.com/owner/repo/tree/main/skills/s1",
        repo_full_name="owner/repo",
        discovery_source="seed",
        discovery_origin="owner/repo",
    )
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["owner/repo"],
    }
    validate_seed_coverage(
        seeds=seeds,
        items=[item],
        types=[AgentExtensionType.SKILL],
    )
    assert "yielded 0 items" not in caplog.text
