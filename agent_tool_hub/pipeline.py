"""Top-level pipeline: shared fetch → repo-first identify → per-type postprocess."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE, PipelineConfig
from agent_tool_hub.content import ContentFetcher, SharedCache
from agent_tool_hub.content.enrich import (
    enrich_item_descriptions,
    extract_readme_description,
)
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.filter import filter_items
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.identifiers.plugin import find_marketplace_paths
from agent_tool_hub.identify import identify_all, validate_seed_coverage
from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    CatalogOutput,
    RepoMetadata,
)
from agent_tool_hub.score import score_items
from agent_tool_hub.seeds import Seeds, load_seeds
from agent_tool_hub.utils.logging import get_logger
from agent_tool_hub.validate import validate_items

logger = get_logger(__name__)

_README_FILENAMES = ("README.md", "readme.md", "Readme.md")


async def _fetch_marketplaces(
    shared: SharedCache, gh: GitHubClient, client: httpx.AsyncClient
) -> dict[str, dict[str, str]]:
    """For each repo that contains a ``marketplace.json``, fetch its raw body.

    Returns ``{repo_full_name: {marketplace_path: raw_text}}``.
    """
    jobs: list[tuple[str, str]] = []
    for full_name, tree in shared.trees.items():
        for mkt_path in find_marketplace_paths(tree=tree, subpath=None):
            jobs.append((full_name, mkt_path))

    if not jobs:
        return {}

    logger.info(f"plugin: fetching {len(jobs)} marketplace.json files")

    async def _one(full_name: str, mkt_path: str) -> tuple[str, str, str | None]:
        repo = shared.repos.get(full_name)
        ref = repo.default_branch if repo else "main"
        content = await gh.fetch_raw_file(
            full_name=full_name, path=mkt_path, ref=ref, client=client
        )
        return full_name, mkt_path, content

    marketplace_files: dict[str, dict[str, str]] = {}
    tasks = [_one(f, p) for f, p in jobs]
    for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="marketplace.json"):
        full_name, mkt_path, content = await coro
        if content is None:
            continue
        marketplace_files.setdefault(full_name, {})[mkt_path] = content
    return marketplace_files


async def enrich_repo_metadata(
    items: list[AgentExtensionItem],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Add contributor counts and owner follower counts.

    Dedupes by repo / owner so only one API call per distinct value.
    Uses partial checkpoints so interrupted runs can resume.
    """
    # Deduplicate by repo/owner before fetching to minimise API calls
    repos = sorted({item.repo_full_name for item in items})
    owners = sorted({item.author for item in items})

    contrib_cache = checkpoint.load_partial("contributors")
    follower_cache = checkpoint.load_partial("followers")

    pending_contrib = [r for r in repos if r not in contrib_cache]
    pending_follow = [o for o in owners if o not in follower_cache]

    async def _contrib(slug: str) -> tuple[str, int]:
        count = await gh.fetch_contributors_count(full_name=slug, client=client)
        return slug, count

    async def _follow(login: str) -> tuple[str, int]:
        user = await gh.fetch_user(username=login, client=client)
        return login, (user or {}).get("followers", 0)

    if pending_contrib:
        logger.info(f"enrich: fetching contributors for {len(pending_contrib)} repos")
        for batch_start in range(0, len(pending_contrib), BATCH_SIZE):
            batch = pending_contrib[batch_start : batch_start + BATCH_SIZE]
            for coro in asyncio.as_completed([_contrib(s) for s in batch]):
                slug, count = await coro
                contrib_cache[slug] = count
            checkpoint.save_partial(phase="contributors", partial_data=contrib_cache)
    if pending_follow:
        logger.info(f"enrich: fetching followers for {len(pending_follow)} users")
        for batch_start in range(0, len(pending_follow), BATCH_SIZE):
            batch = pending_follow[batch_start : batch_start + BATCH_SIZE]
            for coro in asyncio.as_completed([_follow(o) for o in batch]):
                login, followers = await coro
                follower_cache[login] = followers
            checkpoint.save_partial(phase="followers", partial_data=follower_cache)

    checkpoint.save(phase="contributors", data=contrib_cache)
    checkpoint.save(phase="followers", data=follower_cache)

    for item in items:
        item.contributors_count = int(contrib_cache.get(item.repo_full_name, 0) or 0)
        item.author_followers = int(follower_cache.get(item.author, 0) or 0)
    return items


