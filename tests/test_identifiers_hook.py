import re

from agent_tool_hub.config import HOOK_MANIFEST_RE
from agent_tool_hub.identifiers.hook import identify
from agent_tool_hub.models import RepoMetadata


def _repo(
    full_name: str = "owner/repo",
    name: str = "repo",
    owner: str = "owner",
    description: str = "",
    stars: int = 10,
    forks: int = 1,
    license: str | None = None,
    language: str | None = None,
    topics: list[str] | None = None,
    updated_at: str | None = None,
    created_at: str | None = None,
    html_url: str = "https://github.com/owner/repo",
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
        topics=topics if topics is not None else [],
        updated_at=updated_at,
        created_at=created_at,
        html_url=html_url,
    )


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


def test_skips_when_subpath_present_no_tree_match():
    # No tree match + subpath present → no keyword fallback
    assert identify([], _repo(name="hooks"), "deep/path") == []


def test_hook_manifest_regex_matches_root():
    assert re.match(HOOK_MANIFEST_RE, "hooks/hooks.json", re.IGNORECASE)


def test_hook_manifest_regex_matches_nested():
    assert re.match(HOOK_MANIFEST_RE, "plugins/my-plugin/hooks/hooks.json", re.IGNORECASE)


def test_hook_manifest_regex_matches_singular():
    assert re.match(HOOK_MANIFEST_RE, "hook/hooks.json", re.IGNORECASE)


def test_hook_manifest_regex_rejects_non_hook():
    assert not re.match(HOOK_MANIFEST_RE, "src/hooks.json", re.IGNORECASE)


def _tree(paths: list[str]) -> list[dict]:
    return [{"path": p, "type": "blob"} for p in paths]


def test_tree_scan_finds_hooks_json():
    tree = _tree(["README.md", "hooks/hooks.json", "src/main.py"])
    items = identify(tree, _repo(name="generic-repo"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "hooks"


def test_tree_scan_finds_nested_hooks():
    tree = _tree(["plugins/a/hooks/hooks.json", "plugins/b/hooks/hooks.json"])
    items = identify(tree, _repo(name="generic-repo"), None)
    assert len(items) == 2
    paths = {i["path_in_repo"] for i in items}
    assert paths == {"plugins/a/hooks", "plugins/b/hooks"}


def test_tree_scan_respects_subpath():
    tree = _tree(["a/hooks/hooks.json", "b/hooks/hooks.json"])
    items = identify(tree, _repo(name="generic-repo"), "a")
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "a/hooks"


def test_tree_scan_suppresses_keyword_item():
    """If tree scan finds items, keyword-based repo-level item is suppressed."""
    tree = _tree(["hooks/hooks.json"])
    items = identify(tree, _repo(name="my-hooks-collection"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "hooks"


def test_keyword_fallback_when_no_tree_match():
    """Keyword detection still works when no hooks/hooks.json in tree."""
    tree = _tree(["src/main.py"])
    items = identify(tree, _repo(name="my-hooks-collection"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None
