from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType


def _make_item(
    name: str,
    repo: str = "owner/repo",
    item_type: AgentExtensionType = AgentExtensionType.SKILL,
    stars: int = 0,
    description: str | None = "desc",
    topics: list[str] | None = None,
) -> AgentExtensionItem:
    return AgentExtensionItem(
        item_id=f"test:{repo}:{name}",
        item_type=item_type,
        name=name,
        description=description,
        repo_description="A test repo",
        author=repo.split("/")[0],
        source_url=f"https://github.com/{repo}",
        repo_full_name=repo,
        stars=stars,
        topics=topics or [],
    )


def test_no_duplicates():
    items = [_make_item("a"), _make_item("b")]
    result = deduplicate(items)
    assert len(result) == 2


def test_within_repo_dedup():
    items = [
        _make_item("my-skill", repo="owner/repo"),
        _make_item("my-skill", repo="owner/repo"),
    ]
    result = deduplicate(items)
    assert len(result) == 1


def test_cross_repo_dedup_keeps_higher_stars():
    items = [
        _make_item("my-skill", repo="fork/repo", stars=10),
        _make_item("my-skill", repo="original/repo", stars=500),
    ]
    result = deduplicate(items)
    assert len(result) == 1
    assert result[0].repo_full_name == "original/repo"


def test_cross_repo_dedup_merges_tags():
    items = [
        _make_item("my-skill", repo="a/repo", stars=100, topics=["topic-a"]),
        _make_item("my-skill", repo="b/repo", stars=10, topics=["topic-b"]),
    ]
    result = deduplicate(items)
    assert len(result) == 1
    assert "topic-a" in result[0].topics
    assert "topic-b" in result[0].topics


def test_normalization_strips_hyphens():
    items = [
        _make_item("my-skill", repo="owner/repo"),
        _make_item("my_skill", repo="owner/repo"),
    ]
    result = deduplicate(items)
    assert len(result) == 1


def test_different_types_not_deduped():
    items = [
        _make_item("test", item_type=AgentExtensionType.SKILL),
        _make_item("test", item_type=AgentExtensionType.HOOK),
    ]
    result = deduplicate(items)
    assert len(result) == 2