async def enrich_readme_descriptions(
    items: list[AgentExtensionItem],
    repos: dict[str, RepoMetadata],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Fetch the README under each item's source path and extract the first line.

    For items with ``path_in_repo``, fetches ``{path_in_repo}/README.md``.
    For repo-level items (no path), fetches the repo root README.
    Dedupes by ``(repo_full_name, path_in_repo)`` so each README is
    fetched at most once.  Uses partial checkpoints for resumption.
    """
    readme_cache: dict[str, str | None] = checkpoint.load_partial("readme_desc")

    # Build unique (repo, path) pairs as cache keys
    seen_keys: dict[str, tuple[str, str | None]] = {}
    for item in items:
        cache_key = f"{item.repo_full_name}:{item.path_in_repo or ''}"
        if cache_key not in seen_keys:
            seen_keys[cache_key] = (item.repo_full_name, item.path_in_repo)

    pending = [
        (key, slug, path) for key, (slug, path) in seen_keys.items() if key not in readme_cache
    ]

    if pending:
        logger.info(f"enrich: fetching {len(pending)} path-level READMEs")

        async def _fetch_one(cache_key: str, slug: str, path: str | None) -> tuple[str, str | None]:
            repo = repos.get(slug)
            ref = repo.default_branch if repo else "main"
            if path:
                for fname in _README_FILENAMES:
                    text = await gh.fetch_raw_file(
                        full_name=slug, path=f"{path}/{fname}", ref=ref, client=client
                    )
                    if text is not None:
                        return cache_key, extract_readme_description(readme_text=text)
                return cache_key, None
            # Repo-level: use the GitHub readme endpoint
            text = await gh.fetch_readme(full_name=slug, client=client)
            if text is None:
                return cache_key, None
            return cache_key, extract_readme_description(readme_text=text)

        for batch_start in range(0, len(pending), BATCH_SIZE):
            batch = pending[batch_start : batch_start + BATCH_SIZE]
            coros = [_fetch_one(k, s, p) for k, s, p in batch]
            for coro in asyncio.as_completed(coros):
                cache_key, desc = await coro
                readme_cache[cache_key] = desc
            checkpoint.save_partial(phase="readme_desc", partial_data=readme_cache)

    updated = 0
    for item in items:
        cache_key = f"{item.repo_full_name}:{item.path_in_repo or ''}"
        desc = readme_cache.get(cache_key)
        if desc:
            item.readme_description = desc
            updated += 1
    logger.info(f"enrich: readme_description set on {updated}/{len(items)} items")
    return items


def _write_catalog(
    item_type: AgentExtensionType, items: list[AgentExtensionItem], output_dir: Path
) -> Path:
    """Write a typed catalog JSON file atomically."""
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).date().isoformat(),
        item_type=item_type,
        total=len(items),
        items=items,
    )
    out_path = output_dir / f"agent-{item_type.value}.json"
    tmp_path = out_path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.rename(out_path)
    logger.info(f"wrote {out_path} ({len(items)} items)")
    return out_path


async def build_types(
    types: list[AgentExtensionType], config: PipelineConfig | None = None
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Build catalogs for every requested type.

    Runs the shared fetch layer once, identifies all items across all
    repos with all 6 identifiers, then fans out to per-type postprocessing.
    """
    if config is None:
        config = PipelineConfig()

    seeds: Seeds = load_seeds(path=config.seeds_path)

    token = resolve_token()
    gh = GitHubClient(token=token)

    async with httpx.AsyncClient() as client:
        # Phase 1: Shared fetch (runs once for all types)
        fetcher = ContentFetcher(gh=gh, client=client, config=config)
        shared = await fetcher.fetch_all(seeds=seeds, types=types)

        # Phase 2: Marketplace files (plugin-specific extra fetch)
        need_marketplace = AgentExtensionType.PLUGIN in types
        marketplace_cache: dict[str, dict[str, str]] = (
            await _fetch_marketplaces(shared=shared, gh=gh, client=client)
            if need_marketplace
            else {}
        )

        # Phase 3: Identification (all 6 identifiers on every repo)
        all_items = identify_all(
            shared=shared, seeds=seeds, types=types, marketplace_cache=marketplace_cache
        )
        validate_seed_coverage(seeds=seeds, items=all_items, types=types)

        # Phase 4: Per-type postprocessing (filter → dedup → enrich → score → write)
        catalogs: dict[AgentExtensionType, list[AgentExtensionItem]] = {}
        for item_type in types:
            type_checkpoint = PipelineCheckpoint(
                cache_dir=config.cache_dir / item_type.value, ttl_hours=config.ttl_hours
            )
            type_checkpoint.cleanup_stale_tmp_files()

            type_items = [i for i in all_items if i.item_type == item_type]
            type_checkpoint.save(phase="01_identified", data=[i.model_dump() for i in type_items])
            logger.info(f"[{item_type.value}] identified {len(type_items)} raw items")

            type_items = filter_items(type_items)
            type_items = deduplicate(type_items)

            if config.enrich_descriptions:
                type_items = await enrich_item_descriptions(
                    items=type_items,
                    repos=shared.repos,
                    gh=gh,
                    client=client,
                    checkpoint=type_checkpoint,
                )

            type_items = await enrich_repo_metadata(
                items=type_items, gh=gh, client=client, checkpoint=type_checkpoint
            )
            type_items = await enrich_readme_descriptions(
                items=type_items,
                repos=shared.repos,
                gh=gh,
                client=client,
                checkpoint=type_checkpoint,
            )

            type_items = validate_items(items=type_items)

            type_items = score_items(type_items)
            type_items.sort(key=lambda i: i.quality_score, reverse=True)
            type_checkpoint.save(phase="05_scored", data=[i.model_dump() for i in type_items])

            _write_catalog(item_type=item_type, items=type_items, output_dir=config.output_dir)
            catalogs[item_type] = type_items

    return catalogs
