"""Subagent-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
        errors.append("path_in_repo must end with .md")
    return errors
