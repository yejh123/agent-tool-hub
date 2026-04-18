"""Configuration constants for agent tool discovery."""

from pathlib import Path

from pydantic import BaseModel, Field

from agent_tool_hub.models import AgentExtensionType

# Scoring weights (per dimension, must sum to 1.0)
SCORING_WEIGHTS: dict[str, float] = {
    "popularity": 0.25,
    "recency": 0.20,
    "relevance": 0.25,
    "maintenance": 0.15,
    "credibility": 0.15,
}

# Per-type relevance bonus for scorer
TYPE_RELEVANCE_BONUS: dict[AgentExtensionType, float] = {
    AgentExtensionType.SKILL: 0.9,
    AgentExtensionType.SUBAGENT: 0.85,
    AgentExtensionType.COMMAND: 0.75,
    AgentExtensionType.PLUGIN: 0.8,
    AgentExtensionType.HOOK: 0.7,
    AgentExtensionType.MCP_SERVER: 0.8,
}

# Scorer saturation points
RECENCY_DECAY = 0.005
POPULARITY_STAR_WEIGHT = 0.6
POPULARITY_FORK_WEIGHT = 0.4
DESC_QUALITY_MAX_CHARS = 200
TOPIC_RICHNESS_MAX_COUNT = 5
CONTRIBUTOR_SATURATION = 20
FOLLOWER_SATURATION = 10_000

# Relevance sub-weights (must sum to 1.0)
RELEVANCE_TYPE_WEIGHT = 0.5
RELEVANCE_DESC_WEIGHT = 0.3
RELEVANCE_TOPIC_WEIGHT = 0.2

# Maintenance sub-weights (must sum to 1.0)
MAINTENANCE_LICENSE_WEIGHT = 0.5
MAINTENANCE_CONTRIBUTOR_WEIGHT = 0.5

# Frontmatter enrichment
MAX_FRONTMATTER_NAME_LENGTH = 120

# Relevance filter
MIN_STARS = 3
BLOCKLISTED_KEYWORDS: frozenset[str] = frozenset(
    {
        "china-dictatorship",
        "dictatorship",
        "dictatroship",
        "dictattorshrip",
        "propaganda",
    }
)

# Concurrency / batching
MAX_CONCURRENT_REQUESTS = 25
BATCH_SIZE = 25

# GitHub API constants
API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
SEARCH_RATE_LIMIT_BUFFER = 2
CORE_RATE_LIMIT_BUFFER = 50
MAX_RETRIES = 3
REQUEST_TIMEOUT_SECONDS = 15.0
DEFAULT_RETRY_AFTER_SECONDS = 60

# URL validation segments — these must NOT appear as owner/repo
NON_OWNER_SEGMENTS: frozenset[str] = frozenset(
    {"orgs", "sponsors", "marketplace", "apps", "topics", "explore"}
)
NON_REPO_SEGMENTS: frozenset[str] = frozenset(
    {"issues", "pulls", "blob", "wiki", "releases", "actions"}
)

# Paths
DEFAULT_SEEDS_PATH = Path("seeds/awesome-seeds.yaml")
DEFAULT_OUTPUT_DIR = Path("output")
DEFAULT_CACHE_DIR = Path(".cache")
DEFAULT_SHARED_CACHE_SUBDIR = "_shared"
DEFAULT_CLONE_SUBDIR = "clones"


def clone_base_dir(cache_dir: Path) -> Path:
    """Location of local git clones: ``{cache_dir}/_shared/clones``."""
    return cache_dir / DEFAULT_SHARED_CACHE_SUBDIR / DEFAULT_CLONE_SUBDIR

DEFAULT_CACHE_TTL_HOURS = 24
DEFAULT_CLONE_PARALLEL = 20


