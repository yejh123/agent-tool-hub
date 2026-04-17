"""Per-type rule-based identifiers for the agent-tool-hub pipeline."""

from agent_tool_hub.identifiers import (
    command,
    hook,
    mcp_server,
    plugin,
    skill,
    subagent,
)
from agent_tool_hub.identifiers.base import IdentifiedItem, Identifier
from agent_tool_hub.models import AgentExtensionType

IDENTIFIERS: dict[AgentExtensionType, Identifier] = {
    AgentExtensionType.SKILL: skill.identify,
    AgentExtensionType.SUBAGENT: subagent.identify,
    AgentExtensionType.COMMAND: command.identify,
    AgentExtensionType.HOOK: hook.identify,
    AgentExtensionType.PLUGIN: plugin.identify,
    AgentExtensionType.MCP_SERVER: mcp_server.identify,
}

__all__ = [
    "IDENTIFIERS",
    "IdentifiedItem",
    "Identifier",
    "command",
    "hook",
    "mcp_server",
    "plugin",
    "skill",
    "subagent",
]
