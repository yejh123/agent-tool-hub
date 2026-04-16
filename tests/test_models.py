from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, CatalogOutput


def test_item_type_values():
    assert AgentExtensionType.SKILL == "skill"
    assert AgentExtensionType.HOOK == "hook"
    assert AgentExtensionType.COMMAND == "command"
    assert AgentExtensionType.SUBAGENT == "subagent"
    assert AgentExtensionType.REPO == "repo"


def test_item_type_has_no_mcp_server():
    values = {member.value for member in AgentExtensionType}
    assert "mcp-server" not in values


def test_tool_item_minimal():
    item = AgentExtensionItem(
        item_id="test:owner/repo:name",
        item_type=AgentExtensionType.SKILL,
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
    assert item.created_at is None


def test_tool_item_with_metadata():
    item = AgentExtensionItem(
        item_id="test:owner/repo:name",
        item_type=AgentExtensionType.REPO,
        name="postgres-mcp",
        description="PostgreSQL MCP server",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        path_in_repo="servers/postgres",
        stars=5000,
        forks=200,
        license="MIT",
        created_at="2025-01-01T00:00:00Z",
    )
    assert item.stars == 5000
    assert item.path_in_repo == "servers/postgres"
    assert item.created_at == "2025-01-01T00:00:00Z"


def test_catalog_output():
    item = AgentExtensionItem(
        item_id="test:owner/repo:name",
        item_type=AgentExtensionType.REPO,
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
