# Agent Tool Hub — Design Spec

## Goal

Build a GitHub-based discovery tool that searches for high-quality agent tools (MCP servers, skills, hooks, commands, subagents, frameworks) and outputs a scored JSON catalog. The repo is publicly distributed on GitHub with automated weekly updates.

## Usage Modes

1. **Catalog consumer**: Grab the pre-built `agent-tools.json` from the repo root.
2. **Tool operator**: `pip install agent-tool-hub` → `python -m agent_tool_hub` to build your own catalog.

## Architecture

Single-pass async pipeline: Search → Classify → Extract → Dedup → Enrich → Score → Write JSON.

```
GitHub Search API (20 queries)
    │
    ▼
Candidate repos (~3000-6000)
    │
    ├── Awesome repos (name starts with "awesome-")
    │   → Parse README, extract linked GitHub repos
    │   → Add to candidate pool
    │
    ▼
Classify: standalone repo vs container repo
    │
    ├── Standalone: 1 ToolItem per repo
    │
    └── Container: scan Git Tree API for in-repo items
        ├── skills/*/SKILL.md → SKILL items (directory-level)
        ├── hooks/*.json → HOOK items
        ├── commands/*.md → COMMAND items
        ├── agents/*.md → SUBAGENT items
        └── plugins/*/ → recurse
    │
    ▼
Flatten all items
    │
    ▼
Deduplicate by (normalized_name, item_type, repo_full_name)
    │
    ▼
Enrich via GitHub REST API (stars, forks, license, pushed_at, contributors, author followers)
    │
    ▼
Score (5-dimension weighted composite, 0-100)
    │
    ▼
Sort by quality_score descending
    │
    ▼
Write agent-tools.json
```

## Data Model

### ItemType

```python
class ItemType(StrEnum):
    SKILL = "skill"
    HOOK = "hook"
    COMMAND = "command"
    SUBAGENT = "subagent"
    MCP_SERVER = "mcp-server"
    REPO = "repo"
```

### ToolItem

```python
class ToolItem(BaseModel):
    item_id: str              # "{source}:{owner}/{repo}:{path_or_name}"
    item_type: ItemType
    name: str
    description: str
    author: str               # GitHub owner/org login
    source_url: str           # exact GitHub URL (repo or tree path)
    repo_full_name: str       # "owner/repo"
    path_in_repo: str | None  # e.g. "skills/algorithmic-art" (None for standalone)

    # GitHub metadata
    stars: int = 0
    forks: int = 0
    license: str | None = None
    language: str | None = None
    topics: list[str] = []
    pushed_at: str | None = None
    has_readme: bool = False
    open_issues: int = 0
    closed_issues: int = 0
    contributors_count: int = 0
    author_followers: int = 0
    is_official: bool = False

    # Classification
    tags: list[str] = []           # Descriptive keywords (from GitHub topics + extracted)
    platforms: list[str] = []      # Compatible agent platforms (claude-code, cursor, codex, etc.)

    # Scoring
    scores: dict[str, float] = {}  # per-dimension breakdown
    quality_score: float = 0.0     # weighted composite (0-100)
```

### Output JSON

```json
{
  "version": "2026-04-13",
  "total": 1234,
  "item_types": ["skill", "hook", "command", "subagent", "mcp-server", "repo"],
  "items": [
    {
      "item_id": "search:modelcontextprotocol/servers:servers/src/postgres",
      "item_type": "mcp-server",
      "name": "postgres",
      "description": "PostgreSQL MCP server for database operations",
      "source_url": "https://github.com/modelcontextprotocol/servers/tree/main/servers/src/postgres",
      "repo_full_name": "modelcontextprotocol/servers",
      "path_in_repo": "servers/src/postgres",
      "stars": 30000,
      "quality_score": 94.2,
      "scores": {
        "popularity": 0.95,
        "recency": 1.0,
        "relevance": 0.9,
        "maintenance": 0.9,
        "credibility": 1.0
      },
      "tags": ["postgres", "database", "sql", "mcp"],
      "platforms": ["claude-code", "cursor"],
      "..."
    }
  ]
}
```

## Search Queries

### Core queries (always run):

| # | Query |
|---|-------|
| 1 | `mcp-server in:name,topics` |
| 2 | `model-context-protocol in:name,description,topics` |
| 3 | `mcp in:topics language:python` |
| 4 | `mcp in:topics language:typescript` |
| 5 | `agent-tool in:name,description,topics` |
| 6 | `agent-skill in:name,description,topics` |
| 7 | `ai-agent-tool in:name,description,topics` |
| 8 | `awesome-agent-skills in:name` |
| 9 | `awesome-mcp in:name` |
| 10 | `awesome-ai-tools in:name` |

