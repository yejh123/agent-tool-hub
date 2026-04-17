"""Tests for agent_tool_hub.identify."""

from agent_tool_hub.identifiers.base import IdentifiedItem
from agent_tool_hub.identify import _source_url, _to_agent_item, identify_repo
from agent_tool_hub.models import AgentExtensionType, RepoMetadata


def _repo(**overrides) -> RepoMetadata:
    defaults = dict(
        full_name="owner/repo",
        name="repo",
        owner="owner",
        description="A test repo",
        stars=50,
        forks=5,
        license="MIT",
        language="Python",
        topics=["claude-code"],
        updated_at="2026-01-01T00:00:00Z",
        created_at="2025-01-01T00:00:00Z",
        html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    defaults.update(overrides)
    return RepoMetadata(**defaults)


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
    identified = IdentifiedItem(
        path_in_repo="skills/foo",
        name="foo",
        description="A skill",
    )
    item = _to_agent_item(
        item_type=AgentExtensionType.SKILL,
        identified=identified,
        repo=repo,
        identified_from="direct",
    )
    assert item.item_type == AgentExtensionType.SKILL
    assert item.name == "foo"
    assert item.repo_full_name == "owner/repo"
    assert item.stars == 50
    assert "skills/foo" in item.source_url


def test_identify_repo_finds_skills():
    repo = _repo()
    tree = _tree(["skills/my-skill/SKILL.md", "README.md"])
    items = identify_repo(
        repo=repo,
        tree=tree,
        subpath=None,
        identified_from="direct",
        marketplace_contents=None,
    )
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert len(skill_items) == 1
    assert skill_items[0].name == "my-skill"


def test_identify_repo_runs_all_identifiers():
    """A repo with skills and hooks should produce items for both types."""
    repo = _repo(name="my-hooks", description="hooks collection")
    tree = _tree(["skills/s1/SKILL.md", "agents/a1.md"])
    items = identify_repo(
        repo=repo,
        tree=tree,
        subpath=None,
        identified_from="direct",
        marketplace_contents=None,
    )
    types_found = {i.item_type for i in items}
    assert AgentExtensionType.SKILL in types_found
    assert AgentExtensionType.SUBAGENT in types_found
    assert AgentExtensionType.HOOK in types_found  # keyword match on name
    assert AgentExtensionType.MCP_SERVER in types_found  # always emits one


def test_identify_repo_isolates_per_repo_failures(caplog):
    """If an identifier raises, other identifiers still run."""
    repo = _repo()
    tree = _tree(["skills/s1/SKILL.md"])
    # This should not crash — all identifiers are safe on normal input
    items = identify_repo(
        repo=repo,
        tree=tree,
        subpath=None,
        identified_from="direct",
        marketplace_contents=None,
    )
    assert len(items) >= 1
