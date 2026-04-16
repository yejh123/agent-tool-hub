"""Relevance filters — shared by the per-type pipeline."""

from agent_tool_hub.config import (
    BLOCKLISTED_KEYWORDS,
    EXCLUDED_PATH_FRAGMENTS,
    MIN_STARS,
)
from agent_tool_hub.models import AgentExtensionItem, RepoMetadata
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


def _blocklisted_text(text: str) -> bool:
    low = text.lower()
    return any(keyword in low for keyword in BLOCKLISTED_KEYWORDS)


def _is_test_fixture_path(path: str | None) -> bool:
    """Return True if the path lives under a test-fixture directory."""
    if not path:
        return False
    low = f"/{path.lower()}/"
    return any(frag in low for frag in EXCLUDED_PATH_FRAGMENTS)


def filter_repos(repos: list[RepoMetadata]) -> list[RepoMetadata]:
    """Drop repos that are below MIN_STARS or hit the blocklist."""
    kept: list[RepoMetadata] = []
    for repo in repos:
        haystack = f"{repo.name} {repo.description}"
        if _blocklisted_text(haystack):
            logger.debug(f"filter_repos: blocklisted {repo.full_name}")
            continue
        if repo.stars < MIN_STARS:
            logger.debug(
                f"filter_repos: stars={repo.stars} < {MIN_STARS} for {repo.full_name}"
            )
            continue
        kept.append(repo)
    removed = len(repos) - len(kept)
    logger.info(f"filter_repos: {len(repos)} → {len(kept)} ({removed} dropped)")
    return kept


def filter_items(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]:
    """Drop items whose text or containing repo flags the blocklist, or whose
    repo is below MIN_STARS.
    """
    kept: list[AgentExtensionItem] = []
    for item in items:
        haystack = f"{item.name} {item.description} {item.repo_full_name}"
        if _blocklisted_text(haystack):
            logger.debug(f"filter_items: blocklisted {item.item_id}")
            continue
        if item.stars < MIN_STARS:
            logger.debug(
                f"filter_items: stars={item.stars} < {MIN_STARS} for {item.item_id}"
            )
            continue
        if _is_test_fixture_path(item.path_in_repo):
            logger.debug(f"filter_items: test-fixture path {item.path_in_repo}")
            continue
        kept.append(item)
    removed = len(items) - len(kept)
    logger.info(f"filter_items: {len(items)} → {len(kept)} ({removed} dropped)")
    return kept