### Extended queries (broader net):

| # | Query |
|---|-------|
| 11 | `mcp-plugin in:name,description,topics` |
| 12 | `claude-code in:topics` |
| 13 | `cursor-rules in:name,topics` |
| 14 | `codex-skill in:name,description,topics` |
| 15 | `agent-tools in:name,description,topics` |
| 16 | `llm-tool in:name,description,topics` |
| 17 | `llm-agent in:name,topics stars:>50` |
| 18 | `ai-tools in:name,topics stars:>100` |
| 19 | `openclaw in:topics` |
| 20 | `claude-code-hook in:name,description,topics` |

Each query fetches up to 3 pages (300 results), sorted by stars. 2-second delay between search calls (rate limit: 30/min).

## Awesome Repo Parsing

"Awesome" repos (like `VoltAgent/awesome-agent-skills`) are curated lists, not tools themselves. They serve as a **discovery source** — we parse their README to extract linked repos, then process those repos through the normal pipeline.

Detection: any repo whose name starts with `awesome-`.

Parsing strategy:
1. Fetch the README via GitHub API (`GET /repos/{owner}/{repo}/readme`)
2. Extract all GitHub repo URLs via regex: `https://github.com/([^/]+/[^/\s)]+)`
3. Deduplicate extracted URLs
4. Feed extracted repos into the enrichment pipeline as additional candidates

This is cheap (1 API call per awesome repo to get the README) and dramatically expands coverage by leveraging community curation.

## Container Repo Detection

A repo is classified as a "container" (hosting multiple items) if any of these hold:

- Repo name contains `skills`, `awesome`, `plugins`, `hooks`, or `templates`
- Known container repos (e.g., `anthropics/skills`, `modelcontextprotocol/servers`)

For containers, scan the Git Tree API (1 call) and match:

| Pattern | ItemType |
|---------|----------|
| `skills/*/SKILL.md` | SKILL (directory-level item) |
| `hooks/*.json`, `hooks/*.md` | HOOK |
| `commands/*.md` | COMMAND |
| `agents/*.md` | SUBAGENT |
| `.claude-plugin/plugin.json` | plugin manifest |
| `plugins/*/` | recurse for nested items |

A skill is a **directory**, not just the SKILL.md file. The `source_url` points to the directory.

## Platform Detection

Infer compatible platforms from repo name, description, topics, and item_type:

```python
PLATFORM_KEYWORDS = {
    "claude-code": ["claude-code", "claude-skill", "claude-hook"],
    "cursor": ["cursor", "cursor-skill", "cursor-rule"],
    "windsurf": ["windsurf", "windsurf-skill"],
    "codex": ["codex", "codex-skill", "openclaw"],
    "generic": [],  # fallback
}
```

- MCP servers get all platforms (protocol is platform-agnostic).
- Skills detected via `SKILL.md` get `claude-code`; skills from other conventions get their respective platform.
- A skill can belong to multiple platforms.
- Items with no platform match get `generic`.

## Scoring Algorithm

5 dimensions, weighted composite score (0-100).

### Dimension 1: Popularity (25%)

```
raw = 0.6 * log1p(stars) / log1p(MAX_STARS) + 0.4 * log1p(forks) / log1p(MAX_FORKS)
```

MAX_STARS and MAX_FORKS are computed from the dataset.

### Dimension 2: Recency (20%)

```
age_days = (now - pushed_at).days
raw = e^(-0.005 * age_days)
```

| Age | Score |
|-----|-------|
| Yesterday | ~1.0 |
| 1 month | ~0.86 |
| 3 months | ~0.64 |
| 6 months | ~0.41 |
| 1 year | ~0.16 |

### Dimension 3: Relevance (25%)

```
type_bonus = {
    "skill": 0.9,
    "mcp-server": 0.8,
    "subagent": 0.8,
    "command": 0.7,
    "hook": 0.7,
    "repo": 0.5,
}
desc_quality = min(len(description) / 200, 1.0)
topic_richness = min(len(topics) / 5, 1.0)

raw = 0.5 * type_bonus + 0.3 * desc_quality + 0.2 * topic_richness
```

Agent-native types (skill, mcp-server, subagent) score higher than generic repos.

### Dimension 4: Maintenance (15%)

```
has_license_score = 1.0 if license else 0.0
has_readme_score = 1.0 if has_readme else 0.0
issue_health = closed_issues / max(closed_issues + open_issues, 1)
contributor_score = min(log1p(contributors_count) / log1p(20), 1.0)

raw = 0.25 * has_license_score + 0.25 * has_readme_score + 0.25 * issue_health + 0.25 * contributor_score
```

