# Agent Tool Hub Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a GitHub-based discovery pipeline that searches for agent tools and outputs a scored JSON catalog (`agent-tools.json`).

**Architecture:** Single-pass async pipeline — search GitHub repos via curated queries, parse awesome repos for additional candidates, scan container repos for in-repo items (skills, hooks, commands, subagents), deduplicate, enrich with GitHub metadata, score across 5 dimensions, and write a flat JSON catalog.

**Tech Stack:** Python 3.13, httpx (async HTTP), pydantic (data models)

---

## File Structure

```
agent_tool_hub/
├── __init__.py          # Package marker
├── __main__.py          # CLI entry point (argparse)
├── models.py            # ItemType enum, ToolItem model, CatalogOutput model
├── config.py            # Search queries, platform keywords, official orgs, constants
├── github_client.py     # Async GitHub API wrapper with rate limiting
├── discovery.py         # Search orchestration, awesome repo parsing, tree scanning
├── classifier.py        # Platform detection, container repo detection
├── dedup.py             # Two-level deduplication
├── scorer.py            # 5-dimension scoring engine
└── pipeline.py          # End-to-end orchestrator

tests/
├── __init__.py
├── test_models.py
├── test_config.py
├── test_classifier.py
├── test_dedup.py
├── test_scorer.py
└── test_discovery.py

# Root files
pyproject.toml           # Modify: add dependencies, entry point
extra-repos.txt          # Create: empty, one owner/repo per line
.github/workflows/update-catalog.yml  # Create: weekly GitHub Action
```

Old directories `catalog/` and `agent-tool-hub/` will be deleted (replaced by `agent_tool_hub/`).

---

### Task 1: Project scaffolding

**Files:**
- Modify: `pyproject.toml`
- Delete: `catalog/`, `agent-tool-hub/`, `main.py`
- Create: `agent_tool_hub/__init__.py`, `tests/__init__.py`, `extra-repos.txt`

- [ ] **Step 1: Delete old code**

```bash
rm -rf catalog/ agent-tool-hub/ main.py
```

- [ ] **Step 2: Update pyproject.toml**

Replace contents of `pyproject.toml` with:

```toml
[project]
name = "agent-tool-hub"
version = "0.1.0"
description = "Discover and catalog high-quality agent tools from GitHub"
readme = "README.md"
requires-python = ">=3.13"
dependencies = [
    "httpx>=0.27",
    "pydantic>=2.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.24",
    "ruff>=0.8",
]

[tool.ruff]
target-version = "py313"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
```

- [ ] **Step 3: Create package markers and extra-repos.txt**

Create `agent_tool_hub/__init__.py`:

```python
"""Agent Tool Hub — discover and catalog agent tools from GitHub."""
```

Create `tests/__init__.py` as an empty file.

Create `extra-repos.txt`:

```text
# Community-contributed repos — one owner/repo per line.
# Submit a PR to add repos that search queries miss.
```

- [ ] **Step 4: Install dependencies**

```bash
pip install -e ".[dev]"
```

- [ ] **Step 5: Verify ruff and pytest work**

```bash
ruff check agent_tool_hub/ && python -m pytest tests/ -v
```

Expected: no lint errors, no tests collected (empty test dir), exit 0.

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "chore: scaffold project with dependencies"
```

---

### Task 2: Data models

**Files:**
- Create: `agent_tool_hub/models.py`
- Create: `tests/test_models.py`

- [ ] **Step 1: Write failing tests for models**

Create `tests/test_models.py`:

```python
from agent_tool_hub.models import CatalogOutput, ItemType, ToolItem


def test_item_type_values():
    assert ItemType.SKILL == "skill"
    assert ItemType.HOOK == "hook"
    assert ItemType.COMMAND == "command"
    assert ItemType.SUBAGENT == "subagent"
    assert ItemType.MCP_SERVER == "mcp-server"
    assert ItemType.REPO == "repo"


def test_tool_item_minimal():
    item = ToolItem(
        item_id="test:owner/repo:name",
        item_type=ItemType.SKILL,
        name="test-skill",
        description="A test skill",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
    )
    assert item.name == "test-skill"
    assert item.author == "owner"
    assert item.stars == 0
    assert item.path_in_repo is None
    assert item.tags == []
    assert item.platforms == []
    assert item.quality_score == 0.0


def test_tool_item_with_metadata():
    item = ToolItem(
        item_id="test:owner/repo:name",
        item_type=ItemType.MCP_SERVER,
        name="postgres-mcp",
        description="PostgreSQL MCP server",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        path_in_repo="servers/postgres",
        stars=5000,
        forks=200,
        license="MIT",
        tags=["postgres", "database"],
        platforms=["claude-code", "cursor"],
        is_official=True,
    )
    assert item.stars == 5000
    assert item.path_in_repo == "servers/postgres"
    assert item.is_official is True


def test_catalog_output():
    item = ToolItem(
        item_id="test:owner/repo:name",
        item_type=ItemType.REPO,
        name="test",
        description="test",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
    )
    catalog = CatalogOutput(
        version="2026-04-13",
        total=1,
        item_types=["repo"],
        items=[item],
    )
    data = catalog.model_dump()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["version"] == "2026-04-13"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_models.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'agent_tool_hub.models'`

- [ ] **Step 3: Implement models**

Create `agent_tool_hub/models.py`:

```python
"""Data models for agent tool catalog items."""

from enum import StrEnum

from pydantic import BaseModel, Field


class ItemType(StrEnum):
    """Structural form of an agent tool."""

    SKILL = "skill"
    HOOK = "hook"
    COMMAND = "command"
    SUBAGENT = "subagent"
    MCP_SERVER = "mcp-server"
    REPO = "repo"


