"""Search orchestration, awesome repo parsing, and tree scanning."""

import asyncio
import re

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.classifier import is_container_repo
from agent_tool_hub.config import BATCH_SIZE, CORE_QUERIES, EXTENDED_QUERIES, SEARCH_DELAY_SECONDS
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import ItemType, ToolItem
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)

GITHUB_REPO_PATTERN = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")

TREE_PATTERNS: list[tuple[re.Pattern, ItemType, str]] = [
    (re.compile(r"^(?:.+/)?skills/([^/]+)/SKILL\.md$"), ItemType.SKILL, "skills"),
    (re.compile(r"^(?:.+/)?hooks/([^/]+)\.(json|md)$"), ItemType.HOOK, "hooks"),
    (re.compile(r"^(?:.+/)?commands/([^/]+)\.md$"), ItemType.COMMAND, "commands"),
    (re.compile(r"^(?:.+/)?agents/([^/]+)\.md$"), ItemType.SUBAGENT, "agents"),
]


def is_awesome_repo(repo_name: str) -> bool:
    """Check if a repo name indicates an awesome list."""
    return repo_name.lower().startswith("awesome-")


NON_OWNER_SEGMENTS = frozenset({"orgs", "sponsors", "marketplace", "apps", "topics", "explore"})

NON_REPO_SEGMENTS = frozenset({"issues", "pulls", "blob", "tree", "wiki", "releases", "actions"})


def extract_github_repos_from_readme(readme_text: str) -> list[str]:
    """Extract unique owner/repo pairs from GitHub URLs in README text."""
    matches = GITHUB_REPO_PATTERN.findall(readme_text)
    seen = set()
    repo_full_names = []
    for full_name in matches:
        full_name = full_name.rstrip("/.)")
        if "/" not in full_name:
            continue
        owner, repo = full_name.split("/", 1)
        if owner in NON_OWNER_SEGMENTS:
            continue
        if repo in NON_REPO_SEGMENTS:
            continue
        if full_name not in seen:
            seen.add(full_name)
            repo_full_names.append(full_name)
    return repo_full_names


def extract_items_from_tree(
    tree: list[dict], repo_full_name: str, repo_html_url: str, default_branch: str = "main"
) -> list[ToolItem]:
    """Extract in-repo items (skills, hooks, commands, agents) from a Git tree."""
    found_skills: set[str] = set()
    items: list[ToolItem] = []

    for entry in tree:
        path = entry.get("path", "")
        for pattern, item_type, _kind in TREE_PATTERNS:
            match = pattern.match(path)
            if not match:
                continue
            name = match.group(1)

            if item_type == ItemType.SKILL:
                # WHY directory-level dedup: SKILL.md is a marker file;
                # the directory (which may contain many files like helper.py,
                # config.json) is the atomic item. We deduplicate by
                # directory path so a skill with multiple files isn't
                # counted multiple times.
                skill_dir = path.rsplit("/SKILL.md", 1)[0]
                if skill_dir in found_skills:
                    continue
                found_skills.add(skill_dir)
                item_path = skill_dir
            else:
                item_path = path
                name = name.split(".")[0]  # strip extension

            source_url = f"{repo_html_url}/tree/{default_branch}/{item_path}"

            items.append(
                ToolItem(
                    item_id=f"tree:{repo_full_name}:{item_path}",
                    item_type=item_type,
                    name=name,
                    description="",
                    author=repo_full_name.split("/")[0],
                    source_url=source_url,
                    repo_full_name=repo_full_name,
                    path_in_repo=item_path,
                )
            )
            break

    return items


