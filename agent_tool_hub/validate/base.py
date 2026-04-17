"""Validator type alias and dispatcher for per-type validation."""

from collections.abc import Callable

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

ItemValidator = Callable[[AgentExtensionItem], list[str]]


def validate_items(
    items: list[AgentExtensionItem],
    validators: dict[AgentExtensionType, ItemValidator],
) -> list[AgentExtensionItem]:
    """Run per-type validation on all items. Mutates and returns items.

    Invalid items get ``is_valid=False`` and ``extra={"errors": [...]}``.
    No items are dropped — callers decide what to do with invalid items.
    """
    invalid_count = 0
    for item in items:
        validator = validators.get(item.item_type)
        if validator is None:
            continue
        errors = validator(item)
        if errors:
            item.is_valid = False
            item.validation_errors = {"errors": errors}
            invalid_count += 1
    logger.info(f"validate: {len(items) - invalid_count}/{len(items)} valid")
    return items