class ToolItem(BaseModel):
    """A single agent tool discovered from GitHub."""

    item_id: str = Field(description="Unique identifier: {source}:{owner/repo}:{path_or_name}")
    item_type: ItemType = Field(description="Structural form of the tool")
    name: str = Field(description="Display name of the tool")
    description: str = Field(description="Short description of what it does")
    author: str = Field(description="GitHub owner/org login")
    source_url: str = Field(description="Exact GitHub URL (repo or tree path)")
    repo_full_name: str = Field(description="GitHub owner/repo")
    path_in_repo: str | None = Field(
        default=None, description="Path within repo for in-repo items"
    )

    # GitHub metadata
    stars: int = 0
    forks: int = 0
    license: str | None = None
    language: str | None = None
    topics: list[str] = Field(default_factory=list)
    pushed_at: str | None = None
    has_readme: bool = False
    open_issues: int = 0
    closed_issues: int = 0
    contributors_count: int = 0
    author_followers: int = 0
    is_official: bool = False

    # Classification
    tags: list[str] = Field(default_factory=list, description="Descriptive keywords")
    platforms: list[str] = Field(
        default_factory=list, description="Compatible agent platforms"
    )

    # Scoring
    scores: dict[str, float] = Field(
        default_factory=dict, description="Per-dimension score breakdown"
    )
    quality_score: float = Field(default=0.0, description="Weighted composite score 0-100")


class CatalogOutput(BaseModel):
    """Top-level JSON output structure."""

    version: str = Field(description="Date stamp YYYY-MM-DD")
    total: int = Field(description="Number of items")
    item_types: list[str] = Field(description="Distinct item types present")
    items: list[ToolItem] = Field(description="All catalog items")
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_models.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 5: Lint**

```bash
ruff check agent_tool_hub/models.py tests/test_models.py
```

- [ ] **Step 6: Commit**

```bash
git add agent_tool_hub/models.py tests/test_models.py
git commit -m "feat: add ToolItem and CatalogOutput data models"
```

---

### Task 3: Configuration constants

**Files:**
- Create: `agent_tool_hub/config.py`
- Create: `tests/test_config.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_config.py`:

```python
from agent_tool_hub.config import (
    CONTAINER_NAME_PATTERNS,
    CORE_QUERIES,
    EXTENDED_QUERIES,
    KNOWN_CONTAINER_REPOS,
    MAX_CONCURRENT_REQUESTS,
    MAX_PAGES_PER_QUERY,
    OFFICIAL_ORGS,
    PLATFORM_KEYWORDS,
    SEARCH_DELAY_SECONDS,
)


def test_core_queries_not_empty():
    assert len(CORE_QUERIES) == 10


def test_extended_queries_not_empty():
    assert len(EXTENDED_QUERIES) == 10


def test_platform_keywords_has_expected_platforms():
    assert "claude-code" in PLATFORM_KEYWORDS
    assert "cursor" in PLATFORM_KEYWORDS
    assert "codex" in PLATFORM_KEYWORDS
    assert "generic" in PLATFORM_KEYWORDS


def test_official_orgs_has_anthropics():
    assert "anthropics" in OFFICIAL_ORGS
    assert "modelcontextprotocol" in OFFICIAL_ORGS


def test_constants_are_reasonable():
    assert MAX_PAGES_PER_QUERY == 3
    assert SEARCH_DELAY_SECONDS == 2
    assert MAX_CONCURRENT_REQUESTS == 10
    assert len(CONTAINER_NAME_PATTERNS) > 0
    assert len(KNOWN_CONTAINER_REPOS) > 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_config.py -v
```

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement config**

Create `agent_tool_hub/config.py`:

```python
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

PLATFORM_KEYWORDS: dict[str, list[str]] = {
    "claude-code": ["claude-code", "claude-skill", "claude-hook"],
    "cursor": ["cursor", "cursor-skill", "cursor-rule"],
    "windsurf": ["windsurf", "windsurf-skill"],
    "codex": ["codex", "codex-skill", "openclaw"],
    "generic": [],
}

OFFICIAL_ORGS = frozenset({
    "anthropics",
    "modelcontextprotocol",
    "openai",
    "microsoft",
    "google",
    "cloudflare",
    "vercel",
})

CONTAINER_NAME_PATTERNS = ["skills", "awesome", "plugins", "hooks", "templates"]

KNOWN_CONTAINER_REPOS = frozenset({
    "anthropics/skills",
    "modelcontextprotocol/servers",
})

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
MAX_CONCURRENT_REQUESTS = 10
RATE_LIMIT_BUFFER = 100
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_config.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/config.py tests/test_config.py
git commit -m "feat: add configuration constants and search queries"
```

---

### Task 4: GitHub API client

**Files:**
- Create: `agent_tool_hub/github_client.py`
- Create: `tests/test_github_client.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_github_client.py`:

```python
import httpx
import pytest

from agent_tool_hub.github_client import GitHubClient


@pytest.fixture
def client():
    return GitHubClient(token="fake-token")


def test_client_headers(client: GitHubClient):
    assert client.headers["Authorization"] == "Bearer fake-token"
    assert "Accept" in client.headers


def test_build_search_url(client: GitHubClient):
    url = client.build_search_url(query="mcp in:topics", page=2)
    assert "q=mcp+in%3Atopics" in url or "q=mcp" in url
    assert "page=2" in url
    assert "per_page=100" in url


def test_parse_repo_data(client: GitHubClient):
    raw = {
        "full_name": "owner/repo",
        "name": "repo",
        "description": "A test repo",
        "html_url": "https://github.com/owner/repo",
        "stargazers_count": 100,
        "forks_count": 10,
        "license": {"spdx_id": "MIT"},
        "language": "Python",
        "topics": ["mcp", "agent"],
        "pushed_at": "2026-04-01T00:00:00Z",
        "has_wiki": True,
        "open_issues_count": 5,
        "owner": {"login": "owner", "type": "Organization"},
    }
    repo = client.parse_repo_data(raw)
    assert repo["full_name"] == "owner/repo"
    assert repo["stars"] == 100
    assert repo["license"] == "MIT"
    assert repo["topics"] == ["mcp", "agent"]


def test_parse_repo_data_no_license(client: GitHubClient):
    raw = {
        "full_name": "owner/repo",
        "name": "repo",
        "description": None,
        "html_url": "https://github.com/owner/repo",
        "stargazers_count": 0,
        "forks_count": 0,
        "license": None,
        "language": None,
        "topics": [],
        "pushed_at": None,
        "has_wiki": False,
        "open_issues_count": 0,
        "owner": {"login": "owner", "type": "User"},
    }
    repo = client.parse_repo_data(raw)
    assert repo["license"] is None
    assert repo["description"] == ""
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_github_client.py -v
```

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement GitHub client**

