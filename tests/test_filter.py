"""Tests for ``agent_tool_hub.filter``."""

from datetime import UTC, datetime

from agent_tool_hub.filter import filter_items, filter_repos
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata


def _repo(**overrides) -> RepoMetadata:
    base = {
        "full_name": "acme/widget",
        "owner": "acme",
        "name": "widget",
        "description": "A small widget",
        "html_url": "https://github.com/acme/widget",
        "stars": 50,
        "forks": 5,
        "license": "MIT",
        "language": "Python",
        "topics": [],
        "updated_at": datetime.now(tz=UTC).isoformat(),
        "created_at": "2024-01-01T00:00:00+00:00",
        "default_branch": "main",
    }
    base.update(overrides)
    return RepoMetadata(**base)


def _item(**overrides) -> AgentExtensionItem:
    repo = _repo()
    base = {
        "item_id": "test:acme/widget:foo",
        "item_type": AgentExtensionType.PLUGIN,
        "name": "foo",
        "description": "a plugin",
        "author": "acme",
        "source_url": "https://github.com/acme/widget/tree/main/foo",
        "repo_full_name": repo.full_name,
        "path_in_repo": "foo",
        "identified_from": "direct",
        "stars": repo.stars,
        "forks": repo.forks,
        "license": repo.license,
        "language": repo.language,
        "updated_at": repo.updated_at,
        "created_at": repo.created_at,
        "topics": [],
    }
    base.update(overrides)
    return AgentExtensionItem(**base)


def test_filter_repos_drops_below_min_stars():
    repos = [_repo(full_name="a/low", stars=1), _repo(full_name="b/high", stars=10)]
    kept = filter_repos(repos)
    assert [r.full_name for r in kept] == ["b/high"]


def test_filter_repos_drops_blocklisted_description():
    repos = [_repo(description="dictatorship and whatnot"), _repo(full_name="b/ok")]
    kept = filter_repos(repos)
    assert [r.full_name for r in kept] == ["b/ok"]


def test_filter_items_drops_test_fixture_paths():
    keep_item = _item(path_in_repo="plugins/real-plugin")
    fixture = _item(
        item_id="t:1",
        path_in_repo="tests/fixtures/invalid-command-path",
    )
    invalid_dir = _item(
        item_id="t:2", path_in_repo="tests/invalid/plugins/missing-fields"
    )
    double_underscore = _item(
        item_id="t:3", path_in_repo="__tests__/sample-plugin"
    )
    kept = filter_items([keep_item, fixture, invalid_dir, double_underscore])
    assert [i.item_id for i in kept] == [keep_item.item_id]


def test_filter_items_keeps_non_fixture_paths_with_tests_in_name():
    # Path starts with "contests/" which contains "tests" but not as a dir
    ok_item = _item(path_in_repo="contests/alpha/plugin")
    assert filter_items([ok_item]) == [ok_item]


def test_filter_items_leaves_path_in_repo_none_untouched():
    repo_level = _item(item_id="r:1", path_in_repo=None)
    assert filter_items([repo_level]) == [repo_level]
