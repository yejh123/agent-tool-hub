"""Top-level pipeline: shared fetch → per-type build → write catalogs."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import (
    BATCH_SIZE,
    DEFAULT_CACHE_DIR,
    DEFAULT_CACHE_TTL_HOURS,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEEDS_PATH,
)
from agent_tool_hub.content import ContentFetcher, SharedCache
from agent_tool_hub.content.frontmatter import enrich_item_descriptions
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.filter import filter_items
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.identifiers import IDENTIFIERS
from agent_tool_hub.identifiers.base import IdentifiedItem, build_item_id
from agent_tool_hub.identifiers.plugin import (
    find_marketplace_paths,
    identify_with_marketplace,
)
from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    CatalogOutput,
    RepoMetadata,
)
from agent_tool_hub.scorer import score_items
from agent_tool_hub.seeds import Seeds, load_seeds
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


def _iter_repo_contexts(
    *,
    seeds_for_type: list[str],
    shared: SharedCache,
) -> list[tuple[RepoMetadata, str | None, str]]:
    """Yield ``(repo, subpath, identified_from)`` triples for one type.

    Direct seeds become ``(repo, None, 'direct')``. Links extracted from
    awesome READMEs become ``(repo, subpath, awesome_slug)``.
    """
    out: list[tuple[RepoMetadata, str | None, str]] = []
    seen_keys: set[tuple[str, str | None]] = set()

    # Direct seeds — repo-level
    for slug in seeds_for_type:
        repo = shared.repos.get(slug)
        if repo is None:
            continue
        key = (slug, None)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        out.append((repo, None, "direct"))

    # Links from awesome READMEs (only for this type's seeds)
    for awesome_slug in seeds_for_type:
        for link in shared.links_by_source.get(awesome_slug, []):
            target = link["full_name"]
            subpath = link["subpath"]
            repo = shared.repos.get(target)
            if repo is None:
                continue
            key = (target, subpath)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            out.append((repo, subpath, awesome_slug))
    return out


def _source_url(*, repo: RepoMetadata, path: str | None) -> str:
    if not path:
        return repo.html_url
    return f"{repo.html_url}/tree/{repo.default_branch}/{path}"


def _to_agent_item(
    *,
    item_type: AgentExtensionType,
    identified: IdentifiedItem,
    repo: RepoMetadata,
    identified_from: str,
) -> AgentExtensionItem:
    path = identified["path_in_repo"]
    slug = path or identified["name"]
    return AgentExtensionItem(
        item_id=build_item_id(source="tree", repo_full_name=repo.full_name, slug=slug),
        item_type=item_type,
        name=identified["name"],
        description=identified["description"],
        author=repo.owner,
        source_url=_source_url(repo=repo, path=path),
        repo_full_name=repo.full_name,
        path_in_repo=path,
        identified_from=identified_from,
        stars=repo.stars,
        forks=repo.forks,
        license=repo.license,
        language=repo.language,
        updated_at=repo.updated_at,
        created_at=repo.created_at,
        topics=list(repo.topics),
    )


async def _fetch_marketplaces(
    *,
    shared: SharedCache,
    gh: GitHubClient,
    client: httpx.AsyncClient,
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

    results: dict[str, dict[str, str]] = {}
    tasks = [_one(f, p) for f, p in jobs]
    for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="marketplace.json"):
        full_name, mkt_path, content = await coro
        if content is None:
            continue
        results.setdefault(full_name, {})[mkt_path] = content
    return results


def _identify_for_type(
    *,
    item_type: AgentExtensionType,
    seeds_for_type: list[str],
    shared: SharedCache,
    marketplace_cache: dict[str, dict[str, str]],
) -> list[AgentExtensionItem]:
    """Run the identifier for ``item_type`` across all shared-cache repos."""
    identifier = IDENTIFIERS[item_type]
    items: list[AgentExtensionItem] = []
    contexts = _iter_repo_contexts(seeds_for_type=seeds_for_type, shared=shared)
    for repo, subpath, identified_from in contexts:
        tree = shared.trees.get(repo.full_name, [])
        try:
            if item_type == AgentExtensionType.PLUGIN:
                identified_items = identify_with_marketplace(
                    tree=tree,
                    repo=repo,
                    subpath=subpath,
                    marketplace_contents=marketplace_cache.get(repo.full_name),
                )
            else:
                identified_items = identifier(tree, repo, subpath)
        except Exception as exc:  # noqa: BLE001 — isolate per-repo failures
            logger.warning(
                f"identifier[{item_type.value}] failed on {repo.full_name}: {exc}"
            )
            continue
        for ident in identified_items:
            items.append(
                _to_agent_item(
                    item_type=item_type,
                    identified=ident,
                    repo=repo,
                    identified_from=identified_from,
                )
            )
    return items


async def _enrich_items(
    *,
    items: list[AgentExtensionItem],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Add contributor counts and owner follower counts.

    Dedupes by repo / owner so only one API call per distinct value.
    Uses partial checkpoints so interrupted runs can resume.
    """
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
        for i in range(0, len(pending_contrib), BATCH_SIZE):
            batch = pending_contrib[i : i + BATCH_SIZE]
            for coro in asyncio.as_completed([_contrib(s) for s in batch]):
                slug, count = await coro
                contrib_cache[slug] = count
            checkpoint.save_partial(phase="contributors", partial_data=contrib_cache)
    if pending_follow:
        logger.info(f"enrich: fetching followers for {len(pending_follow)} users")
        for i in range(0, len(pending_follow), BATCH_SIZE):
            batch = pending_follow[i : i + BATCH_SIZE]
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