Create `agent_tool_hub/github_client.py`:

```python
"""Async GitHub API client with rate limiting."""

import asyncio
import logging
import os
import subprocess
import time
from urllib.parse import quote_plus

import httpx

from agent_tool_hub.config import (
    MAX_CONCURRENT_REQUESTS,
    MAX_PAGES_PER_QUERY,
    RATE_LIMIT_BUFFER,
    SEARCH_DELAY_SECONDS,
)

logger = logging.getLogger(__name__)

API_BASE = "https://api.github.com"


def resolve_token() -> str:
    """Resolve GitHub token from env or gh CLI."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise RuntimeError(
            "GITHUB_TOKEN env var not set and 'gh auth token' failed. "
            "Set GITHUB_TOKEN or install/authenticate the GitHub CLI."
        ) from exc


class GitHubClient:
    """Async GitHub API client with rate limit tracking."""

    def __init__(self, token: str):
        self.token = token
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._rate_remaining: int | None = None
        self._rate_reset: float | None = None
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    def build_search_url(self, query: str, page: int = 1) -> str:
        """Build a GitHub search/repositories URL."""
        encoded = quote_plus(query)
        return (
            f"{API_BASE}/search/repositories"
            f"?q={encoded}&per_page=100&page={page}&sort=stars&order=desc"
        )

    def parse_repo_data(self, raw: dict) -> dict:
        """Extract relevant fields from a raw GitHub repo API response."""
        license_info = raw.get("license")
        return {
            "full_name": raw["full_name"],
            "name": raw["name"],
            "description": raw.get("description") or "",
            "html_url": raw["html_url"],
            "stars": raw.get("stargazers_count", 0),
            "forks": raw.get("forks_count", 0),
            "license": license_info.get("spdx_id") if license_info else None,
            "language": raw.get("language"),
            "topics": raw.get("topics", []),
            "pushed_at": raw.get("pushed_at"),
            "open_issues": raw.get("open_issues_count", 0),
            "owner_login": raw["owner"]["login"],
            "owner_type": raw["owner"]["type"],
        }

    async def _check_rate_limit(self) -> None:
        """Sleep if we're close to the rate limit."""
        if self._rate_remaining is not None and self._rate_remaining < RATE_LIMIT_BUFFER:
            wait = max(0, (self._rate_reset or 0) - time.time()) + 1
            logger.warning(f"Rate limit low ({self._rate_remaining}), sleeping {wait:.0f}s")
            await asyncio.sleep(wait)

    def _update_rate_limit(self, response: httpx.Response) -> None:
        """Update rate limit tracking from response headers."""
        remaining = response.headers.get("X-RateLimit-Remaining")
        reset = response.headers.get("X-RateLimit-Reset")
        if remaining is not None:
            self._rate_remaining = int(remaining)
        if reset is not None:
            self._rate_reset = float(reset)

    async def get(self, url: str, *, client: httpx.AsyncClient) -> httpx.Response | None:
        """Make a rate-limited GET request. Returns None on 404."""
        async with self._semaphore:
            await self._check_rate_limit()
            try:
                response = await client.get(url, headers=self.headers, timeout=15.0)
                self._update_rate_limit(response)
                if response.status_code == 404:
                    return None
                if response.status_code == 403:
                    logger.warning(f"403 Forbidden: {url}")
                    await self._check_rate_limit()
                    return None
                response.raise_for_status()
                return response
            except httpx.HTTPError as exc:
                logger.warning(f"HTTP error for {url}: {exc}")
                return None

    async def search_repos(self, query: str, *, client: httpx.AsyncClient) -> list[dict]:
        """Search GitHub repos. Returns parsed repo dicts across all pages."""
        all_repos = []
        for page in range(1, MAX_PAGES_PER_QUERY + 1):
            url = self.build_search_url(query=query, page=page)
            response = await self.get(url, client=client)
            if response is None:
                break
            data = response.json()
            items = data.get("items", [])
            if not items:
                break
            for raw in items:
                all_repos.append(self.parse_repo_data(raw))
            if len(items) < 100:
                break
            await asyncio.sleep(SEARCH_DELAY_SECONDS)
        return all_repos

    async def fetch_repo(self, full_name: str, *, client: httpx.AsyncClient) -> dict | None:
        """Fetch a single repo's metadata."""
        url = f"{API_BASE}/repos/{full_name}"
        response = await self.get(url, client=client)
        if response is None:
            return None
        return self.parse_repo_data(response.json())

    async def fetch_tree(self, full_name: str, *, client: httpx.AsyncClient) -> list[dict] | None:
        """Fetch the full Git tree (recursive) for a repo's default branch."""
        url = f"{API_BASE}/repos/{full_name}/git/trees/HEAD?recursive=1"
        response = await self.get(url, client=client)
        if response is None:
            return None
        return response.json().get("tree", [])

    async def fetch_readme(self, full_name: str, *, client: httpx.AsyncClient) -> str | None:
        """Fetch a repo's README content as text."""
        url = f"{API_BASE}/repos/{full_name}/readme"
        async with self._semaphore:
            await self._check_rate_limit()
            try:
                response = await client.get(
                    url,
                    headers={**self.headers, "Accept": "application/vnd.github.raw+json"},
                    timeout=15.0,
                )
                self._update_rate_limit(response)
                if response.status_code != 200:
                    return None
                return response.text
            except httpx.HTTPError:
                return None

    async def fetch_user(self, username: str, *, client: httpx.AsyncClient) -> dict | None:
        """Fetch a GitHub user's profile (for followers count)."""
        url = f"{API_BASE}/users/{username}"
        response = await self.get(url, client=client)
        if response is None:
            return None
        data = response.json()
        return {
            "login": data.get("login"),
            "followers": data.get("followers", 0),
        }

    async def fetch_contributors_count(
        self, full_name: str, *, client: httpx.AsyncClient
    ) -> int:
        """Fetch contributor count for a repo (first page, per_page=1, check Link header)."""
        url = f"{API_BASE}/repos/{full_name}/contributors?per_page=1&anon=true"
        response = await self.get(url, client=client)
        if response is None:
            return 0
        link = response.headers.get("Link", "")
        if 'rel="last"' in link:
            import re

            match = re.search(r'page=(\d+)>; rel="last"', link)
            if match:
                return int(match.group(1))
        return len(response.json())
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_github_client.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/github_client.py tests/test_github_client.py
git commit -m "feat: add async GitHub API client with rate limiting"
```

