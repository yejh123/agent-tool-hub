import pytest
from pydantic import ValidationError

from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    CatalogOutput,
    RepoMetadata,
)


def test_item_type_values():
    assert AgentExtensionType.SKILL == "skill"
    assert AgentExtensionType.SUBAGENT == "subagent"
    assert AgentExtensionType.COMMAND == "command"
    assert AgentExtensionType.PLUGIN == "plugin"
    assert AgentExtensionType.HOOK == "hook"
    assert AgentExtensionType.MCP_SERVER == "mcp_server"


def test_mcp_server_uses_underscore_form():
    values = {member.value for member in AgentExtensionType}
    assert "mcp_server" in values
    # The old hyphenated form must NOT exist — it caused past confusion
    assert "mcp-server" not in values


def test_agent_item_minimum_fields():
    item = AgentExtensionItem(
        item_id="test:owner/repo:skill-name",
        item_type=AgentExtensionType.SKILL,
        name="test-skill",
        description=None,
        repo_description="A test repo",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
    )
    assert item.name == "test-skill"
    assert item.description is None
    assert item.repo_description == "A test repo"
    assert item.author == "owner"
    assert item.stars == 0
    assert item.path_in_repo is None
    assert item.discovery_source == "seed"
    assert item.discovery_origin == ""
    assert item.quality_score == 0.0


def test_agent_item_discovery_override():
    item = AgentExtensionItem(
        item_id="test:owner/repo:x",
        item_type=AgentExtensionType.SKILL,
        name="x",
        description=None,
        repo_description="A repo",
        author="owner",
        source_url="https://github.com/owner/repo/tree/main/skills/x",
        repo_full_name="owner/repo",
        path_in_repo="skills/x",
        discovery_source="awesome_list",
        discovery_origin="hesreallyhim/awesome-claude-code",
    )
    assert item.discovery_source == "awesome_list"
    assert item.discovery_origin == "hesreallyhim/awesome-claude-code"
    assert item.path_in_repo == "skills/x"


def test_repo_metadata_defaults():
    repo = RepoMetadata(
        full_name="anthropics/skills",
        name="skills",
        owner="anthropics",
        description="",
        stars=100,
        forks=10,
        license=None,
        language=None,
        updated_at=None,
        created_at=None,
        html_url="https://github.com/anthropics/skills",
    )
    assert repo.default_branch == "main"
    assert repo.topics == []


def test_catalog_output_requires_item_type():
    with pytest.raises(ValidationError):
        CatalogOutput.model_validate(
            {"generated_on": "2026-04-16", "total": 0, "items": []}
        )


def test_catalog_output_roundtrip():
    item = AgentExtensionItem(
        item_id="test:owner/repo:x",
        item_type=AgentExtensionType.SKILL,
        name="x",
        description=None,
        repo_description="A repo",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
    )
    catalog = CatalogOutput(
        generated_on="2026-04-16",
        item_type=AgentExtensionType.SKILL,
        total=1,
        items=[item],
    )
    data = catalog.model_dump()
    assert data["generated_on"] == "2026-04-16"
    assert data["item_type"] == "skill"
    assert data["total"] == 1
    assert len(data["items"]) == 1
