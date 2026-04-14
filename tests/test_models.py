from agent_tool_hub.models import CatalogOutput, ItemType, ToolItem


def test_item_type_values():
    assert ItemType.SKILL == "skill"
    assert ItemType.HOOK == "hook"
    assert ItemType.COMMAND == "command"
    assert ItemType.SUBAGENT == "subagent"
    assert ItemType.MCP_SERVER == "mcp-server"
    assert ItemType.REPO == "repo"


def test_tool_item_minimal():
    item = ToolItem(
        item_id="test:owner/repo:name",
        item_type=ItemType.SKILL,
        name="test-skill",
        description="A test skill",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
    )
    assert item.name == "test-skill"
    assert item.author == "owner"
    assert item.stars == 0
    assert item.path_in_repo is None
    assert item.quality_score == 0.0


def test_tool_item_with_metadata():
    item = ToolItem(
        item_id="test:owner/repo:name",
        item_type=ItemType.MCP_SERVER,
        name="postgres-mcp",
        description="PostgreSQL MCP server",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        path_in_repo="servers/postgres",
        stars=5000,
        forks=200,
        license="MIT",
    )
    assert item.stars == 5000
    assert item.path_in_repo == "servers/postgres"


def test_catalog_output():
    item = ToolItem(
        item_id="test:owner/repo:name",
        item_type=ItemType.REPO,
        name="test",
        description="test",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
    )
    catalog = CatalogOutput(
        version="2026-04-13",
        total=1,
        item_types=["repo"],
        items=[item],
    )
    data = catalog.model_dump()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["version"] == "2026-04-13"
