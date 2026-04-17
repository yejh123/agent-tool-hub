"""Top-level pipeline: shared fetch → repo-first identify → per-type postprocess."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import PipelineConfig
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.enrich import (
    enrich_github_counts,
    enrich_item_descriptions,
    enrich_readme_descriptions,
)
from agent_tool_hub.fetch import (
    fetch_marketplace_files,
    fetch_shared_content,
)
from agent_tool_hub.filter import filter_items
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.identify import identify_all_items, validate_seed_coverage
from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    CatalogOutput,
)
from agent_tool_hub.score import score_items
from agent_tool_hub.seeds import Seeds, load_seeds
from agent_tool_hub.utils.logging import get_logger
from agent_tool_hub.validate import validate_items

logger = get_logger(__name__)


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
        shared = await fetch_shared_content(
            gh=gh, client=client, config=config, seeds=seeds, types=types
        )

        # Phase 2: Marketplace files (plugin-specific extra fetch)
        need_marketplace = AgentExtensionType.PLUGIN in types
        marketplace_cache: dict[str, dict[str, str]] = (
            await fetch_marketplace_files(shared=shared, gh=gh, client=client)
            if need_marketplace
            else {}
        )

        # Phase 3: Identification (all 6 identifiers on every repo)
        all_items = identify_all_items(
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

            type_items = await enrich_github_counts(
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
