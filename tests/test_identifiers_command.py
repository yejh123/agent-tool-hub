from agent_tool_hub.identify.command import identify
from agent_tool_hub.models import RepoMetadata


def _repo():
    return RepoMetadata(
        full_name="owner/repo",
        name="repo",
        owner="owner",
        description="desc",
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


def test_identifies_commands():
    items = identify(
        _tree([".claude/commands/deploy.md", "commands/lint.md"]),
        _repo(),
        None,
    )
    names = sorted(i["name"] for i in items)
    assert names == ["deploy", "lint"]


def test_excludes_readme_in_commands():
    items = identify(_tree(["commands/README.md", "commands/foo.md"]), _repo(), None)
    names = sorted(i["name"] for i in items)
    assert names == ["foo"]


def test_matches_nested_command():
    """Commands may live under category folders, e.g. commands/deploy/extra.md.

    The name is the leaf filename (sans .md); path_in_repo is the full path.
    """
    items = identify(_tree(["commands/deploy/extra.md"]), _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "extra"
    assert items[0]["path_in_repo"] == "commands/deploy/extra.md"