def repo_to_item(repo: dict) -> ToolItem:
    """Convert a parsed repo dict to a standalone ToolItem."""
    full_name = repo["full_name"]
    owner = repo["owner_login"]
    name = repo["name"]
    description = repo["description"]
    topics = repo["topics"]

    # WHY this priority order: MCP_SERVER is checked first because
    # "agent" substring would otherwise match MCP repos that mention
    # "agent" in their description. More specific patterns first.
    searchable = f"{name} {description} {' '.join(topics)}".lower()
    if any(kw in searchable for kw in ("mcp-server", "mcp server", "model-context-protocol")):
        item_type = ItemType.MCP_SERVER
    elif any(kw in searchable for kw in ("skill",)):
        item_type = ItemType.SKILL
    elif any(kw in searchable for kw in ("hook",)):
        item_type = ItemType.HOOK
    elif any(kw in searchable for kw in ("subagent", "agent")):
        item_type = ItemType.SUBAGENT
    else:
        item_type = ItemType.REPO

    return ToolItem(
        item_id=f"search:{full_name}:{name}",
        item_type=item_type,
        name=name,
        description=description,
        author=owner,
        source_url=repo["html_url"],
        repo_full_name=full_name,
        stars=repo["stars"],
        forks=repo["forks"],
        license=repo["license"],
        language=repo["language"],
        topics=topics,
        updated_at=repo["updated_at"],
    )


async def discover_repos(
    gh: GitHubClient, client: httpx.AsyncClient, verbose: bool = False
) -> list[dict]:
    """Run all search queries and collect unique repos."""
    all_queries = CORE_QUERIES + EXTENDED_QUERIES
    seen: dict[str, dict] = {}

    for query in tqdm(all_queries, desc="Searching GitHub", disable=verbose):
        logger.info(f"Searching: {query}")
        repos = await gh.search_repos(query, client=client)
        logger.debug(f"Query '{query}' returned {len(repos)} repos")
        for repo in repos:
            full_name = repo["full_name"]
            if full_name not in seen:
                seen[full_name] = repo
        await asyncio.sleep(SEARCH_DELAY_SECONDS)

    logger.info(f"Search found {len(seen)} unique repos")
    return list(seen.values())


