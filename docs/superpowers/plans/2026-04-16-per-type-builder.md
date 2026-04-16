# Per-Type Builder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor agent-tool-hub to build per-type catalogs from manually-curated awesome seeds, with shared fetch layer + per-type identifier/filter/dedup/enrich/score pipeline.

**Architecture:** Two-layer design. Shared `ContentFetcher` fetches awesome READMEs, extracts GitHub links (including `/tree/branch/path` deep links), fetches repo metadata, fetches git trees — once per run, shared across types. Per-type `TypeBuilder` runs an identifier (rule-based type detection), then reuses existing `filter` / `dedup` / `scorer` modules, enriches with contributors/followers, and writes one JSON per type to `output/agent-{type}.json`. Each type has its own `.cache/{type}/` checkpoint directory; a shared `.cache/_shared/` holds the fetch layer's results.

**Tech Stack:** Python 3.13, httpx (async), Pydantic v2, click (new CLI lib replacing argparse), PyYAML (seeds loading), pytest, ruff.

**Spec reference:** `docs/superpowers/specs/2026-04-16-per-type-builder-design.md`

---

## Preamble

Before touching any code, confirm:

- [ ] **Read the spec**: `docs/superpowers/specs/2026-04-16-per-type-builder-design.md` end-to-end.
- [ ] **Understand identifier rules** (spec §7.3):
  - SKILL: `^(?:.+/)?skills?/([^/]+)/SKILL\.md$` (case-insensitive)
  - SUBAGENT: `^(?:.+/)?agents?/([^/]+)\.md$` (case-insensitive), excluding `readme`, `agents`, `contributing`, `license`
  - COMMAND: `^(?:.+/)?commands?/([^/]+)\.md$` (same exclusions)
  - HOOK: repo-level only (name/description/topics contain `hook`)
  - PLUGIN: three-path rule — (A) `.claude-plugin/plugin.json` at any dir, (B) marketplace.json expansion, (C) repo-level fallback
  - MCP_SERVER: subpath-granularity if seed link has `/tree/branch/path`, else repo-level
- [ ] **Coding standards** (from `~/.claude/CLAUDE.md`):
  - Ruff-clean. All function signatures annotated. Google docstrings on public APIs.
  - Pydantic `BaseModel` fields must use `Field(description=...)`.
  - No `from __future__ import annotations`, no section-divider comments.
  - f-strings only. Keyword args for function calls.
  - Constants in `ALL_CAPS` in `config.py`, not magic numbers.
  - Max 3 positional args per function; group into BaseModel/config if more.
  - One function one thing, ~30 lines max.

---

## Task 0: Commit current dirty state

**Files:** (none — pure git operation)

- [ ] **Step 1: Check status**

Run: `git status --short`
Expected: Shows dirty files (M ... and ?? ...) from previous work on refinement/speedup/crash-recovery.

- [ ] **Step 2: Stage and commit all dirty changes verbatim**

```bash
git add -A
git commit -m "$(cat <<'EOF'
chore: snapshot pre-refactor state

Preserve all in-flight changes (refinement, pipeline speedup, crash recovery)
before the per-type builder refactor begins. The next commits will delete
pipeline.py / discovery.py / classifier.py and replace them with the new
architecture described in docs/superpowers/specs/2026-04-16-per-type-builder-design.md.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
)"
```

Expected: Commit succeeds.

- [ ] **Step 3: Verify clean tree**

Run: `git status --short`
Expected: Empty output.

---

## Task 1: Add `click` and `pyyaml` dependencies

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add runtime deps**

Edit `pyproject.toml`, change the `dependencies` list from:

```toml
dependencies = [
    "httpx>=0.27",
    "pydantic>=2.0",
    "tqdm>=4.66",
]
```

to:

```toml
dependencies = [
    "click>=8.1",
    "httpx>=0.27",
    "pydantic>=2.0",
    "pyyaml>=6.0",
    "tqdm>=4.66",
]
```

- [ ] **Step 2: Install**

Run: `pip install -e '.[dev]'`
Expected: click and pyyaml installed.

- [ ] **Step 3: Verify imports work**

Run: `python -c "import click, yaml; print(click.__version__, yaml.__version__)"`
Expected: Prints versions, no errors.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "chore: add click and pyyaml deps for per-type builder

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

## Task 2: Delete obsolete files

