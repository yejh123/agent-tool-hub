"""Relevance filter for search results."""

from agent_tool_hub.config import BLOCKLISTED_KEYWORDS, MIN_STARS
from agent_tool_hub.discovery import is_awesome_repo
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


def _is_blocklisted(repo: dict) -> bool:
    """Check if repo name or description contains a blocklisted keyword."""
    name = repo.get("name", "").lower()
    description = (repo.get("description") or "").lower()
    searchable = f"{name} {description}"
    return any(keyword in searchable for keyword in BLOCKLISTED_KEYWORDS)


def filter_repos(repos: list[dict]) -> list[dict]:
    """Remove irrelevant repos by blocklist and star threshold.

    Awesome repos are never filtered — they are container repos
    whose contents are parsed in a later pipeline phase.
    """
    kept: list[dict] = []
    for repo in repos:
        full_name = repo.get("full_name", "?")
        if is_awesome_repo(repo.get("name", "")):
            kept.append(repo)
            continue
        if _is_blocklisted(repo):
            logger.debug(f"Filtered (blocklisted): {full_name}")
            continue
        stars = repo.get("stars", 0)
        if stars < MIN_STARS:
            logger.debug(f"Filtered (stars={stars} < {MIN_STARS}): {full_name}")
            continue
        kept.append(repo)

    removed = len(repos) - len(kept)
    logger.info(f"Relevance filter: {len(repos)} → {len(kept)} repos ({removed} removed)")
    return kept