### Dimension 5: Author Credibility (15%)

```
follower_score = min(log1p(author_followers) / log1p(10000), 1.0)
official_bonus = 1.0 if is_official else 0.0

raw = 0.6 * follower_score + 0.4 * official_bonus
```

Official orgs: `anthropics`, `modelcontextprotocol`, `openai`, `microsoft`, `google`, `cloudflare`, `vercel`.

### Composite

```
quality_score = (
    0.25 * popularity +
    0.20 * recency +
    0.25 * relevance +
    0.15 * maintenance +
    0.15 * credibility
) * 100
```

### Rating Tiers

| Score | Tier | Example |
|-------|------|---------|
| 90-100 | Excellent | `modelcontextprotocol/servers` — official, 30k stars, active |
| 75-89 | Good | Popular community MCP server, ~2k stars, well-maintained |
| 60-74 | Fair | Niche Claude skill, ~100 stars, lightly maintained |
| 40-59 | Risky | Abandoned agent tool, ~30 stars, stale |
| <40 | Poor | Toy project, 2 stars, no updates in 2 years |

## Deduplication

Two-level dedup:

1. **Within-repo dedup**: Group by `(normalized_name, item_type, repo_full_name)`. Same item discovered via multiple queries → keep one.
2. **Cross-repo dedup**: Group by `(normalized_name, item_type)` ignoring repo. Same tool forked/mirrored across repos → keep the one with more stars (original). Merge tags from all duplicates.

Normalize names: lowercase, strip hyphens/underscores, collapse whitespace.

## GitHub API Budget

| Phase | Calls | Notes |
|-------|-------|-------|
| Search | ~60 | 20 queries * 3 pages |
| Awesome READMEs | ~20 | 1 per awesome repo |
| Tree scan | ~50 | 1 call per container repo |
| Repo metadata | ~600 | 1 per unique repo (batched, 10 concurrent) |
| User profiles | ~200 | 1 per unique author (for followers) |
| **Total** | **~930** | Well within 5,000/hr limit |

Rate limit strategy:
- Track `X-RateLimit-Remaining` from response headers
- If remaining < 100, sleep until `X-RateLimit-Reset`
- 2-second delay between search API calls (30/min limit)
- 10 concurrent requests for enrichment

## Module Structure

```
agent-tool-hub/
├── .github/workflows/update-catalog.yml  # Weekly auto-update
├── agent-tools.json                       # The output catalog (committed)
├── extra-repos.txt                        # Community-contributed repos
├── pyproject.toml                         # pip-installable with entry point
├── agent_tool_hub/
│   ├── __init__.py
│   ├── __main__.py          # CLI: argparse, --output, --stats
│   ├── models.py            # ToolItem, ItemType, CatalogOutput
│   ├── config.py            # Queries, category keywords, official orgs, constants
│   ├── github_client.py     # Async GitHub API wrapper
│   ├── discovery.py         # Search orchestration + tree scanning
│   ├── classifier.py        # Platform detection + container repo detection
│   ├── dedup.py             # Deduplication logic
│   ├── scorer.py            # 5-dimension scoring engine
│   └── pipeline.py          # Orchestrator: end-to-end pipeline
```

### CLI

```
python -m agent_tool_hub --output agent-tools.json [--stats]
```

- `--output`: Output file path (default: `agent-tools.json`)
- `--stats`: Print item_type/platform/tier distribution after building
- Requires `GITHUB_TOKEN` environment variable (or `gh auth token` fallback)

### Dependencies

- `httpx` — async HTTP client
- `pydantic` — data validation and models
- Python >= 3.13

### GitHub Actions

```yaml
name: Update Catalog
on:
  schedule:
    - cron: "0 0 * * 0"  # Weekly on Sunday
  workflow_dispatch: {}
jobs:
  update:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: pip install -e .
      - run: python -m agent_tool_hub --output agent-tools.json --stats
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
      - uses: stefanzweifel/git-auto-commit-action@v5
        with:
          commit_message: "chore: update agent-tools.json catalog"
```

### Community Contributions

`extra-repos.txt` — one `owner/repo` per line. Users submit PRs to add repos that search queries miss. The pipeline reads this file and includes these repos in the discovery phase.

## Error Handling

- Network errors on individual items: log warning, skip item, continue pipeline
- GitHub API 403 (rate limited): wait for reset, retry
- GitHub API 404 (repo deleted/private): skip silently
- Malformed frontmatter in SKILL.md: extract what we can, log warning
- Empty search results: normal, continue to next query
