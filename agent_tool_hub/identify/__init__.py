"""Phase 2: identify agent extension items from repo trees."""

from agent_tool_hub.identify import (
    command,
    hook,
    mcp_server,
    plugin,
    skill,
    subagent,
)
from agent_tool_hub.identify.base import IdentifiedItem, Identifier, build_item_id
from agent_tool_hub.models import AgentExtensionType

IDENTIFIERS: dict[AgentExtensionType, Identifier] = {
    AgentExtensionType.SKILL: skill.identify,
    AgentExtensionType.SUBAGENT: subagent.identify,
    AgentExtensionType.COMMAND: command.identify,
    AgentExtensionType.HOOK: hook.identify,
    AgentExtensionType.PLUGIN: plugin.identify,
    AgentExtensionType.MCP_SERVER: mcp_server.identify,
}

# Import runner functions after IDENTIFIERS is defined, because runner.py
# imports IDENTIFIERS from this module.
from agent_tool_hub.identify.runner import (  # noqa: E402
    identify_all_items,
    identify_repo_items,
    validate_seed_coverage,
)

__all__ = [
    "IDENTIFIERS",
    "IdentifiedItem",
    "Identifier",
    "build_item_id",
    "command",
    "hook",
    "identify_all_items",
    "identify_repo_items",
    "mcp_server",
    "plugin",
    "skill",
    "subagent",
    "validate_seed_coverage",
]
