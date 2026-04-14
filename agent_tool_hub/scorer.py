"""5-dimension scoring engine for agent tools."""

import math
from datetime import UTC, datetime

from agent_tool_hub.config import SCORING_WEIGHTS, TYPE_RELEVANCE_BONUS
from agent_tool_hub.models import ToolItem
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)

RECENCY_DECAY = 0.005  # 50% score at ~139 days (ln(2) / 0.005)


def _popularity(item: ToolItem, max_stars: int, max_forks: int) -> float:
    """Log-normalized star and fork score."""
    star_score = math.log1p(item.stars) / math.log1p(max_stars) if max_stars > 0 else 0
    fork_score = math.log1p(item.forks) / math.log1p(max_forks) if max_forks > 0 else 0
    return 0.6 * star_score + 0.4 * fork_score


def _recency(item: ToolItem) -> float:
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


def _relevance(item: ToolItem) -> float:
    """Item type bonus + description quality + topic richness."""
    type_bonus = TYPE_RELEVANCE_BONUS.get(item.item_type.value, 0.5)
    desc_quality = min(len(item.description) / 200, 1.0)  # 200 chars = full description score
    topic_richness = min(len(item.topics) / 5, 1.0)  # 5 topics = rich topic coverage
    return 0.5 * type_bonus + 0.3 * desc_quality + 0.2 * topic_richness


def _maintenance(item: ToolItem) -> float:
    """License and contributors."""
    has_license = 1.0 if item.license else 0.0
    # 20 = contributor saturation point
    contributor_score = min(math.log1p(item.contributors_count) / math.log1p(20), 1.0)
    return 0.5 * has_license + 0.5 * contributor_score


def _credibility(item: ToolItem) -> float:
    """Author follower-based credibility."""
    # 10000 = follower saturation point
    return min(math.log1p(item.author_followers) / math.log1p(10000), 1.0)


def score_items(items: list[ToolItem]) -> list[ToolItem]:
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