---

### Task 5: Classifier (platform detection + container detection)

**Files:**
- Create: `agent_tool_hub/classifier.py`
- Create: `tests/test_classifier.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_classifier.py`:

```python
from agent_tool_hub.classifier import detect_platforms, is_container_repo
from agent_tool_hub.models import ItemType


def test_mcp_server_gets_all_platforms():
    platforms = detect_platforms(
        item_type=ItemType.MCP_SERVER,
        name="postgres-mcp",
        description="A postgres MCP server",
        topics=["mcp"],
    )
    assert "claude-code" in platforms
    assert "cursor" in platforms
    assert "codex" in platforms


def test_claude_skill_detected():
    platforms = detect_platforms(
        item_type=ItemType.SKILL,
        name="claude-skill-test",
        description="A claude-code skill",
        topics=["claude-code"],
    )
    assert "claude-code" in platforms


def test_cursor_skill_detected():
    platforms = detect_platforms(
        item_type=ItemType.SKILL,
        name="cursor-rule-set",
        description="Rules for cursor",
        topics=["cursor"],
    )
    assert "cursor" in platforms


def test_no_platform_gets_generic():
    platforms = detect_platforms(
        item_type=ItemType.REPO,
        name="my-tool",
        description="A generic tool",
        topics=[],
    )
    assert platforms == ["generic"]


def test_is_container_repo_by_name():
    assert is_container_repo("anthropics/skills") is True
    assert is_container_repo("someone/awesome-mcp-servers") is True
    assert is_container_repo("someone/my-plugins") is True


def test_is_container_repo_known():
    assert is_container_repo("modelcontextprotocol/servers") is True


def test_not_container_repo():
    assert is_container_repo("someone/my-mcp-server") is False
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_classifier.py -v
```

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement classifier**

Create `agent_tool_hub/classifier.py`:

```python
"""Platform detection and container repo classification."""

from agent_tool_hub.config import (
    CONTAINER_NAME_PATTERNS,
    KNOWN_CONTAINER_REPOS,
    PLATFORM_KEYWORDS,
)
from agent_tool_hub.models import ItemType

ALL_AGENT_PLATFORMS = [p for p in PLATFORM_KEYWORDS if p != "generic"]


def detect_platforms(
    item_type: ItemType,
    name: str,
    description: str,
    topics: list[str],
) -> list[str]:
    """Infer compatible agent platforms from item metadata."""
    if item_type == ItemType.MCP_SERVER:
        return list(ALL_AGENT_PLATFORMS)

    searchable = f"{name} {description} {' '.join(topics)}".lower()
    matched = []
    for platform, keywords in PLATFORM_KEYWORDS.items():
        if platform == "generic":
            continue
        for keyword in keywords:
            if keyword in searchable:
                matched.append(platform)
                break

    return matched if matched else ["generic"]


def is_container_repo(full_name: str) -> bool:
    """Check if a repo is a container (hosts multiple items inside)."""
    if full_name in KNOWN_CONTAINER_REPOS:
        return True
    repo_name = full_name.split("/")[-1].lower()
    return any(pattern in repo_name for pattern in CONTAINER_NAME_PATTERNS)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_classifier.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/classifier.py tests/test_classifier.py
git commit -m "feat: add platform detection and container repo classification"
```

---

### Task 6: Deduplication

**Files:**
- Create: `agent_tool_hub/dedup.py`
- Create: `tests/test_dedup.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_dedup.py`:

```python
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.models import ItemType, ToolItem


def _make_item(
    name: str,
    repo: str = "owner/repo",
    item_type: ItemType = ItemType.SKILL,
    stars: int = 0,
    description: str = "desc",
    tags: list[str] | None = None,
) -> ToolItem:
    return ToolItem(
        item_id=f"test:{repo}:{name}",
        item_type=item_type,
        name=name,
        description=description,
        author=repo.split("/")[0],
        source_url=f"https://github.com/{repo}",
        repo_full_name=repo,
        stars=stars,
        tags=tags or [],
    )


def test_no_duplicates():
    items = [_make_item("a"), _make_item("b")]
    result = deduplicate(items)
    assert len(result) == 2


def test_within_repo_dedup():
    items = [
        _make_item("my-skill", repo="owner/repo"),
        _make_item("my-skill", repo="owner/repo"),
    ]
    result = deduplicate(items)
    assert len(result) == 1


def test_cross_repo_dedup_keeps_higher_stars():
    items = [
        _make_item("my-skill", repo="fork/repo", stars=10),
        _make_item("my-skill", repo="original/repo", stars=500),
    ]
    result = deduplicate(items)
    assert len(result) == 1
    assert result[0].repo_full_name == "original/repo"


def test_cross_repo_dedup_merges_tags():
    items = [
        _make_item("my-skill", repo="a/repo", stars=100, tags=["tag-a"]),
        _make_item("my-skill", repo="b/repo", stars=10, tags=["tag-b"]),
    ]
    result = deduplicate(items)
    assert len(result) == 1
    assert "tag-a" in result[0].tags
    assert "tag-b" in result[0].tags


def test_normalization_strips_hyphens():
    items = [
        _make_item("my-skill", repo="owner/repo"),
        _make_item("my_skill", repo="owner/repo"),
    ]
    result = deduplicate(items)
    assert len(result) == 1


def test_different_types_not_deduped():
    items = [
        _make_item("test", item_type=ItemType.SKILL),
        _make_item("test", item_type=ItemType.HOOK),
    ]
    result = deduplicate(items)
    assert len(result) == 2
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_dedup.py -v
```

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement dedup**

Create `agent_tool_hub/dedup.py`:

