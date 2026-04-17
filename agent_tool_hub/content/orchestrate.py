"""Shared fetch layer: awesome → links → metadata → trees."""

from dataclasses import dataclass, field
from pathlib import Path

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import DEFAULT_CACHE_TTL_HOURS, DEFAULT_SHARED_CACHE_SUBDIR
from agent_tool_hub.content.fetch_readmes import (
    AwesomeLink,
    extract_links_from_readmes,
    fetch_awesome_readmes,
    save_links,
)
from agent_tool_hub.content.fetch_repos import fetch_repo_metadata
from agent_tool_hub.content.fetch_trees import fetch_repo_trees
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionType, RepoMetadata
from agent_tool_hub.seeds import Seeds, union_awesome_repos
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


@dataclass
class SharedCache:
    """In-memory snapshot of the shared fetch layer."""

    awesome_slugs: list[str] = field(default_factory=list)
    readmes: dict[str, str | None] = field(default_factory=dict)
    links_by_source: dict[str, list[AwesomeLink]] = field(default_factory=dict)
    repos: dict[str, RepoMetadata] = field(default_factory=dict)
    trees: dict[str, list[dict]] = field(default_factory=dict)

    def all_target_slugs(self) -> list[str]:
        """Return the deduplicated universe of repos to process.

        Universe = union of awesome slugs and every link pointed at by
        those READMEs. Used both for metadata and tree fetches.
        """
        seen: set[str] = set()
        out: list[str] = []
        for slug in self.awesome_slugs:
            if slug not in seen:
                seen.add(slug)
                out.append(slug)
        for links in self.links_by_source.values():
            for link in links:
                if link["full_name"] not in seen:
                    seen.add(link["full_name"])
                    out.append(link["full_name"])
        return out


class ContentFetcher:
    """Coordinates the shared fetch layer.

    Runs through awesome READMEs → link extraction → repo metadata →
    trees, persisting partial checkpoints at each step. The same cache
    directory is reused across runs so successive invocations (even for
    different type subsets) piggy-back on prior progress.
    """

    def __init__(
        self,
        *,
        gh: GitHubClient,
        client: httpx.AsyncClient,
        cache_dir: Path,
        ttl_hours: int = DEFAULT_CACHE_TTL_HOURS,
        no_cache: bool = False,
    ):
        self.gh = gh
        self.client = client
        self.checkpoint = PipelineCheckpoint(
            cache_dir=cache_dir / DEFAULT_SHARED_CACHE_SUBDIR,
            ttl_hours=ttl_hours,
        )
        self.checkpoint.cleanup_stale_tmp_files()
        self.no_cache = no_cache

    async def fetch_all(
        self, *, seeds: Seeds, types: list[AgentExtensionType]
    ) -> SharedCache:
        """Run every shared stage and return a populated SharedCache."""
        awesome_slugs = union_awesome_repos(seeds=seeds, types=types)
        logger.info(f"Shared layer: {len(awesome_slugs)} awesome repos across {len(types)} types")

        readmes = await fetch_awesome_readmes(
            slugs=awesome_slugs,
            gh=self.gh,
            client=self.client,
            checkpoint=self.checkpoint,
            no_cache=self.no_cache,
        )

        links_by_source = extract_links_from_readmes(readmes=readmes)
        save_links(links_by_source=links_by_source, checkpoint=self.checkpoint)

        unique_links = {link["full_name"] for links in links_by_source.values() for link in links}
        all_target_slugs = sorted(unique_links | set(awesome_slugs))
        logger.info(
            f"Link extraction: {len(unique_links)} unique link targets "
            f"→ {len(all_target_slugs)} repos to fetch"
        )

        repos = await fetch_repo_metadata(
            slugs=all_target_slugs,
            gh=self.gh,
            client=self.client,
            checkpoint=self.checkpoint,
            no_cache=self.no_cache,
        )

        live_slugs = list(repos.keys())
        trees = await fetch_repo_trees(
            slugs=live_slugs,
            gh=self.gh,
            client=self.client,
            checkpoint=self.checkpoint,
            no_cache=self.no_cache,
        )

        return SharedCache(
            awesome_slugs=awesome_slugs,
            readmes=readmes,
            links_by_source=links_by_source,
            repos=repos,
            trees=trees,
        )
