import json

from agent_tool_hub.identifiers.plugin import (
    find_manifest_directories,
    find_marketplace_paths,
    identify,
    identify_with_marketplace,
)
from agent_tool_hub.models import RepoMetadata


def _repo(
    full_name: str = "owner/plugin-repo",
    name: str = "plugin-repo",
    owner: str = "owner",
    description: str = "Some plugin",
    stars: int = 50,
    forks: int = 5,
    license: str = "MIT",
    language: str | None = None,
    topics: list[str] | None = None,
    updated_at: str | None = None,
    created_at: str | None = None,
    html_url: str = "https://github.com/owner/plugin-repo",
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


def _tree(paths):
    return [{"path": p, "type": "blob"} for p in paths]


def test_path_a_directory_manifest():
    tree = _tree([
        "plugins/coding-tutor/.claude-plugin/plugin.json",
        "plugins/coding-tutor/SKILL.md",
    ])
    items = identify(tree, _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "coding-tutor"
    assert items[0]["path_in_repo"] == "plugins/coding-tutor"


def test_path_a_repo_root_manifest():
    tree = _tree([".claude-plugin/plugin.json", "README.md"])
    items = identify(tree, _repo(), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None


def test_find_marketplace_paths():
    tree = _tree([".claude-plugin/marketplace.json"])
    paths = find_marketplace_paths(tree=tree, subpath=None)
    assert paths == [".claude-plugin/marketplace.json"]


def test_path_b_marketplace_expansion():
    mkt = json.dumps({
        "plugins": [
            {"name": "compound-eng", "source": "./plugins/compound-engineering"},
            {"name": "coding-tutor", "source": "./plugins/coding-tutor"},
            # External source should be skipped
            {"name": "remote", "source": {"source": "github", "repo": "x/y"}},
        ]
    })
    tree = _tree([".claude-plugin/marketplace.json"])
    items = identify_with_marketplace(
        tree=tree,
        repo=_repo(),
        subpath=None,
        marketplace_contents={".claude-plugin/marketplace.json": mkt},
    )
    names = sorted(i["name"] for i in items)
    assert names == ["coding-tutor", "compound-eng"]
    paths = sorted(i["path_in_repo"] for i in items)
    assert paths == ["plugins/coding-tutor", "plugins/compound-engineering"]


def test_path_c_fallback_by_name():
    tree = _tree(["README.md", "src/main.py"])
    items = identify(tree, _repo(name="awesome-plugin"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None
    assert items[0]["name"] == "awesome-plugin"


def test_path_c_fallback_only_when_no_other_hit():
    # Manifest present — should NOT fall back
    tree = _tree([".claude-plugin/plugin.json"])
    items = identify(tree, _repo(name="awesome-plugin"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None  # from manifest at root


def test_no_result_when_no_signals():
    tree = _tree(["README.md", "src/main.py"])
    items = identify(tree, _repo(name="random-thing", topics=[]), None)
    assert items == []


def test_find_manifest_directories_subpath_filter():
    tree = _tree([
        "plugins/a/.claude-plugin/plugin.json",
        "other/.claude-plugin/plugin.json",
    ])
    dirs = find_manifest_directories(tree=tree, subpath="plugins")
    assert dirs == ["plugins/a"]