```python
"""Two-level deduplication for catalog items."""

import re
from collections import defaultdict

from agent_tool_hub.models import ToolItem


def _normalize_name(name: str) -> str:
    """Normalize a name for dedup comparison."""
    name = name.lower()
    name = re.sub(r"[-_]+", "", name)
    name = re.sub(r"\s+", "", name)
    return name


def deduplicate(items: list[ToolItem]) -> list[ToolItem]:
    """Two-level dedup: within-repo then cross-repo."""
    # Level 1: Within-repo dedup
    seen_within: dict[tuple[str, str, str], ToolItem] = {}
    for item in items:
        key = (_normalize_name(item.name), item.item_type, item.repo_full_name)
        existing = seen_within.get(key)
        if existing is None or len(item.description) > len(existing.description):
            seen_within[key] = item

    # Level 2: Cross-repo dedup
    groups: dict[tuple[str, str], list[ToolItem]] = defaultdict(list)
    for item in seen_within.values():
        key = (_normalize_name(item.name), item.item_type)
        groups[key].append(item)

    result = []
    for group in groups.values():
        group.sort(key=lambda x: x.stars, reverse=True)
        winner = group[0]
        merged_tags = set(winner.tags)
        for other in group[1:]:
            merged_tags.update(other.tags)
        winner.tags = sorted(merged_tags)
        result.append(winner)

    return result
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_dedup.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/dedup.py tests/test_dedup.py
git commit -m "feat: add two-level deduplication"
```

---

### Task 7: Scorer

**Files:**
- Create: `agent_tool_hub/scorer.py`
- Create: `tests/test_scorer.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_scorer.py`:

```python
from agent_tool_hub.models import ItemType, ToolItem
from agent_tool_hub.scorer import score_items


def _make_item(**overrides) -> ToolItem:
    defaults = {
        "item_id": "test:owner/repo:name",
        "item_type": ItemType.SKILL,
        "name": "test",
        "description": "A well-described test tool for agent automation",
        "author": "owner",
        "source_url": "https://github.com/owner/repo",
        "repo_full_name": "owner/repo",
        "stars": 100,
        "forks": 10,
        "pushed_at": "2026-04-12T00:00:00Z",
        "has_readme": True,
        "license": "MIT",
    }
    defaults.update(overrides)
    return ToolItem(**defaults)


def test_score_items_populates_quality_score():
    items = [_make_item()]
    scored = score_items(items)
    assert scored[0].quality_score > 0
    assert scored[0].quality_score <= 100


def test_score_items_populates_dimension_scores():
    items = [_make_item()]
    scored = score_items(items)
    assert "popularity" in scored[0].scores
    assert "recency" in scored[0].scores
    assert "relevance" in scored[0].scores
    assert "maintenance" in scored[0].scores
    assert "credibility" in scored[0].scores


def test_higher_stars_higher_popularity():
    low = _make_item(stars=10, item_id="test:a/a:a")
    high = _make_item(stars=10000, item_id="test:b/b:b")
    scored = score_items([low, high])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:b/b:b"].scores["popularity"] > by_id["test:a/a:a"].scores["popularity"]


def test_recent_pushes_score_higher():
    old = _make_item(pushed_at="2024-01-01T00:00:00Z", item_id="test:a/a:a")
    new = _make_item(pushed_at="2026-04-12T00:00:00Z", item_id="test:b/b:b")
    scored = score_items([old, new])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:b/b:b"].scores["recency"] > by_id["test:a/a:a"].scores["recency"]


def test_official_boosts_credibility():
    normal = _make_item(is_official=False, item_id="test:a/a:a")
    official = _make_item(is_official=True, author_followers=1000, item_id="test:b/b:b")
    scored = score_items([normal, official])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:b/b:b"].scores["credibility"] > by_id["test:a/a:a"].scores["credibility"]


def test_skill_type_scores_higher_relevance_than_repo():
    skill = _make_item(item_type=ItemType.SKILL, item_id="test:a/a:a")
    repo = _make_item(item_type=ItemType.REPO, item_id="test:b/b:b")
    scored = score_items([skill, repo])
    by_id = {i.item_id: i for i in scored}
    assert by_id["test:a/a:a"].scores["relevance"] > by_id["test:b/b:b"].scores["relevance"]


def test_no_pushed_at_gets_zero_recency():
    item = _make_item(pushed_at=None)
    scored = score_items([item])
    assert scored[0].scores["recency"] == 0.0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_scorer.py -v
```

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement scorer**

Create `agent_tool_hub/scorer.py`:

```python
"""5-dimension scoring engine for agent tools."""

import math
from datetime import UTC, datetime

from agent_tool_hub.config import SCORING_WEIGHTS, TYPE_RELEVANCE_BONUS
from agent_tool_hub.models import ToolItem

RECENCY_DECAY = 0.005


def _popularity(item: ToolItem, max_stars: int, max_forks: int) -> float:
    """Log-normalized star and fork score."""
    star_score = math.log1p(item.stars) / math.log1p(max_stars) if max_stars > 0 else 0
    fork_score = math.log1p(item.forks) / math.log1p(max_forks) if max_forks > 0 else 0
    return 0.6 * star_score + 0.4 * fork_score


def _recency(item: ToolItem) -> float:
    """Exponential decay on push age."""
    if not item.pushed_at:
        return 0.0
    try:
        pushed = datetime.fromisoformat(item.pushed_at.replace("Z", "+00:00"))
        age_days = (datetime.now(tz=UTC) - pushed).days
        return math.exp(-RECENCY_DECAY * max(age_days, 0))
    except (ValueError, TypeError):
        return 0.0


def _relevance(item: ToolItem) -> float:
    """Item type bonus + description quality + topic richness."""
    type_bonus = TYPE_RELEVANCE_BONUS.get(item.item_type.value, 0.5)
    desc_quality = min(len(item.description) / 200, 1.0)
    topic_richness = min(len(item.topics) / 5, 1.0)
    return 0.5 * type_bonus + 0.3 * desc_quality + 0.2 * topic_richness


def _maintenance(item: ToolItem) -> float:
    """License, README, issue health, contributors."""
    has_license = 1.0 if item.license else 0.0
    has_readme = 1.0 if item.has_readme else 0.0
    total_issues = item.closed_issues + item.open_issues
    issue_health = item.closed_issues / max(total_issues, 1)
    contributor_score = min(math.log1p(item.contributors_count) / math.log1p(20), 1.0)
    return 0.25 * has_license + 0.25 * has_readme + 0.25 * issue_health + 0.25 * contributor_score


def _credibility(item: ToolItem) -> float:
    """Author followers + official org bonus."""
    follower_score = min(math.log1p(item.author_followers) / math.log1p(10000), 1.0)
    official_bonus = 1.0 if item.is_official else 0.0
    return 0.6 * follower_score + 0.4 * official_bonus


def score_items(items: list[ToolItem]) -> list[ToolItem]:
    """Score all items across 5 dimensions. Mutates and returns items."""
    if not items:
        return items

    max_stars = max(i.stars for i in items)
    max_forks = max(i.forks for i in items)

    for item in items:
        scores = {
            "popularity": _popularity(item, max_stars=max_stars, max_forks=max_forks),
            "recency": _recency(item),
            "relevance": _relevance(item),
            "maintenance": _maintenance(item),
            "credibility": _credibility(item),
        }
        item.scores = scores
        item.quality_score = round(
            sum(scores[dim] * weight for dim, weight in SCORING_WEIGHTS.items()) * 100,
            1,
        )

    return items
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_scorer.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/scorer.py tests/test_scorer.py
git commit -m "feat: add 5-dimension scoring engine"
```