**Files:**
- Delete: `agent_tool_hub/pipeline.py`
- Delete: `agent_tool_hub/discovery.py`
- Delete: `agent_tool_hub/classifier.py`
- Delete: `agent_tool_hub/cli.py` (will be rewritten with click)
- Delete: `agent_tool_hub/__main__.py` (re-added in Task 14)
- Delete: `tests/test_discovery.py`
- Delete: `tests/test_classifier.py`
- Delete: `agent-tools.json` (old mixed output)
- Delete: `extra-repos.txt` (replaced by seeds.yaml)

- [ ] **Step 1: Delete files**

```bash
rm agent_tool_hub/pipeline.py
rm agent_tool_hub/discovery.py
rm agent_tool_hub/classifier.py
rm agent_tool_hub/cli.py
rm agent_tool_hub/__main__.py
rm tests/test_discovery.py
rm tests/test_classifier.py
rm -f agent-tools.json
rm -f extra-repos.txt
```

- [ ] **Step 2: Verify no stale imports remain elsewhere**

Use Grep: search pattern `from agent_tool_hub\.(discovery|classifier|pipeline)` across the entire repo.
Expected: No matches (imports in `filter.py` will be fixed in Task 5).

Note: `filter.py` still imports `from agent_tool_hub.discovery import is_awesome_repo` — this breaks until Task 5 rewrites it. That's fine; tests won't run cleanly until Task 5.

- [ ] **Step 3: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
chore: remove legacy pipeline, discovery, classifier modules

These are replaced by the new content/ + identifiers/ layers in the
per-type builder refactor. filter.py will be rewritten in a follow-up
commit to remove the stale discovery import.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
)"
```

---

## Task 3: Update `config.py` — trim obsolete constants, add new ones

**Files:**
- Modify: `agent_tool_hub/config.py`

- [ ] **Step 1: Rewrite config.py**

Write the full file content:

```python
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
    "repo": 0.5,
}

# Scorer saturation points
RECENCY_DECAY = 0.005
POPULARITY_STAR_WEIGHT = 0.6
POPULARITY_FORK_WEIGHT = 0.4
DESC_QUALITY_MAX_CHARS = 200
TOPIC_RICHNESS_MAX_COUNT = 5
CONTRIBUTOR_SATURATION = 20
FOLLOWER_SATURATION = 10_000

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
SEARCH_PER_PAGE = 100
SEARCH_RATE_LIMIT_BUFFER = 2
CORE_RATE_LIMIT_BUFFER = 50
MAX_RETRIES = 3
REQUEST_TIMEOUT_SECONDS = 15.0
DEFAULT_RETRY_AFTER_SECONDS = 60

# Legacy search knobs (kept because github_client.search_repos still exists
# for ad-hoc use; the new pipeline does NOT call search)
MAX_PAGES_PER_QUERY = 3
SEARCH_DELAY_SECONDS = 2

# URL validation — segments that must NOT appear as owner/repo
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

# Identifier rules — compiled regexes used by identifiers/*
SKILL_PATH_RE = r"^(?:.+/)?skills?/([^/]+)/SKILL\.md$"
SUBAGENT_PATH_RE = r"^(?:.+/)?agents?/([^/]+)\.md$"
COMMAND_PATH_RE = r"^(?:.+/)?commands?/([^/]+)\.md$"
PLUGIN_MANIFEST_PATH_RE = r"^(?:(.+)/)?\.claude-plugin/plugin\.json$"
MARKETPLACE_PATH_RE = r"^(?:(.+)/)?\.claude-plugin/marketplace\.json$"

# Filenames that must never count as subagents/commands
IDENTIFIER_EXCLUDED_NAMES: frozenset[str] = frozenset(
    {"readme", "agents", "contributing", "license", "changelog", "code_of_conduct"}
)

# Hook detection keywords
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
```

- [ ] **Step 2: Verify ruff clean**

Run: `ruff check agent_tool_hub/config.py`
Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add agent_tool_hub/config.py
git commit -m "refactor(config): drop search queries, add identifier constants

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

## Task 4: Update `models.py` — add MCP_SERVER, RepoMetadata, fields on existing models

**Files:**
- Modify: `agent_tool_hub/models.py`
- Modify: `tests/test_models.py`

- [ ] **Step 1: Write failing test**

Edit `tests/test_models.py`, add at the top (keep existing tests):

```python
import pytest

from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    CatalogOutput,
    RepoMetadata,
)


def test_mcp_server_type_exists():
    assert AgentExtensionType.MCP_SERVER.value == "mcp_server"


def test_repo_metadata_minimum_fields():
    repo = RepoMetadata(
        full_name="anthropics/skills",
        name="skills",
        owner="anthropics",
        description="",
        stars=100,
        forks=10,
        license=None,
        language=None,
        updated_at=None,
        created_at=None,
        html_url="https://github.com/anthropics/skills",
    )
    assert repo.default_branch == "main"
    assert repo.topics == []