async def discover_from_awesome(
    gh: GitHubClient,
    repos: list[dict],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[dict]:
    """Parse awesome repos' READMEs to discover additional repos."""
    awesome_repos = [r for r in repos if is_awesome_repo(r["name"])]
    logger.info(f"Found {len(awesome_repos)} awesome repos to parse")

    known_full_names = {r["full_name"] for r in repos}

    # Sub-phase A: Fetch all READMEs with incremental checkpointing
    partial_readmes: dict[str, str | None] = {}
    if checkpoint:
        partial_readmes = checkpoint.load_partial("02a_awesome_readmes")

    readme_keys = [repo["full_name"] for repo in awesome_repos]
    keys_to_fetch = [k for k in readme_keys if k not in partial_readmes]
    logger.info(
        f"Fetching {len(keys_to_fetch)} READMEs "
        f"({len(partial_readmes)} already cached)"
    )

    for batch_start in range(0, len(keys_to_fetch), BATCH_SIZE):
        batch_keys = keys_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_readme(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch README for {key}: {result}")
                partial_readmes[key] = None
            else:
                partial_readmes[key] = result
        if checkpoint:
            checkpoint.save_partial("02a_awesome_readmes", partial_readmes)

    if checkpoint:
        checkpoint.save("02a_awesome_readmes", partial_readmes)

    # Extract repo names from READMEs
    extra_full_names: set[str] = set()
    for readme in partial_readmes.values():
        if readme is None:
            continue
        linked = extract_github_repos_from_readme(readme)
        for full_name in linked:
            if full_name not in known_full_names:
                extra_full_names.add(full_name)

    logger.info(f"Awesome repos yielded {len(extra_full_names)} new repos")

    # Sub-phase B: Fetch repo metadata with incremental checkpointing
    # Sort for deterministic ordering (sets have non-deterministic iteration)
    sorted_extra_names = sorted(extra_full_names)

    partial_repos: dict[str, dict | None] = {}
    if checkpoint:
        partial_repos = checkpoint.load_partial("02b_awesome_repos")

    names_to_fetch = [n for n in sorted_extra_names if n not in partial_repos]
    logger.info(
        f"Fetching {len(names_to_fetch)} repo metadata "
        f"({len(partial_repos)} already cached)"
    )

    for batch_start in range(0, len(names_to_fetch), BATCH_SIZE):
        batch_keys = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_repo(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch repo {key}: {result}")
                partial_repos[key] = None
            else:
                partial_repos[key] = result
        if checkpoint:
            checkpoint.save_partial("02b_awesome_repos", partial_repos)

    if checkpoint:
        checkpoint.save("02b_awesome_repos", partial_repos)

    return [r for r in partial_repos.values() if r is not None]


def load_extra_repos(path: str = "extra-repos.txt") -> list[str]:
    """Load community-contributed repos from extra-repos.txt."""
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError:
        return []
    repo_names = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            repo_names.append(line)
    return repo_names


async def discover_extra_repos(
    gh: GitHubClient,
    extra_names: list[str],
    known: set[str],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[dict]:
    """Fetch metadata for community-contributed repos not already known."""
    names_to_check = [n for n in extra_names if n not in known]
    if not names_to_check:
        return []

    partial_repos: dict[str, dict | None] = {}
    if checkpoint:
        partial_repos = checkpoint.load_partial("03_extra_repos")

    names_to_fetch = [n for n in names_to_check if n not in partial_repos]
    logger.info(
        f"Fetching {len(names_to_fetch)} extra repos "
        f"({len(partial_repos)} already cached)"
    )

    for batch_start in range(0, len(names_to_fetch), BATCH_SIZE):
        batch_keys = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_repo(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch repo {key}: {result}")
                partial_repos[key] = None
            else:
                partial_repos[key] = result
        if checkpoint:
            checkpoint.save_partial("03_extra_repos", partial_repos)

    if checkpoint:
        checkpoint.save("03_extra_repos", partial_repos)

    return [r for r in partial_repos.values() if r is not None]


async def scan_container_repos(
    gh: GitHubClient,
    repos: list[dict],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[ToolItem]:
    """Scan container repos' trees to extract in-repo items."""
    container_repos = [r for r in repos if is_container_repo(r["full_name"])]
    logger.info(f"Scanning {len(container_repos)} container repos")

    # Key-based resume: load previously fetched trees
    partial_trees: dict[str, list[dict] | None] = {}
    if checkpoint:
        partial_trees = checkpoint.load_partial("04_trees")

    keys_to_fetch = [r["full_name"] for r in container_repos if r["full_name"] not in partial_trees]
    logger.info(
        f"Fetching {len(keys_to_fetch)} trees "
        f"({len(partial_trees)} already cached)"
    )

    for batch_start in range(0, len(keys_to_fetch), BATCH_SIZE):
        batch_keys = keys_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_tree(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch tree for {key}: {result}")
                partial_trees[key] = None
            else:
                partial_trees[key] = result
        if checkpoint:
            checkpoint.save_partial("04_trees", partial_trees)

    if checkpoint:
        checkpoint.save("04_trees", partial_trees)

    # Process trees into items
    all_items: list[ToolItem] = []
    for repo in container_repos:
        tree = partial_trees.get(repo["full_name"])
        if tree is None:
            continue
        items = extract_items_from_tree(
            tree=tree,
            repo_full_name=repo["full_name"],
            repo_html_url=repo["html_url"],
        )
        logger.debug(f"Container '{repo['full_name']}' yielded {len(items)} items")
        for item in items:
            item.stars = repo["stars"]
            item.forks = repo["forks"]
            item.license = repo["license"]
            item.language = repo["language"]
            item.topics = repo["topics"]
            item.updated_at = repo["updated_at"]
        all_items.extend(items)

    logger.info(f"Tree scanning found {len(all_items)} in-repo items")
    return all_items