---

### Task 8: Discovery (search + awesome parsing + tree scanning)

**Files:**
- Create: `agent_tool_hub/discovery.py`
- Create: `tests/test_discovery.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_discovery.py`:

```python
import re

from agent_tool_hub.discovery import (
    extract_github_repos_from_readme,
    extract_items_from_tree,
    is_awesome_repo,
)
from agent_tool_hub.models import ItemType


def test_is_awesome_repo():
    assert is_awesome_repo("awesome-mcp-servers") is True
    assert is_awesome_repo("awesome-agent-skills") is True
    assert is_awesome_repo("my-mcp-server") is False
    assert is_awesome_repo("not-awesome") is False


def test_extract_github_repos_from_readme():
    readme = """
    # Awesome MCP Servers
    - [Postgres](https://github.com/owner/postgres-mcp) - A postgres MCP server
    - [Redis](https://github.com/other/redis-mcp) - Redis support
    - Not a link: https://example.com
    - [Duplicate](https://github.com/owner/postgres-mcp)
    """
    repos = extract_github_repos_from_readme(readme)
    assert "owner/postgres-mcp" in repos
    assert "other/redis-mcp" in repos
    assert len(repos) == 2  # deduped


def test_extract_github_repos_filters_non_repo_urls():
    readme = """
    https://github.com/owner/repo
    https://github.com/owner/repo/issues
    https://github.com/owner/repo/blob/main/file.py
    https://github.com/orgs/anthropics
    """
    repos = extract_github_repos_from_readme(readme)
    assert "owner/repo" in repos
    assert len(repos) == 1


def test_extract_items_from_tree_skills():
    tree = [
        {"path": "skills/my-skill/SKILL.md", "type": "blob"},
        {"path": "skills/my-skill/helper.py", "type": "blob"},
        {"path": "skills/other-skill/SKILL.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 2
    assert all(i.item_type == ItemType.SKILL for i in items)
    assert items[0].path_in_repo == "skills/my-skill"
    assert "tree/main/skills/my-skill" in items[0].source_url


def test_extract_items_from_tree_hooks():
    tree = [
        {"path": "hooks/pre-commit.json", "type": "blob"},
        {"path": "hooks/lint.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 2
    assert all(i.item_type == ItemType.HOOK for i in items)


def test_extract_items_from_tree_commands():
    tree = [
        {"path": "commands/deploy.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 1
    assert items[0].item_type == ItemType.COMMAND


def test_extract_items_from_tree_agents():
    tree = [
        {"path": "agents/researcher.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 1
    assert items[0].item_type == ItemType.SUBAGENT


def test_extract_items_from_tree_empty():
    tree = [
        {"path": "src/main.py", "type": "blob"},
        {"path": "README.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_discovery.py -v
```

Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement discovery**

Create `agent_tool_hub/discovery.py`:

