from agent_tool_hub.identify.skill import identify
from agent_tool_hub.models import RepoMetadata


def _repo(
    full_name: str = "anthropics/skills",
    name: str = "skills",
    owner: str = "anthropics",
    description: str = "Anthropic skills",
    stars: int = 100,
    forks: int = 10,
    license: str = "MIT",
    language: str | None = None,
    topics: list[str] | None = None,
    updated_at: str | None = None,
    created_at: str | None = None,
    html_url: str = "https://github.com/anthropics/skills",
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


def test_identifies_plural_skills_folder():
    tree = _tree(["skills/pdf/SKILL.md", "skills/pdf/helper.py"])
    items = identify(tree, _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "pdf"
    assert items[0]["path_in_repo"] == "skills/pdf"


def test_case_insensitive_match():
    tree = _tree(["skills/weird/skill.md"])
    items = identify(tree, _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "weird"


def test_dedup_by_directory():
    tree = _tree(["skills/pdf/SKILL.md", "skills/pdf/SKILL.md"])
    items = identify(tree, _repo(), None)
    assert len(items) == 1


def test_does_not_match_outside_skills():
    tree = _tree(["tools/foo/SKILL.md", "README.md"])
    assert identify(tree, _repo(), None) == []


def test_subpath_restriction():
    tree = _tree([
        "skills/a/SKILL.md",
        "other/skills/b/SKILL.md",
    ])
    # With subpath, only skills/ branch is scanned
    items = identify(tree, _repo(), "skills")
    names = sorted(i["name"] for i in items)
    assert names == ["a"]


def test_matches_nested_skill_dir():
    """Skills may live under category folders, e.g. skills/research/foo/SKILL.md.

    The name is the leaf directory; the path_in_repo is the full parent dir.
    """
    tree = _tree(["skills/research/tracing-knowledge/SKILL.md"])
    items = identify(tree, _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "tracing-knowledge"
    assert items[0]["path_in_repo"] == "skills/research/tracing-knowledge"


def test_matches_deeply_nested_skill_dir():
    """Arbitrary depth is allowed under skills/."""
    tree = _tree(["skills/a/b/c/d/SKILL.md"])
    items = identify(tree, _repo(), None)
    assert len(items) == 1
    assert items[0]["name"] == "d"
    assert items[0]["path_in_repo"] == "skills/a/b/c/d"


def test_description_falls_back_when_repo_desc_empty():
    tree = _tree(["skills/x/SKILL.md"])
    items = identify(tree, _repo(description=""), None)
    assert items[0]["description"] == "x skill from anthropics/skills"
