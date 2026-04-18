"""Per-type structural validation.

Runs after enrichment to mark items that lack required metadata.
Invalid items are kept in the catalog with ``validation_errors``
populated (``is_valid`` is a derived property); downstream consumers
decide whether to filter them out.
"""

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.validate import (
    command,
    hook,
    mcp_server,
    plugin,
    skill,
    subagent,
)
from agent_tool_hub.validate.base import ItemValidator
from agent_tool_hub.validate.base import validate_items as _validate_items

_VALIDATORS: dict[AgentExtensionType, ItemValidator] = {
    AgentExtensionType.SKILL: skill.validate,
    AgentExtensionType.SUBAGENT: subagent.validate,
    AgentExtensionType.COMMAND: command.validate,
    AgentExtensionType.PLUGIN: plugin.validate,
    AgentExtensionType.HOOK: hook.validate,
    AgentExtensionType.MCP_SERVER: mcp_server.validate,
}


def validate_items(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]:
    """Entry point — public API preserves the existing signature."""
    return _validate_items(items=items, validators=_VALIDATORS)


__all__ = ["ItemValidator", "validate_items"]
