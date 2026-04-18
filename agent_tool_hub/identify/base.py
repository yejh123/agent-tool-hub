"""Identifier protocol and shared helpers."""

from collections.abc import Callable
from typing import TypedDict

from agent_tool_hub.models import RepoMetadata


class RawIdentification(TypedDict):
    """Intermediate record produced by an identifier.

    These are later converted into full :class:`AgentExtensionItem`
    records by :func:`agent_tool_hub.identify.runner._match_to_extension_item`.
    """

    path_in_repo: str | None
    name: str
    description: str


# An Identifier maps (tree, repo, subpath) to a list of RawIdentifications.
# ``subpath`` comes from an awesome link's ``/tree/branch/<subpath>``
# segment; when non-None, the identifier should restrict its search to
# that subdirectory.
Identifier = Callable[[list[dict], RepoMetadata, str | None], list[RawIdentification]]


def within_subpath(path: str, subpath: str | None) -> bool:
    """Return True if ``path`` lies under ``subpath`` (or subpath is None)."""
    if subpath is None:
        return True
    prefix = subpath.rstrip("/") + "/"
    return path == subpath or path.startswith(prefix)


def build_item_id(source: str, repo_full_name: str, slug: str) -> str:
    """Stable identifier string for an AgentExtensionItem."""
    return f"{source}:{repo_full_name}:{slug}"
