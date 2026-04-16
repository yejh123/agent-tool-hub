from agent_tool_hub.identifiers.hook import identify
from agent_tool_hub.models import RepoMetadata


def _repo(**overrides):
    defaults = dict(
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
    defaults.update(overrides)
    return RepoMetadata(**defaults)


def test_matches_on_name():
    items = identify([], _repo(name="my-hooks-collection"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None


def test_matches_on_description():
    items = identify([], _repo(description="A suite of Claude Code hooks"), None)
    assert len(items) == 1


def test_matches_on_topic():
    items = identify([], _repo(topics=["claude-code", "hooks"]), None)
    assert len(items) == 1


def test_no_match_when_absent():
    assert identify([], _repo(name="skills-lib", description="", topics=[]), None) == []


def test_skips_when_subpath_present():
    # Hooks are repo-level only; a deep link invalidates the repo-level claim.
    assert identify([], _repo(name="hooks"), "deep/path") == []
