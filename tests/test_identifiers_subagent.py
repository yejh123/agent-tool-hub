from agent_tool_hub.identifiers.subagent import identify
from agent_tool_hub.models import RepoMetadata


def _repo():
    return RepoMetadata(
        full_name="owner/repo",
        name="repo",
        owner="owner",
        description="",
        stars=10,
        forks=1,
        license=None,
        language=None,
        topics=[],
        updated_at=None,
        created_at=None,
        html_url="https://github.com/owner/repo",
    )


def _tree(paths):
    return [{"path": p, "type": "blob"} for p in paths]


def test_identifies_single_agent():
    items = identify(_tree(["agents/code-reviewer.md"]), _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "code-reviewer"
    assert items[0]["path_in_repo"] == "agents/code-reviewer.md"


def test_excludes_meta_files():
    items = identify(
        _tree([
            "agents/planner.md",
            "agents/README.md",
            "agents/AGENTS.md",
            "agents/LICENSE.md",
        ]),
        _repo(),
        None,
    )
    names = sorted(i["name"] for i in items)
    assert names == ["planner"]


def test_matches_nested_claude_agents_dir():
    items = identify(
        _tree([".claude/agents/foo.md"]),
        _repo(),
        None,
    )
    assert len(items) == 1
    assert items[0]["name"] == "foo"


def test_ignores_non_agent_md():
    items = identify(_tree(["docs/foo.md", "agents/"]), _repo(), None)
    assert items == []
