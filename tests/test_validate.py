"""Tests for agent_tool_hub.validate — per-type structural validation rules."""

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.validate import validate_items


def _make_item(
    item_type: AgentExtensionType,
    description: str | None = None,
    path_in_repo: str | None = None,
) -> AgentExtensionItem:
    return AgentExtensionItem(
        item_id=f"test:owner/repo:{path_in_repo or 'root'}",
        item_type=item_type,
        name="test",
        description=description,
        repo_description="A test repo",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        path_in_repo=path_in_repo,
    )


class TestValidateSkill:
    def test_valid_skill(self):
        item = _make_item(
            AgentExtensionType.SKILL,
            description="Does something",
            path_in_repo="skills/my-skill",
        )
        validate_items(items=[item])
        assert item.is_valid is True
        assert item.validation_errors == {}

    def test_missing_path(self):
        item = _make_item(AgentExtensionType.SKILL, description="Has desc")
        validate_items(items=[item])
        assert item.is_valid is False
        assert "missing path_in_repo" in item.validation_errors["errors"]

    def test_missing_description(self):
        item = _make_item(
            AgentExtensionType.SKILL, path_in_repo="skills/x"
        )
        validate_items(items=[item])
        assert item.is_valid is False
        assert any("missing description" in e for e in item.validation_errors["errors"])

    def test_both_missing(self):
        item = _make_item(AgentExtensionType.SKILL)
        validate_items(items=[item])
        assert item.is_valid is False
        assert len(item.validation_errors["errors"]) == 2


class TestValidateSubagent:
    def test_valid_subagent(self):
        item = _make_item(
            AgentExtensionType.SUBAGENT, path_in_repo="agents/helper.md"
        )
        validate_items(items=[item])
        assert item.is_valid is True

    def test_non_md_path(self):
        item = _make_item(
            AgentExtensionType.SUBAGENT, path_in_repo="agents/helper"
        )
        validate_items(items=[item])
        assert item.is_valid is False
        assert "must end with .md" in item.validation_errors["errors"][0]

    def test_missing_path(self):
        item = _make_item(AgentExtensionType.SUBAGENT)
        validate_items(items=[item])
        assert item.is_valid is False


class TestValidateCommand:
    def test_valid_command(self):
        item = _make_item(
            AgentExtensionType.COMMAND, path_in_repo="commands/deploy.md"
        )
        validate_items(items=[item])
        assert item.is_valid is True

    def test_non_md_path(self):
        item = _make_item(
            AgentExtensionType.COMMAND, path_in_repo="commands/deploy"
        )
        validate_items(items=[item])
        assert item.is_valid is False


class TestValidatePlugin:
    def test_valid_plugin(self):
        item = _make_item(
            AgentExtensionType.PLUGIN, description="Auth plugin"
        )
        validate_items(items=[item])
        assert item.is_valid is True

    def test_missing_description(self):
        item = _make_item(AgentExtensionType.PLUGIN)
        validate_items(items=[item])
        assert item.is_valid is False
        assert any("plugin.json" in e for e in item.validation_errors["errors"])


class TestValidateHook:
    def test_valid_hook(self):
        item = _make_item(
            AgentExtensionType.HOOK, description="Hooks for PreToolUse events"
        )
        validate_items(items=[item])
        assert item.is_valid is True

    def test_missing_description(self):
        item = _make_item(AgentExtensionType.HOOK)
        validate_items(items=[item])
        assert item.is_valid is False
        assert any("hooks.json" in e for e in item.validation_errors["errors"])


class TestValidateMcpServer:
    def test_valid_mcp_server(self):
        item = _make_item(
            AgentExtensionType.MCP_SERVER, description="A server"
        )
        validate_items(items=[item])
        assert item.is_valid is True

    def test_missing_description(self):
        item = _make_item(AgentExtensionType.MCP_SERVER)
        validate_items(items=[item])
        assert item.is_valid is False
        assert any("package.json" in e for e in item.validation_errors["errors"])


class TestValidateItems:
    def test_mixed_valid_and_invalid(self):
        valid = _make_item(
            AgentExtensionType.SKILL,
            description="Good",
            path_in_repo="skills/x",
        )
        invalid = _make_item(AgentExtensionType.SKILL)
        result = validate_items(items=[valid, invalid])
        assert len(result) == 2
        assert result[0].is_valid is True
        assert result[1].is_valid is False

    def test_empty_list(self):
        result = validate_items(items=[])
        assert result == []
