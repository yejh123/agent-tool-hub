"""MCP_SERVER identifier — granularity follows the seed link.

If an awesome README linked to ``/tree/branch/path``, that path becomes
the item. Otherwise the whole repo is the item. No hardcoded container
list.
"""

from agent_tool_hub.identifiers.base import IdentifiedItem
from agent_tool_hub.models import RepoMetadata


def identify(
    tree: list[dict], repo: RepoMetadata, subpath: str | None
) -> list[IdentifiedItem]:
    """Return one item; granularity is driven by the incoming ``subpath``."""
    if subpath:
        name = subpath.split("/")[-1] or repo.name or repo.full_name.split("/")[-1]
        desc = repo.description or f"{name} MCP server at {subpath}"
        return [
            IdentifiedItem(path_in_repo=subpath, name=name, description=desc)
        ]
    name = repo.name or repo.full_name.split("/")[-1]
    desc = repo.description or f"{name} MCP server"
    return [IdentifiedItem(path_in_repo=None, name=name, description=desc)]
