"""Per-type structural validation rules.

Runs after enrichment to mark items that lack required metadata.
Invalid items are kept in the catalog with ``is_valid=False`` and
error details in ``extra["errors"]`` — downstream consumers decide
whether to filter them out.
"""

from collections.abc import Callable

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

ItemValidator = Callable[[AgentExtensionItem], list[str]]


def _validate_skill(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo:
        errors.append("missing path_in_repo")
    if not item.description:
        errors.append("missing description (no SKILL.md frontmatter)")
    return errors


def _validate_subagent(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
        errors.append("path_in_repo must end with .md")
    return errors


def _validate_command(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
        errors.append("path_in_repo must end with .md")
    return errors


def _validate_plugin(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no plugin.json metadata)")
    return errors


def _validate_hook(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no hooks.json or unrecognised event types)")
    return errors


def _validate_mcp_server(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no package.json/pyproject.toml)")
    return errors


_VALIDATORS: dict[AgentExtensionType, ItemValidator] = {
    AgentExtensionType.SKILL: _validate_skill,
    AgentExtensionType.SUBAGENT: _validate_subagent,
    AgentExtensionType.COMMAND: _validate_command,
    AgentExtensionType.PLUGIN: _validate_plugin,
    AgentExtensionType.HOOK: _validate_hook,
    AgentExtensionType.MCP_SERVER: _validate_mcp_server,
}


def validate_items(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]:
    """Run per-type validation on all items. Mutates and returns items.

    Invalid items get ``is_valid=False`` and ``extra={"errors": [...]}``.
    No items are dropped — callers decide what to do with invalid items.
    """
    invalid_count = 0
    for item in items:
        validator = _VALIDATORS.get(item.item_type)
        if validator is None:
            continue
        errors = validator(item)
        if errors:
            item.is_valid = False
            item.extra = {"errors": errors}
            invalid_count += 1
    logger.info(f"validate: {len(items) - invalid_count}/{len(items)} valid")
    return items
