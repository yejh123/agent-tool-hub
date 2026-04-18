"""SKILL identifier: match ``skills?/<name>/SKILL.md`` in the tree."""

import re

from agent_tool_hub.config import SKILL_PATH_RE
from agent_tool_hub.identify.base import RawIdentification, within_subpath
from agent_tool_hub.models import RepoMetadata

_SKILL_RE = re.compile(SKILL_PATH_RE, re.IGNORECASE)


def identify(tree: list[dict], repo: RepoMetadata, subpath: str | None) -> list[RawIdentification]:
    """Return one item per ``skills?/<...>/<name>/SKILL.md`` directory.

    The skill name is the last path segment before ``SKILL.md`` (so
    ``skills/collab/brainstorming/SKILL.md`` yields name ``brainstorming``).
    Deduplicated by parent directory so a skill with many helper files
    still counts as one.
    """
    seen_dirs: set[str] = set()
    out: list[RawIdentification] = []
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        match = _SKILL_RE.match(path)
        if not match:
            continue
        # The skill dir is everything before ``/SKILL.md`` (case-insensitive).
        parent = path[: path.lower().rindex("/skill.md")]
        if parent in seen_dirs:
            continue
        seen_dirs.add(parent)
        # Name is the last segment of the captured ``<...>/<name>`` path.
        name = match.group(1).rsplit("/", 1)[-1]
        desc = repo.description or f"{name} skill from {repo.full_name}"
        out.append(RawIdentification(path_in_repo=parent, name=name, description=desc))
    return out
