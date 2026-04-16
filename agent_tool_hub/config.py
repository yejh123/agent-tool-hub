"""Configuration constants for agent tool discovery."""

from pathlib import Path

CORE_QUERIES = [
    "mcp-server in:name,topics",
    "model-context-protocol in:name,description,topics",
    "mcp in:topics language:python",
    "mcp in:topics language:typescript",
    "agent-tool in:name,description,topics",
    "agent-skill in:name,description,topics",
    "ai-agent-tool in:name,description,topics",
    "awesome-agent-skills in:name",
    "awesome-mcp in:name",
    "awesome-ai-tools in:name",
]

EXTENDED_QUERIES = [
    "mcp-plugin in:name,description,topics",
    "claude-code in:topics",
    "cursor-rules in:name,topics",
    "codex-skill in:name,description,topics",
    "agent-tools in:name,description,topics",
    "llm-tool in:name,description,topics",
    "llm-agent in:name,topics stars:>50",
    "ai-tools in:name,topics stars:>100",
    "openclaw in:topics",
    "claude-code-hook in:name,description,topics",
]

CONTAINER_NAME_PATTERNS = ["skills", "awesome", "plugins", "hooks", "templates"]

KNOWN_CONTAINER_REPOS = frozenset(
    {
        "anthropics/skills",
        "modelcontextprotocol/servers",
    }
)

MCP_KEYWORDS: tuple[str, ...] = (
    "mcp-server",
    "mcp_server",
    "mcp server",
    "mcp-plugin",
    "model-context-protocol",
)

TREE_SCAN_KEYWORDS: tuple[str, ...] = (
    "skill",
    "hook",
    "command",
    "agent",
    "subagent",
    "claude-code",
    "claude-skill",
    "claude-hook",
)

TYPE_RELEVANCE_BONUS: dict[str, float] = {
    "skill": 0.9,
    "subagent": 0.8,
    "command": 0.7,
    "hook": 0.7,
    "repo": 0.5,
}

SCORING_WEIGHTS: dict[str, float] = {
    "popularity": 0.25,
    "recency": 0.20,
    "relevance": 0.25,
    "maintenance": 0.15,
    "credibility": 0.15,
}

MAX_PAGES_PER_QUERY = 3
SEARCH_DELAY_SECONDS = 2
MAX_CONCURRENT_REQUESTS = 25
BATCH_SIZE = 25

MIN_STARS = 3

BLOCKLISTED_KEYWORDS: frozenset[str] = frozenset({
    "china-dictatorship",
    "dictatorship",
    "dictatroship",
    "dictattorshrip",
    "propaganda",
})

# GitHub API constants
API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
SEARCH_PER_PAGE = 100
SEARCH_RATE_LIMIT_BUFFER = 2
CORE_RATE_LIMIT_BUFFER = 50
MAX_RETRIES = 3
REQUEST_TIMEOUT_SECONDS = 15.0
DEFAULT_RETRY_AFTER_SECONDS = 60

# Scorer constants
RECENCY_DECAY = 0.005
POPULARITY_STAR_WEIGHT = 0.6
POPULARITY_FORK_WEIGHT = 0.4
DESC_QUALITY_MAX_CHARS = 200
TOPIC_RICHNESS_MAX_COUNT = 5
CONTRIBUTOR_SATURATION = 20
FOLLOWER_SATURATION = 10_000

# Pipeline constants
DEFAULT_CACHE_DIR = Path(".cache")
DEFAULT_CACHE_TTL_HOURS = 24
QUALITY_TIERS: list[tuple[str, int]] = [
    ("Excellent (90-100)", 90),
    ("Good (75-89)", 75),
    ("Fair (60-74)", 60),
    ("Risky (40-59)", 40),
    ("Poor (<40)", 0),
]

# Discovery constants
AWESOME_PREFIX = "awesome-"

# Logging constants
LOG_DIR = Path("logs")
