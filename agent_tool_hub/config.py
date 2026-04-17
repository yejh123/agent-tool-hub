"""Configuration constants for agent tool discovery."""

from pathlib import Path

# Scoring weights (per dimension, must sum to 1.0)
SCORING_WEIGHTS: dict[str, float] = {
    "popularity": 0.25,
    "recency": 0.20,
    "relevance": 0.25,
    "maintenance": 0.15,
    "credibility": 0.15,
}

# Per-type relevance bonus for scorer
TYPE_RELEVANCE_BONUS: dict[str, float] = {
    "skill": 0.9,
    "subagent": 0.85,
    "command": 0.75,
    "plugin": 0.8,
    "hook": 0.7,
    "mcp_server": 0.8,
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
BLOCKLISTED_KEYWORDS: frozenset[str] = frozenset({
    "china-dictatorship",
    "dictatorship",
    "dictatroship",
    "dictattorshrip",
    "propaganda",
})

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
DEFAULT_CACHE_TTL_HOURS = 24

# Dead-link quarantine: retry after N days
DEAD_LINK_TTL_DAYS = 14

# Identifier path patterns (raw regex strings, compiled in identifiers/*)
SKILL_PATH_RE = r"^(?:.+/)?skills?/([^/]+)/SKILL\.md$"
SUBAGENT_PATH_RE = r"^(?:.+/)?agents?/([^/]+)\.md$"
COMMAND_PATH_RE = r"^(?:.+/)?commands?/([^/]+)\.md$"
PLUGIN_MANIFEST_PATH_RE = r"^(?:(.+)/)?\.claude-plugin/plugin\.json$"
MARKETPLACE_PATH_RE = r"^(?:(.+)/)?\.claude-plugin/marketplace\.json$"
HOOK_MANIFEST_RE = r"^(?:.+/)?hooks?/hooks\.json$"

# Filenames that must never count as subagents/commands
IDENTIFIER_EXCLUDED_NAMES: frozenset[str] = frozenset({
    "readme",
    "agents",
    "contributing",
    "license",
    "changelog",
    "code_of_conduct",
})

# Path fragments that flag a plugin/item as a test fixture, not a real artefact.
# Matched case-insensitively against ``path_in_repo``. Anchored with leading/
# trailing ``/`` so ``tests/`` only matches a directory component, not
# ``contests/`` or ``tests.py``.
EXCLUDED_PATH_FRAGMENTS: frozenset[str] = frozenset({
    "tests/fixtures/",
    "test/fixtures/",
    "tests/invalid/",
    "test/invalid/",
    "__tests__/",
})

# Hook detection keywords (name/description/topics)
HOOK_KEYWORDS: tuple[str, ...] = ("hook", "hooks")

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
