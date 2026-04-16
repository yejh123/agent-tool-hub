"""HOOK identifier: repo-level detection only (spec §7.3.4)."""

from agent_tool_hub.config import HOOK_KEYWORDS
from agent_tool_hub.identifiers.base import IdentifiedItem
from agent_tool_hub.models import RepoMetadata


def identify(
    tree: list[dict], repo: RepoMetadata, subpath: str | None
) -> list[IdentifiedItem]:
    """Emit a single repo-level item when name/description/topics mention hooks.

    Per the Claude Code docs, hook *configurations* live inside
    ``settings.json`` or a plugin's ``hooks/hooks.json`` — there is no
    standalone per-file hook item. Returning one repo-level entry per
    hook-themed repo avoids drowning in noise while still surfacing the
    set of hook-focused repos.
    """
    if subpath is not None:
        return []
    haystack = " ".join(
        [repo.name or "", repo.description or "", " ".join(repo.topics or [])]
    ).lower()
    if not any(keyword in haystack for keyword in HOOK_KEYWORDS):
        return []
    name = repo.name or repo.full_name.split("/")[-1]
    desc = repo.description or f"{name} hooks repo"
    return [IdentifiedItem(path_in_repo=None, name=name, description=desc)]