class PipelineConfig(BaseModel):
    """Runtime configuration for a pipeline run."""

    seeds_path: Path = Field(default=DEFAULT_SEEDS_PATH, description="Path to awesome-seeds.yaml")
    output_dir: Path = Field(
        default=DEFAULT_OUTPUT_DIR, description="Directory for agent-<type>.json files"
    )
    cache_dir: Path = Field(
        default=DEFAULT_CACHE_DIR, description="Directory for intermediate checkpoints"
    )
    ttl_hours: int = Field(default=DEFAULT_CACHE_TTL_HOURS, description="Cache TTL in hours")
    no_cache: bool = Field(
        default=False, description="Ignore cached artifacts and refetch from GitHub"
    )
    enrich_descriptions: bool = Field(
        default=True, description="Fetch per-item metadata to enrich descriptions"
    )
    use_clones: bool = Field(
        default=False,
        description="Clone repos that yielded items locally with git, then route "
        "enrich file reads through the local clones (avoids GitHub API rate limits "
        "at the cost of ~10-15 GB of disk for the full seed list)",
    )
    clone_parallel: int = Field(
        default=DEFAULT_CLONE_PARALLEL,
        description="Max concurrent git clone subprocesses when use_clones is True",
    )


# Dead-link quarantine: retry after N days
DEAD_LINK_TTL_DAYS = 14

# Identifier path patterns (raw regex strings, compiled in identifiers/*)
SKILL_PATH_RE = r"^(?:.+/)?skills?/(.+)/SKILL\.md$"
SUBAGENT_PATH_RE = r"^(?:.+/)?agents?/(.+)\.md$"
COMMAND_PATH_RE = r"^(?:.+/)?commands?/(.+)\.md$"
PLUGIN_MANIFEST_PATH_RE = r"^(?:(.+)/)?\.claude-plugin/plugin\.json$"
MARKETPLACE_PATH_RE = r"^(?:(.+)/)?\.claude-plugin/marketplace\.json$"
HOOK_MANIFEST_RE = r"^(?:.+/)?hooks?/hooks\.json$"

# Filenames that must never count as subagents/commands
IDENTIFIER_EXCLUDED_NAMES: frozenset[str] = frozenset(
    {
        "readme",
        "agents",
        "contributing",
        "license",
        "changelog",
        "code_of_conduct",
    }
)

# Path fragments that flag a plugin/item as a test fixture, not a real artefact.
# Matched case-insensitively against ``path_in_repo``. Anchored with leading/
# trailing ``/`` so ``tests/`` only matches a directory component, not
# ``contests/`` or ``tests.py``.
EXCLUDED_PATH_FRAGMENTS: frozenset[str] = frozenset(
    {
        "tests/fixtures/",
        "test/fixtures/",
        "tests/invalid/",
        "test/invalid/",
        "__tests__/",
    }
)

# Hook detection keywords (name/description/topics)
HOOK_KEYWORDS: tuple[str, ...] = ("hook", "hooks")

# MCP server identifier
MCP_SERVER_MANIFEST_RE = (
    r"^(?:(?P<prefix>.+)/)?(?P<server_dir>[^/]+)"
    r"/(?:package\.json|pyproject\.toml)$"
)
MCP_REJECT_NAME_SUFFIXES: tuple[str, ...] = ("-sdk",)
MCP_REJECT_NAME_PREFIXES: tuple[str, ...] = ("awesome-",)
MCP_REJECT_NAME_SEGMENTS: tuple[str, ...] = (
    "-client",
    "-cli",
    "-proxy",
    "-router",
    "-inspector",
    "-gateway",
    "-bridge",
    "-wrapper",
    "-adapter",
)
MCP_SERVER_KEYWORDS: tuple[str, ...] = (
    "mcp-server",
    "mcp_server",
    "mcp server",
    "mcp servers",
    "model context protocol server",
)
MCP_SIGNAL_KEYWORDS: tuple[str, ...] = (
    "mcp",
    "model context protocol",
    "model-context-protocol",
    "modelcontextprotocol",
)
MCP_SKIP_TREE_PREFIXES: tuple[str, ...] = (
    "examples/",
    "samples/",
    "docs/",
    "test/",
    "tests/",
    "__tests__/",
    ".github/",
)
MCP_MONOREPO_MAX_DEPTH = 3

# Plugin detection keywords (for repo-level fallback path C)
PLUGIN_KEYWORDS: tuple[str, ...] = ("plugin", "plugins")

# Logging
LOG_DIR = Path("logs")

# Quality tiers (for --stats output)
QUALITY_TIERS: list[tuple[str, int]] = [
    ("Excellent (90-100)", 90),
    ("Good (75-89)", 75),
    ("Fair (60-74)", 60),
    ("Risky (40-59)", 40),
    ("Poor (<40)", 0),
]