def test_agent_item_has_identified_from_default():
    item = AgentExtensionItem(
        item_id="tree:anthropics/skills:skills/pdf",
        item_type=AgentExtensionType.SKILL,
        name="pdf",
        description="PDF tools",
        author="anthropics",
        source_url="https://github.com/anthropics/skills/tree/main/skills/pdf",
        repo_full_name="anthropics/skills",
    )
    assert item.identified_from == "direct"


def test_catalog_output_requires_item_type():
    with pytest.raises(ValueError):
        CatalogOutput(version="2026-04-16", total=0, items=[])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_models.py -v`
Expected: FAIL — `MCP_SERVER` does not exist, `RepoMetadata` does not exist, `identified_from` missing, `CatalogOutput` does not require item_type.

- [ ] **Step 3: Rewrite models.py**

Write the full content:

```python
"""Data models for agent tool catalog items."""

from enum import StrEnum

from pydantic import BaseModel, Field


class AgentExtensionType(StrEnum):
    """Structural form of an agent tool."""

    SKILL = "skill"
    SUBAGENT = "subagent"
    COMMAND = "command"
    PLUGIN = "plugin"
    HOOK = "hook"
    MCP_SERVER = "mcp_server"
    REPO = "repo"


class RepoMetadata(BaseModel):
    """Snapshot of GitHub repo metadata used during pipeline runs."""

    full_name: str = Field(description="owner/repo slug")
    name: str = Field(description="Repo name (without owner)")
    owner: str = Field(description="Owner/org login")
    description: str = Field(description="Repo description; empty string if upstream is null")
    stars: int = Field(description="Star count at fetch time")
    forks: int = Field(description="Fork count at fetch time")
    license: str | None = Field(description="SPDX id of the repo's license, if declared")
    language: str | None = Field(description="Primary language as reported by GitHub")
    topics: list[str] = Field(default_factory=list, description="GitHub topic tags")
    updated_at: str | None = Field(description="ISO8601 last push time")
    created_at: str | None = Field(description="ISO8601 creation time")
    html_url: str = Field(description="Canonical GitHub URL")
    default_branch: str = Field(default="main", description="Branch used to build source URLs")


class AgentExtensionItem(BaseModel):
    """A single agent tool discovered from GitHub."""

    item_id: str = Field(description="Unique identifier: {source}:{owner/repo}:{path_or_name}")
    item_type: AgentExtensionType = Field(description="Structural form of the tool")
    name: str = Field(description="Display name of the tool")
    description: str = Field(description="Short description of what it does")
    author: str = Field(description="GitHub owner/org login")
    source_url: str = Field(description="Exact GitHub URL (repo or tree path)")
    repo_full_name: str = Field(description="GitHub owner/repo")
    path_in_repo: str | None = Field(default=None, description="Path within repo for in-repo items")
    identified_from: str = Field(
        default="direct",
        description="Source awesome repo full_name, or 'direct' for seed-listed repos",
    )

    # GitHub metadata
    stars: int = Field(default=0, description="Star count")
    forks: int = Field(default=0, description="Fork count")
    license: str | None = Field(default=None, description="SPDX id")
    language: str | None = Field(default=None, description="Primary language")
    updated_at: str | None = Field(default=None, description="ISO8601 last push time")
    created_at: str | None = Field(default=None, description="ISO8601 creation time")
    topics: list[str] = Field(default_factory=list, description="GitHub topics")
    author_followers: int = Field(default=0, description="Owner follower count")
    contributors_count: int = Field(default=0, description="Repo contributor count")

    # Scoring
    scores: dict[str, float] = Field(
        default_factory=dict, description="Per-dimension score breakdown"
    )
    quality_score: float = Field(default=0.0, description="Weighted composite score 0-100")


class CatalogOutput(BaseModel):
    """Top-level JSON output structure — one file per type."""

    version: str = Field(description="Date stamp YYYY-MM-DD")
    item_type: AgentExtensionType = Field(description="The type this catalog holds")
    total: int = Field(description="Number of items")
    items: list[AgentExtensionItem] = Field(description="All catalog items of this type")
```

- [ ] **Step 4: Run tests — new and existing must pass**

Run: `pytest tests/test_models.py -v`
Expected: All pass.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/models.py tests/test_models.py
git commit -m "feat(models): add MCP_SERVER type, RepoMetadata, identified_from

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
```

---

*Plan continues in next part — tasks 5 through 17.*
