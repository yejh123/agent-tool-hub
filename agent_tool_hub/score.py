"""5-dimension scoring engine for agent tools."""

import math
from datetime import UTC, datetime

from agent_tool_hub.config import (
    CONTRIBUTOR_SATURATION,
    DESC_QUALITY_MAX_CHARS,
    FOLLOWER_SATURATION,
    MAINTENANCE_CONTRIBUTOR_WEIGHT,
    MAINTENANCE_LICENSE_WEIGHT,
    POPULARITY_FORK_WEIGHT,
    POPULARITY_STAR_WEIGHT,
    RECENCY_DECAY,
    RELEVANCE_DESC_WEIGHT,
    RELEVANCE_TOPIC_WEIGHT,
    RELEVANCE_TYPE_WEIGHT,
    SCORING_WEIGHTS,
    TOPIC_RICHNESS_MAX_COUNT,
    TYPE_RELEVANCE_BONUS,
)
from agent_tool_hub.models import AgentExtensionItem
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


def _popularity(item: AgentExtensionItem, max_stars: int, max_forks: int) -> float:
    """Log-normalized star and fork score."""
    star_score = math.log1p(item.stars) / math.log1p(max_stars) if max_stars > 0 else 0
    fork_score = math.log1p(item.forks) / math.log1p(max_forks) if max_forks > 0 else 0
    return POPULARITY_STAR_WEIGHT * star_score + POPULARITY_FORK_WEIGHT * fork_score


def _recency(item: AgentExtensionItem) -> float:
    """Exponential decay on push age."""
    if not item.updated_at:
        return 0.0
    try:
        pushed = datetime.fromisoformat(item.updated_at.replace("Z", "+00:00"))
        age_days = (datetime.now(tz=UTC) - pushed).days
        return math.exp(-RECENCY_DECAY * max(age_days, 0))
    except (ValueError, TypeError) as exc:
        logger.debug(f"Failed to parse updated_at '{item.updated_at}' for {item.item_id}: {exc}")
        return 0.0


def _relevance(item: AgentExtensionItem) -> float:
    """Item type bonus + description quality + topic richness."""
    type_bonus = TYPE_RELEVANCE_BONUS.get(item.item_type, 0.5)
    desc_quality = min(len(item.description or "") / DESC_QUALITY_MAX_CHARS, 1.0)
    topic_richness = min(len(item.topics) / TOPIC_RICHNESS_MAX_COUNT, 1.0)
    return (
        RELEVANCE_TYPE_WEIGHT * type_bonus
        + RELEVANCE_DESC_WEIGHT * desc_quality
        + RELEVANCE_TOPIC_WEIGHT * topic_richness
    )


def _maintenance(item: AgentExtensionItem) -> float:
    """License and contributors."""
    has_license = 1.0 if item.license else 0.0
    contributor_score = min(
        math.log1p(item.contributors_count) / math.log1p(CONTRIBUTOR_SATURATION), 1.0
    )
    return (
        MAINTENANCE_LICENSE_WEIGHT * has_license
        + MAINTENANCE_CONTRIBUTOR_WEIGHT * contributor_score
    )


def _credibility(item: AgentExtensionItem) -> float:
    """Author follower-based credibility."""
    return min(math.log1p(item.author_followers) / math.log1p(FOLLOWER_SATURATION), 1.0)


def score_items(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]:
    """Score all items across 5 dimensions. Mutates and returns items."""
    if not items:
        return items

    max_stars = max(i.stars for i in items)
    max_forks = max(i.forks for i in items)

    for item in items:
        scores = {
            "popularity": _popularity(item, max_stars=max_stars, max_forks=max_forks),
            "recency": _recency(item),
            "relevance": _relevance(item),
            "maintenance": _maintenance(item),
            "credibility": _credibility(item),
        }
        item.scores = scores
        item.quality_score = round(
            sum(scores[dim] * weight for dim, weight in SCORING_WEIGHTS.items()) * 100,
            1,
        )

    quality_scores = [i.quality_score for i in items]
    logger.debug(
        f"Scoring complete: min={min(quality_scores):.1f}, "
        f"max={max(quality_scores):.1f}, "
        f"mean={sum(quality_scores) / len(quality_scores):.1f}"
    )

    return items
