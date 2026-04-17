"""Repo-level identification: run all identifiers on one repo."""

from agent_tool_hub.identifiers import IDENTIFIERS
from agent_tool_hub.identifiers.base import IdentifiedItem, build_item_id
from agent_tool_hub.identifiers.plugin import identify_with_marketplace
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


def _source_url(*, repo: RepoMetadata, path: str | None) -> str:
    """Build the GitHub URL pointing to a specific path within a repo."""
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
    """Convert an IdentifiedItem into a full AgentExtensionItem."""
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


def identify_repo(
    *,
    repo: RepoMetadata,
    tree: list[dict],
    subpath: str | None,
    identified_from: str,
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
            logger.warning(
                f"identifier[{item_type.value}] failed on {repo.full_name}: {exc}"
            )
            continue
        for identified in identified_items:
            items.append(
                _to_agent_item(
                    item_type=item_type,
                    identified=identified,
                    repo=repo,
                    identified_from=identified_from,
                )
            )
    return items