```python
"""Search orchestration, awesome repo parsing, and tree scanning."""

import asyncio
import logging
import re

import httpx

from agent_tool_hub.classifier import detect_platforms, is_container_repo
from agent_tool_hub.config import (
    CORE_QUERIES,
    EXTENDED_QUERIES,
    OFFICIAL_ORGS,
    SEARCH_DELAY_SECONDS,
)
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import ItemType, ToolItem

logger = logging.getLogger(__name__)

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


def extract_github_repos_from_readme(readme_text: str) -> list[str]:
    """Extract unique owner/repo pairs from GitHub URLs in README text."""
    matches = GITHUB_REPO_PATTERN.findall(readme_text)
    seen = set()
    result = []
    for full_name in matches:
        full_name = full_name.rstrip("/.)")
        if "/" not in full_name:
            continue
        owner, repo = full_name.split("/", 1)
        if repo in ("issues", "pulls", "blob", "tree", "wiki", "releases", "actions"):
            continue
        if full_name not in seen:
            seen.add(full_name)
            result.append(full_name)
    return result


def extract_items_from_tree(
    tree: list[dict],
    repo_full_name: str,
    repo_html_url: str,
    default_branch: str = "main",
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
                # Skill is directory-level; deduplicate by directory
                skill_dir = path.rsplit("/SKILL.md", 1)[0]
                if skill_dir in found_skills:
                    continue
                found_skills.add(skill_dir)
                item_path = skill_dir
            else:
                item_path = path
                name = name.split(".")[0]  # strip extension

            source_url = f"{repo_html_url}/tree/{default_branch}/{item_path}"
            platforms = detect_platforms(
                item_type=item_type,
                name=name,
                description="",
                topics=[],
            )

            items.append(ToolItem(
                item_id=f"tree:{repo_full_name}:{item_path}",
                item_type=item_type,
                name=name,
                description="",
                author=repo_full_name.split("/")[0],
                source_url=source_url,
                repo_full_name=repo_full_name,
                path_in_repo=item_path,
                platforms=platforms,
            ))
            break

    return items


def _repo_to_item(repo: dict) -> ToolItem:
    """Convert a parsed repo dict to a standalone ToolItem."""
    full_name = repo["full_name"]
    owner = repo["owner_login"]
    name = repo["name"]
    description = repo["description"]
    topics = repo["topics"]

    # Determine item_type from topics/name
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

    platforms = detect_platforms(
        item_type=item_type,
        name=name,
        description=description,
        topics=topics,
    )

    is_official = owner.lower() in {o.lower() for o in OFFICIAL_ORGS}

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
        pushed_at=repo["pushed_at"],
        open_issues=repo["open_issues"],
        tags=list(topics),
        platforms=platforms,
        is_official=is_official,
    )


async def discover_repos(
    gh: GitHubClient,
    *,
    client: httpx.AsyncClient,
) -> list[dict]:
    """Run all search queries and collect unique repos."""
    all_queries = CORE_QUERIES + EXTENDED_QUERIES
    seen: dict[str, dict] = {}

    for query in all_queries:
        logger.info(f"Searching: {query}")
        repos = await gh.search_repos(query, client=client)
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
    *,
    client: httpx.AsyncClient,
) -> list[dict]:
    """Parse awesome repos' READMEs to discover additional repos."""
    awesome_repos = [r for r in repos if is_awesome_repo(r["name"])]
    logger.info(f"Found {len(awesome_repos)} awesome repos to parse")

    extra_full_names: set[str] = set()
    known_full_names = {r["full_name"] for r in repos}

    for repo in awesome_repos:
        readme = await gh.fetch_readme(repo["full_name"], client=client)
        if readme is None:
            continue
        linked = extract_github_repos_from_readme(readme)
        for full_name in linked:
            if full_name not in known_full_names:
                extra_full_names.add(full_name)

    logger.info(f"Awesome repos yielded {len(extra_full_names)} new repos")

    extra_repos = []
    for full_name in extra_full_names:
        fetched = await gh.fetch_repo(full_name, client=client)
        if fetched is not None:
            extra_repos.append(fetched)

    return extra_repos


def load_extra_repos(path: str = "extra-repos.txt") -> list[str]:
    """Load community-contributed repos from extra-repos.txt."""
    try:
        with open(path) as f:
            lines = f.readlines()
    except FileNotFoundError:
        return []
    result = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            result.append(line)
    return result


async def discover_extra_repos(
    gh: GitHubClient,
    extra_names: list[str],
    known: set[str],
    *,
    client: httpx.AsyncClient,
) -> list[dict]:
    """Fetch metadata for community-contributed repos not already known."""
    new_repos = []
    for full_name in extra_names:
        if full_name in known:
            continue
        fetched = await gh.fetch_repo(full_name, client=client)
        if fetched is not None:
            new_repos.append(fetched)
    return new_repos


async def scan_container_repos(
    gh: GitHubClient,
    repos: list[dict],
    *,
    client: httpx.AsyncClient,
) -> list[ToolItem]:
    """Scan container repos' trees to extract in-repo items."""
    container_repos = [r for r in repos if is_container_repo(r["full_name"])]
    logger.info(f"Scanning {len(container_repos)} container repos")

    all_items: list[ToolItem] = []
    for repo in container_repos:
        tree = await gh.fetch_tree(repo["full_name"], client=client)
        if tree is None:
            continue
        items = extract_items_from_tree(
            tree=tree,
            repo_full_name=repo["full_name"],
            repo_html_url=repo["html_url"],
        )
        # Inherit repo metadata into items
        for item in items:
            item.stars = repo["stars"]
            item.forks = repo["forks"]
            item.license = repo["license"]
            item.language = repo["language"]
            item.topics = repo["topics"]
            item.pushed_at = repo["pushed_at"]
            item.tags = list(repo["topics"])
            owner = repo["owner_login"]
            item.is_official = owner.lower() in {o.lower() for o in OFFICIAL_ORGS}
        all_items.extend(items)

    logger.info(f"Tree scanning found {len(all_items)} in-repo items")
    return all_items
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_discovery.py -v
```

Expected: all 8 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/discovery.py tests/test_discovery.py
git commit -m "feat: add discovery with search, awesome parsing, and tree scanning"
```

---

### Task 9: Pipeline orchestrator

**Files:**
- Create: `agent_tool_hub/pipeline.py`

- [ ] **Step 1: Implement pipeline**

Create `agent_tool_hub/pipeline.py`:

```python
"""End-to-end pipeline orchestrator."""

import asyncio
import json
import logging
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_tool_hub.config import OFFICIAL_ORGS
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.discovery import (
    discover_extra_repos,
    discover_from_awesome,
    discover_repos,
    load_extra_repos,
    scan_container_repos,
)
from agent_tool_hub.discovery import _repo_to_item
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import CatalogOutput, ToolItem
from agent_tool_hub.scorer import score_items

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT = Path("agent-tools.json")


async def _enrich_items(
    gh: GitHubClient,
    items: list[ToolItem],
    *,
    client: httpx.AsyncClient,
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    # Group by repo to avoid duplicate API calls
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    # Fetch contributors per repo
    for full_name, repo_group in repo_items.items():
        count = await gh.fetch_contributors_count(full_name, client=client)
        for item in repo_group:
            item.contributors_count = count
        item_sample = repo_group[0]
        if not item_sample.has_readme:
            readme = await gh.fetch_readme(full_name, client=client)
            has_readme = readme is not None
            for item in repo_group:
                item.has_readme = has_readme

    # Fetch author followers (dedup by owner)
    seen_owners: dict[str, int] = {}
    for item in items:
        owner = item.repo_full_name.split("/")[0]
        if owner not in seen_owners:
            user = await gh.fetch_user(owner, client=client)
            seen_owners[owner] = user["followers"] if user else 0
        item.author_followers = seen_owners[owner]

    return items


async def run_pipeline(
    output_path: Path = DEFAULT_OUTPUT,
    extra_repos_path: str = "extra-repos.txt",
) -> list[ToolItem]:
    """Execute the full discovery-to-catalog pipeline."""
    from agent_tool_hub.github_client import resolve_token

    token = resolve_token()
    gh = GitHubClient(token=token)

    async with httpx.AsyncClient() as client:
        # 1. Search GitHub
        repos = await discover_repos(gh, client=client)

        # 2. Parse awesome repos for additional candidates
        awesome_repos = await discover_from_awesome(gh, repos, client=client)
        repos.extend(awesome_repos)

        # 3. Load community-contributed repos
        extra_names = load_extra_repos(extra_repos_path)
        known = {r["full_name"] for r in repos}
        extra = await discover_extra_repos(gh, extra_names, known, client=client)
        repos.extend(extra)

        # 4. Convert standalone repos to items
        standalone_items = [_repo_to_item(r) for r in repos]

        # 5. Scan container repos for in-repo items
        tree_items = await scan_container_repos(gh, repos, client=client)

        # 6. Combine
        all_items = standalone_items + tree_items
        logger.info(f"Total items before dedup: {len(all_items)}")

        # 7. Deduplicate
        all_items = deduplicate(all_items)
        logger.info(f"Items after dedup: {len(all_items)}")

        # 8. Enrich
        all_items = await _enrich_items(gh, all_items, client=client)

        # 9. Score
        all_items = score_items(all_items)

        # 10. Sort by quality score
        all_items.sort(key=lambda x: x.quality_score, reverse=True)

        # 11. Write catalog
        _write_catalog(all_items, output_path)

    return all_items


def _write_catalog(items: list[ToolItem], output_path: Path) -> None:
    """Write items to JSON catalog file."""
    item_types = sorted({i.item_type.value for i in items})
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).strftime("%Y-%m-%d"),
        total=len(items),
        item_types=item_types,
        items=items,
    )
    output_path.write_text(
        json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False) + "\n"
    )
    logger.info(f"Wrote {len(items)} items to {output_path}")


