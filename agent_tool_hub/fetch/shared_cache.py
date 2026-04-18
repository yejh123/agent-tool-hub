"""SharedCache: in-memory snapshot of the shared fetch layer."""

from dataclasses import dataclass, field

from agent_tool_hub.fetch.awesome_readmes import AwesomeLink
from agent_tool_hub.fetch.clones import LocalRepoStore
from agent_tool_hub.models import RepoMetadata


@dataclass
class SharedCache:
    """In-memory snapshot of the shared fetch layer."""

    awesome_slugs: list[str] = field(default_factory=list)
    readmes: dict[str, str | None] = field(default_factory=dict)
    links_by_source: dict[str, list[AwesomeLink]] = field(default_factory=dict)
    repos: dict[str, RepoMetadata] = field(default_factory=dict)
    trees: dict[str, list[dict]] = field(default_factory=dict)
    local_store: LocalRepoStore | None = None
