"""Repo-level identification: run all identifiers on one repo."""

from agent_tool_hub.fetch.shared_cache import SharedCache
from agent_tool_hub.identify import command, hook, mcp_server, plugin, skill, subagent
from agent_tool_hub.identify.base import Identifier, RawIdentification, build_item_id
from agent_tool_hub.identify.plugin import identify_with_marketplace
from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    DiscoverySource,
    RepoMetadata,
)
from agent_tool_hub.seeds import Seeds
from agent_tool_hub.utils.logging import get_logger

IDENTIFIERS: dict[AgentExtensionType, Identifier] = {
    AgentExtensionType.SKILL: skill.identify,
    AgentExtensionType.SUBAGENT: subagent.identify,
    AgentExtensionType.COMMAND: command.identify,
    AgentExtensionType.HOOK: hook.identify,
    AgentExtensionType.PLUGIN: plugin.identify,
    AgentExtensionType.MCP_SERVER: mcp_server.identify,
}

logger = get_logger(__name__)


def _source_url(repo: RepoMetadata, path: str | None) -> str:
    """Build the GitHub URL pointing to a specific path within a repo."""
    if not path:
        return repo.html_url
    return f"{repo.html_url}/tree/{repo.default_branch}/{path}"


def _match_to_extension_item(
    item_type: AgentExtensionType,
    identified: RawIdentification,
    repo: RepoMetadata,
    discovery_source: DiscoverySource,
    discovery_origin: str,
) -> AgentExtensionItem:
    """Convert a RawIdentification into a full AgentExtensionItem."""
    path = identified["path_in_repo"]
    slug = path or identified["name"]
    return AgentExtensionItem(
        item_id=build_item_id(source="tree", repo_full_name=repo.full_name, slug=slug),
        item_type=item_type,
        name=identified["name"],
        description=None,
        repo_description=" ".join(
            (repo.description or f"{identified['name']} from {repo.full_name}").split()
        ),
        author=repo.owner,
        source_url=_source_url(repo=repo, path=path),
        repo_full_name=repo.full_name,
        path_in_repo=path,
        discovery_source=discovery_source,
        discovery_origin=discovery_origin,
        stars=repo.stars,
        forks=repo.forks,
        license=repo.license,
        language=repo.language,
        updated_at=repo.updated_at,
        created_at=repo.created_at,
        topics=list(repo.topics),
    )


def identify_repo_items(
    repo: RepoMetadata,
    tree: list[dict],
    subpath: str | None,
    discovery_source: DiscoverySource,
    discovery_origin: str,
    marketplace_contents: dict[str, str] | None,
) -> list[AgentExtensionItem]:
    """Run all 6 identifiers on one repo, return all discovered items.

    Plugin uses identify_with_marketplace() with marketplace_contents.
    All others use the standard identifier(tree, repo, subpath) call.
    Per-identifier failures are isolated — one crash doesn't block others.
    """
    items: list[AgentExtensionItem] = []
    for item_type, identifier in IDENTIFIERS.items():
        try:
            if item_type == AgentExtensionType.PLUGIN:
                identified_items = identify_with_marketplace(
                    tree=tree,
                    repo=repo,
                    subpath=subpath,
                    marketplace_contents=marketplace_contents,
                )
            else:
                identified_items = identifier(tree, repo, subpath)
        except Exception as exc:
            logger.warning(f"identifier[{item_type.value}] failed on {repo.full_name}: {exc}")
            continue
        for identified in identified_items:
            items.append(
                _match_to_extension_item(
                    item_type=item_type,
                    identified=identified,
                    repo=repo,
                    discovery_source=discovery_source,
                    discovery_origin=discovery_origin,
                )
            )
    return items


def identify_all_items(
    shared: SharedCache,
    seeds: Seeds,
    types: list[AgentExtensionType],
    marketplace_cache: dict[str, dict[str, str]],
) -> list[AgentExtensionItem]:
    """Build deduplicated (repo, subpath) pairs, run identify_repo_items on each.

    Iterates all seeds across requested types in YAML order.
    For each seed slug, collects direct repos and awesome-linked repos.
    Each unique (repo_full_name, subpath) combo gets one identify_repo_items call.
    Discovery provenance (source + origin) records which seed first linked to each item.
    """
    # Track (repo_full_name, subpath) pairs to avoid re-scanning a repo+subpath
    # that was already reached via a different seed or awesome list.
    seen_keys: set[tuple[str, str | None]] = set()
    all_items: list[AgentExtensionItem] = []

    for item_type in types:
        for slug in seeds.get(item_type, []):
            # Direct seed — repo-level scan
            repo = shared.repos.get(slug)
            if repo is not None:
                key = (slug, None)
                if key not in seen_keys:
                    seen_keys.add(key)
                    all_items.extend(
                        identify_repo_items(
                            repo=repo,
                            tree=shared.trees.get(slug, []),
                            subpath=None,
                            discovery_source="seed",
                            discovery_origin=slug,
                            marketplace_contents=marketplace_cache.get(slug),
                        )
                    )

            # Awesome links from this seed's README
            for link in shared.links_by_source.get(slug, []):
                target = link["full_name"]
                subpath = link["subpath"]
                linked_repo = shared.repos.get(target)
                if linked_repo is None:
                    continue
                key = (target, subpath)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                all_items.extend(
                    identify_repo_items(
                        repo=linked_repo,
                        tree=shared.trees.get(target, []),
                        subpath=subpath,
                        discovery_source="awesome_list",
                        discovery_origin=slug,
                        marketplace_contents=marketplace_cache.get(target),
                    )
                )

    return all_items


def validate_seed_coverage(
    seeds: Seeds, items: list[AgentExtensionItem], types: list[AgentExtensionType]
) -> None:
    """Warn if any seed slug yielded 0 items for its declared type.

    Checks items whose discovery_origin matches the slug (covers both
    direct seeds and awesome-list discoveries initiated by the slug).
    Build continues regardless — validation is advisory.
    """
    for item_type in types:
        for slug in seeds.get(item_type, []):
            count = sum(
                1
                for item in items
                if item.item_type == item_type and item.discovery_origin == slug
            )
            if count == 0:
                logger.warning(f"seed [{item_type.value}] {slug} yielded 0 items")