def print_stats(items: list[ToolItem]) -> None:
    """Print distribution statistics."""
    type_counts = Counter(i.item_type.value for i in items)
    platform_counts: Counter[str] = Counter()
    for item in items:
        for p in item.platforms:
            platform_counts[p] += 1

    tier_counts: Counter[str] = Counter()
    for item in items:
        if item.quality_score >= 90:
            tier_counts["Excellent (90-100)"] += 1
        elif item.quality_score >= 75:
            tier_counts["Good (75-89)"] += 1
        elif item.quality_score >= 60:
            tier_counts["Fair (60-74)"] += 1
        elif item.quality_score >= 40:
            tier_counts["Risky (40-59)"] += 1
        else:
            tier_counts["Poor (<40)"] += 1

    print(f"\n{'='*50}")
    print(f"Agent Tool Hub — {len(items)} items")
    print(f"{'='*50}")

    print("\nBy item type:")
    for t, count in type_counts.most_common():
        print(f"  {t:15} {count:5}")

    print("\nBy platform:")
    for p, count in platform_counts.most_common():
        print(f"  {p:15} {count:5}")

    print("\nBy quality tier:")
    for tier in ["Excellent (90-100)", "Good (75-89)", "Fair (60-74)", "Risky (40-59)", "Poor (<40)"]:
        print(f"  {tier:20} {tier_counts.get(tier, 0):5}")

    print()
```

- [ ] **Step 2: Commit**

```bash
git add agent_tool_hub/pipeline.py
git commit -m "feat: add pipeline orchestrator"
```

---

### Task 10: CLI entry point

**Files:**
- Create: `agent_tool_hub/__main__.py`

- [ ] **Step 1: Implement CLI**

Create `agent_tool_hub/__main__.py`:

```python
"""CLI entry point for agent-tool-hub."""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from agent_tool_hub.pipeline import DEFAULT_OUTPUT, print_stats, run_pipeline


def main() -> None:
    """Parse arguments and run the pipeline."""
    parser = argparse.ArgumentParser(
        prog="agent-tool-hub",
        description="Discover and catalog agent tools from GitHub",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output JSON file path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print item type/platform/tier distribution after building",
    )
    parser.add_argument(
        "--extra-repos",
        type=str,
        default="extra-repos.txt",
        help="Path to extra-repos.txt file (default: extra-repos.txt)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        items = asyncio.run(
            run_pipeline(
                output_path=args.output,
                extra_repos_path=args.extra_repos,
            )
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.stats:
        print_stats(items)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify CLI help works**

```bash
python -m agent_tool_hub --help
```

Expected: prints usage info with `--output`, `--stats`, `--extra-repos`, `-v` flags.

- [ ] **Step 3: Commit**

```bash
git add agent_tool_hub/__main__.py
git commit -m "feat: add CLI entry point"
```

---

### Task 11: GitHub Actions workflow

**Files:**
- Create: `.github/workflows/update-catalog.yml`

- [ ] **Step 1: Create workflow**

Create `.github/workflows/update-catalog.yml`:

```yaml
name: Update Catalog

on:
  schedule:
    - cron: "0 0 * * 0"  # Weekly on Sunday
  workflow_dispatch: {}

jobs:
  update:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"

      - name: Install dependencies
        run: pip install -e .

      - name: Build catalog
        run: python -m agent_tool_hub --output agent-tools.json --stats -v
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

      - name: Commit updated catalog
        uses: stefanzweifel/git-auto-commit-action@v5
        with:
          commit_message: "chore: update agent-tools.json catalog"
          file_pattern: agent-tools.json
```

- [ ] **Step 2: Commit**

```bash
mkdir -p .github/workflows
git add .github/workflows/update-catalog.yml
git commit -m "ci: add weekly catalog update workflow"
```

---

### Task 12: Integration test (end-to-end dry run)

**Files:**
- None (manual verification)

- [ ] **Step 1: Run linter on all code**

```bash
ruff check agent_tool_hub/ tests/
```

Expected: no errors.

- [ ] **Step 2: Run all unit tests**

```bash
python -m pytest tests/ -v
```

Expected: all tests pass.

- [ ] **Step 3: Run the pipeline with real GitHub token**

```bash
python -m agent_tool_hub --output agent-tools.json --stats -v
```

Expected: produces `agent-tools.json` with 1,000+ items, prints stats. This will take several minutes due to API calls.

- [ ] **Step 4: Verify output JSON structure**

```bash
python -c "
import json
with open('agent-tools.json') as f:
    data = json.load(f)
print(f'Version: {data[\"version\"]}')
print(f'Total: {data[\"total\"]}')
print(f'Types: {data[\"item_types\"]}')
print(f'First item: {data[\"items\"][0][\"name\"]} (score: {data[\"items\"][0][\"quality_score\"]})')
"
```

Expected: valid JSON with version, total > 0, item_types list, scored items sorted by quality.

- [ ] **Step 5: Fix any issues found, then commit the catalog**

```bash
git add agent-tools.json
git commit -m "chore: add initial agent-tools.json catalog"
```
