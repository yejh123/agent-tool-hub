"""Two-level deduplication for catalog items."""

import re
from collections import defaultdict

from agent_tool_hub.models import AgentExtensionItem
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


def _normalize_name(name: str) -> str:
    """Normalize a name for dedup comparison."""
    name = name.lower()
    name = re.sub(r"[-_]+", "", name)
    name = re.sub(r"\s+", "", name)
    return name


def deduplicate(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]:
    """Two-level dedup: within-repo then cross-repo."""
    # Level 1: Within-repo dedup
    seen_within: dict[tuple[str, str, str], AgentExtensionItem] = {}
    for item in items:
        key = (_normalize_name(item.name), item.item_type, item.repo_full_name)
        existing = seen_within.get(key)
        if existing is None or len(item.description or "") > len(existing.description or ""):
            seen_within[key] = item

    within_repo_removed = len(items) - len(seen_within)
    logger.debug(f"Within-repo dedup removed {within_repo_removed} items")

    # Level 2: Cross-repo dedup
    groups: dict[tuple[str, str], list[AgentExtensionItem]] = defaultdict(list)
    for item in seen_within.values():
        key = (_normalize_name(item.name), item.item_type)
        groups[key].append(item)

    deduplicated_items = []
    for group in groups.values():
        group.sort(key=lambda item: item.stars, reverse=True)
        winner = group[0]
        merged_topics = set(winner.topics)
        for other in group[1:]:
            merged_topics.update(other.topics)
        winner.topics = sorted(merged_topics)
        deduplicated_items.append(winner)

    cross_repo_removed = len(seen_within) - len(deduplicated_items)
    logger.debug(f"Cross-repo dedup removed {cross_repo_removed} items")

    return deduplicated_items