def _write_catalog(
    *, item_type: AgentExtensionType, items: list[AgentExtensionItem], output_dir: Path
) -> Path:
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


async def _run_type(
    *,
    item_type: AgentExtensionType,
    seeds_for_type: list[str],
    shared: SharedCache,
    marketplace_cache: dict[str, dict[str, str]],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    cache_dir: Path,
    ttl_hours: int,
    output_dir: Path,
    enrich_descriptions: bool = False,
) -> list[AgentExtensionItem]:
    type_cache = PipelineCheckpoint(
        cache_dir=cache_dir / item_type.value, ttl_hours=ttl_hours
    )
    type_cache.cleanup_stale_tmp_files()

    identified = _identify_for_type(
        item_type=item_type,
        seeds_for_type=seeds_for_type,
        shared=shared,
        marketplace_cache=marketplace_cache,
    )
    type_cache.save(phase="01_identified", data=[i.model_dump() for i in identified])
    logger.info(f"[{item_type.value}] identified {len(identified)} raw items")

    filtered = filter_items(identified)
    type_cache.save(phase="02_filtered", data=[i.model_dump() for i in filtered])

    deduped = deduplicate(filtered)
    type_cache.save(phase="03_deduped", data=[i.model_dump() for i in deduped])

    if enrich_descriptions and item_type in {
        AgentExtensionType.SKILL,
        AgentExtensionType.SUBAGENT,
        AgentExtensionType.COMMAND,
        AgentExtensionType.PLUGIN,
    }:
        deduped = await enrich_item_descriptions(
            items=deduped,
            repos=shared.repos,
            gh=gh,
            client=client,
            checkpoint=type_cache,
        )
        type_cache.save(
            phase="03b_frontmatter", data=[i.model_dump() for i in deduped]
        )

    enriched = await _enrich_items(
        items=deduped, gh=gh, client=client, checkpoint=type_cache
    )
    type_cache.save(phase="04_enriched", data=[i.model_dump() for i in enriched])

    scored = score_items(enriched)
    scored.sort(key=lambda i: i.quality_score, reverse=True)
    type_cache.save(phase="05_scored", data=[i.model_dump() for i in scored])

    _write_catalog(item_type=item_type, items=scored, output_dir=output_dir)
    return scored


async def build_types(
    *,
    types: list[AgentExtensionType],
    seeds_path: Path = DEFAULT_SEEDS_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_hours: int = DEFAULT_CACHE_TTL_HOURS,
    no_cache: bool = False,
    enrich_descriptions: bool = False,
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Build catalogs for every requested type.

    Runs the shared fetch layer once, then fans out to per-type
    pipelines. Per-type failures are isolated — one type crashing does
    not bring down the rest of the run.
    """
    seeds: Seeds = load_seeds(path=seeds_path)

    token = resolve_token()
    gh = GitHubClient(token=token)

    async with httpx.AsyncClient() as client:
        fetcher = ContentFetcher(
            gh=gh,
            client=client,
            cache_dir=cache_dir,
            ttl_hours=ttl_hours,
            no_cache=no_cache,
        )
        shared = await fetcher.fetch_all(seeds=seeds, types=types)

        need_marketplace = AgentExtensionType.PLUGIN in types
        marketplace_cache: dict[str, dict[str, str]] = (
            await _fetch_marketplaces(shared=shared, gh=gh, client=client)
            if need_marketplace
            else {}
        )

        results: dict[AgentExtensionType, list[AgentExtensionItem]] = {}
        tasks = [
            _run_type(
                item_type=t,
                seeds_for_type=seeds.get(t, []),
                shared=shared,
                marketplace_cache=marketplace_cache,
                gh=gh,
                client=client,
                cache_dir=cache_dir,
                ttl_hours=ttl_hours,
                output_dir=output_dir,
                enrich_descriptions=enrich_descriptions,
            )
            for t in types
        ]
        settled = await asyncio.gather(*tasks, return_exceptions=True)
        for t, result in zip(types, settled, strict=True):
            if isinstance(result, Exception):
                logger.error(f"type {t.value} failed: {result!r}")
                results[t] = []
            else:
                results[t] = result
    return results
