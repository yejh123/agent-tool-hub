"""Configuration constants for agent tool discovery."""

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

TYPE_RELEVANCE_BONUS: dict[str, float] = {
    "skill": 0.9,
    "mcp-server": 0.8,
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
