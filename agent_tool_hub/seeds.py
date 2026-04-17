"""Load the manually curated awesome-repo seeds.

The seeds file is a single YAML document with one top-level key per
AgentExtensionType. Each value is a list of ``owner/repo`` strings.
The same repo may appear under multiple types — the pipeline consumes
that intentionally (e.g. ``hesreallyhim/awesome-claude-code`` is a
mixed-type awesome list).
"""

from pathlib import Path

import yaml

from agent_tool_hub.models import AgentExtensionType
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

Seeds = dict[AgentExtensionType, list[str]]


def load_seeds(path: Path) -> Seeds:
    """Load and validate the seeds YAML file.

    Args:
        path: Path to the awesome-seeds YAML file.

    Returns:
        Mapping of type → list of ``owner/repo`` strings. Only recognized
        AgentExtensionType keys are kept; unknown keys are logged and
        skipped. ``owner/repo`` strings are de-duplicated within each list
        while preserving order.

    Raises:
        FileNotFoundError: If the seeds file does not exist.
        yaml.YAMLError: If the file is not valid YAML.
    """
    if not path.exists():
        raise FileNotFoundError(f"Seeds file not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Seeds file must be a YAML mapping, got {type(raw).__name__}")

    valid_types = {t.value: t for t in AgentExtensionType}
    seeds: Seeds = {}

    for key, value in raw.items():
        if key not in valid_types:
            logger.warning(f"Seeds: ignoring unknown type key '{key}'")
            continue
        if not isinstance(value, list):
            logger.warning(f"Seeds: type '{key}' value is not a list, skipping")
            continue
        cleaned: list[str] = []
        seen: set[str] = set()
        for entry in value:
            if not isinstance(entry, str):
                logger.warning(f"Seeds[{key}]: ignoring non-string entry {entry!r}")
                continue
            entry = entry.strip()
            if not entry or entry in seen:
                continue
            if entry.count("/") != 1 or entry.startswith("/") or entry.endswith("/"):
                logger.warning(f"Seeds[{key}]: ignoring malformed slug {entry!r}")
                continue
            seen.add(entry)
            cleaned.append(entry)
        seeds[valid_types[key]] = cleaned

    total = sum(len(v) for v in seeds.values())
    logger.info(f"Seeds: loaded {total} entries across {len(seeds)} types")
    return seeds


def collect_awesome_repo_slugs(seeds: Seeds, types: list[AgentExtensionType]) -> list[str]:
    """Return the deduplicated union of all awesome-repo slugs across given types.

    Preserves first-seen order for deterministic runs.
    """
    seen: set[str] = set()
    ordered_slugs: list[str] = []
    for t in types:
        for slug in seeds.get(t, []):
            if slug not in seen:
                seen.add(slug)
                ordered_slugs.append(slug)
    return ordered_slugs
