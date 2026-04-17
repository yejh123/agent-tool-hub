from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.score import score_items


def _make_item(
    item_id: str = "test:owner/repo:name",
    item_type: AgentExtensionType = AgentExtensionType.SKILL,
    name: str = "test",
    description: str | None = "A well-described test tool for agent automation",
    stars: int = 100,
    forks: int = 10,
    updated_at: str | None = "2026-04-12T00:00:00Z",
    license: str | None = "MIT",
    author_followers: int = 0,
) -> AgentExtensionItem:
    """Create a ToolItem with sensible defaults for scorer tests."""
    return AgentExtensionItem(
        item_id=item_id,
        item_type=item_type,
        name=name,
        description=description,
        repo_description="A test repo",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        stars=stars,
        forks=forks,
        updated_at=updated_at,
        license=license,
        author_followers=author_followers,
    )


def test_score_items_populates_quality_score():
    items = [_make_item()]
    scored = score_items(items)
    assert scored[0].quality_score > 0
    assert scored[0].quality_score <= 100


def test_score_items_populates_dimension_scores():
    items = [_make_item()]
    scored = score_items(items)
    assert "popularity" in scored[0].scores
    assert "recency" in scored[0].scores
    assert "relevance" in scored[0].scores
    assert "maintenance" in scored[0].scores
    assert "credibility" in scored[0].scores


def test_higher_stars_higher_popularity():
    low = _make_item(stars=10, item_id="test:a/a:a")
    high = _make_item(stars=10000, item_id="test:b/b:b")
    scored = score_items([low, high])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:b/b:b"].scores["popularity"] > by_id["test:a/a:a"].scores["popularity"]


def test_recent_pushes_score_higher():
    old = _make_item(updated_at="2024-01-01T00:00:00Z", item_id="test:a/a:a")
    new = _make_item(updated_at="2026-04-12T00:00:00Z", item_id="test:b/b:b")
    scored = score_items([old, new])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:b/b:b"].scores["recency"] > by_id["test:a/a:a"].scores["recency"]


def test_higher_followers_higher_credibility():
    low = _make_item(author_followers=5, item_id="test:a/a:a")
    high = _make_item(author_followers=5000, item_id="test:b/b:b")
    scored = score_items([low, high])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:b/b:b"].scores["credibility"] > by_id["test:a/a:a"].scores["credibility"]


def test_skill_type_scores_higher_relevance_than_hook():
    skill = _make_item(item_type=AgentExtensionType.SKILL, item_id="test:a/a:a")
    hook = _make_item(item_type=AgentExtensionType.HOOK, item_id="test:b/b:b")
    scored = score_items([skill, hook])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:a/a:a"].scores["relevance"] > by_id["test:b/b:b"].scores["relevance"]


def test_no_updated_at_gets_zero_recency():
    item = _make_item(updated_at=None)
    scored = score_items([item])
    assert scored[0].scores["recency"] == 0.0
