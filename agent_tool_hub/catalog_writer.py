"""Write a catalog JSON file atomically."""

import json
from datetime import UTC, datetime
from pathlib import Path

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, CatalogOutput
from agent_tool_hub.utils.atomic_write import atomic_write_text
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


def write_catalog(
    item_type: AgentExtensionType,
    items: list[AgentExtensionItem],
    output_dir: Path,
) -> Path:
    """Write a typed catalog JSON file atomically.

    Returns the written path.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog = CatalogOutput(
        generated_on=datetime.now(tz=UTC).date().isoformat(),
        item_type=item_type,
        total=len(items),
        items=items,
    )
    out_path = output_dir / f"agent-{item_type.value}.json"
    atomic_write_text(
        path=out_path,
        content=json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False),
    )
    logger.info(f"wrote {out_path} ({len(items)} items)")
    return out_path
