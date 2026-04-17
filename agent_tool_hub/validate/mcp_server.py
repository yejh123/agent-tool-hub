"""MCP-server-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no package.json/pyproject.toml)")
    return errors
