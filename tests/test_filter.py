"""Tests for ``agent_tool_hub.filter``."""

from agent_tool_hub.filter import filter_items
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType


def _item(
    item_id: str = "test:acme/widget:foo",
    item_type: AgentExtensionType = AgentExtensionType.PLUGIN,
    name: str = "foo",
    description: str | None = "a plugin",
    repo_description: str = "A test repo",
    author: str = "acme",
    source_url: str = "https://github.com/acme/widget/tree/main/foo",
    repo_full_name: str = "acme/widget",
    path_in_repo: str | None = "foo",
    discovery_source: str = "seed",
    discovery_origin: str = "acme/widget",
    stars: int = 50,
    forks: int = 5,
    license: str = "MIT",
    language: str = "Python",
    updated_at: str = "2026-04-01T00:00:00Z",
    created_at: str = "2024-01-01T00:00:00Z",
    topics: list[str] | None = None,
) -> AgentExtensionItem:
    return AgentExtensionItem(
        item_id=item_id,
        item_type=item_type,
        name=name,
        description=description,
        repo_description=repo_description,
        author=author,
        source_url=source_url,
        repo_full_name=repo_full_name,
        path_in_repo=path_in_repo,
        discovery_source=discovery_source,
        discovery_origin=discovery_origin,
        stars=stars,
        forks=forks,
        license=license,
        language=language,
        updated_at=updated_at,
        created_at=created_at,
        topics=topics if topics is not None else [],
    )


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
