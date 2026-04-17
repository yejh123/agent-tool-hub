"""Skill-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo:
        errors.append("missing path_in_repo")
    if not item.description:
        errors.append("missing description (no SKILL.md frontmatter)")
    return errors
