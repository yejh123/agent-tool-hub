# Agent Tool Hub Refinement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve code quality, observability, and resilience of the agent-tool-hub pipeline without changing its external behavior.

**Architecture:** Nine areas of improvement applied to the existing `agent_tool_hub/` package: centralized logger, dead code removal, vague name renames, test fixture fix, comments on complex code, error handling, pipeline checkpointing, tqdm progress bars, and debug logging. Each task is independent and commits separately.

**Tech Stack:** Python 3.13, httpx, pydantic, tqdm, pytest, ruff

---

## File Structure

| File | Responsibility |
|------|---------------|
| `agent_tool_hub/utils.py` | **New** — `get_logger()` factory |
| `agent_tool_hub/checkpoint.py` | **New** — `PipelineCheckpoint` class for per-phase caching |
| `agent_tool_hub/github_client.py` | Dead code removal, renames, retry logic, comments, logger switch |
| `agent_tool_hub/discovery.py` | Renames, tqdm bars, debug logging, logger switch |
| `agent_tool_hub/dedup.py` | Renames, add logger, debug logging |
| `agent_tool_hub/scorer.py` | Comments on magic numbers, add logger, debug logging |
| `agent_tool_hub/pipeline.py` | Move import, error handling, tqdm bars, checkpoint integration, debug logging, logger switch |
| `agent_tool_hub/__main__.py` | Add `--no-cache`, `--cache-ttl` flags, pass verbose flag |
| `pyproject.toml` | Add `tqdm>=4.66` dependency |
| `.gitignore` | Add `.cache/` |
| `tests/test_scorer.py` | Replace `**overrides` with explicit params |
| `tests/test_github_client.py` | Remove dead test data |
| `tests/test_checkpoint.py` | **New** — tests for `PipelineCheckpoint` |

---

### Task 1: Centralized Logger (`utils.py`)

**Files:**
- Create: `agent_tool_hub/utils.py`
- Modify: `agent_tool_hub/github_client.py:19`
- Modify: `agent_tool_hub/discovery.py:14`
- Modify: `agent_tool_hub/pipeline.py:24`
- Modify: `agent_tool_hub/dedup.py` (add logger)
- Modify: `agent_tool_hub/scorer.py` (add logger)

- [ ] **Step 1: Create `agent_tool_hub/utils.py`**

```python
"""Shared utilities for agent tool hub."""

import logging


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name."""
    return logging.getLogger(name)
```

- [ ] **Step 2: Switch `github_client.py` to use `get_logger`**

Replace line 19:
```python
logger = logging.getLogger(__name__)
```
with:
```python
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)
```

Remove the `import logging` line (line 4) since it's no longer used for `getLogger`. Keep `import logging` only if other `logging.*` references exist in the file — they don't, so remove it.

Wait — `logger.warning` and `logger.info` are used throughout, but those come from the `logger` object, not from the `logging` module directly. So `import logging` can be removed.

Actually — check: `logging` is not used directly elsewhere in `github_client.py`. The only reference is `logging.getLogger(__name__)`. So remove `import logging` and add the `get_logger` import.

Final imports at top of `github_client.py`:
```python
import asyncio
import os
import re
import subprocess
import time
from urllib.parse import quote_plus

import httpx

from agent_tool_hub.config import (
    MAX_CONCURRENT_REQUESTS,
    MAX_PAGES_PER_QUERY,
    SEARCH_DELAY_SECONDS,
)
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)
```

- [ ] **Step 3: Switch `discovery.py` to use `get_logger`**

Replace imports and logger line. New top of `discovery.py`:
```python
"""Search orchestration, awesome repo parsing, and tree scanning."""

import asyncio
import re

import httpx

from agent_tool_hub.classifier import is_container_repo
from agent_tool_hub.config import CORE_QUERIES, EXTENDED_QUERIES, SEARCH_DELAY_SECONDS
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import ItemType, ToolItem
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)
```

Remove `import logging`.

- [ ] **Step 4: Switch `pipeline.py` to use `get_logger`**

Replace imports and logger line. New top of `pipeline.py`:
```python
"""End-to-end pipeline orchestrator."""

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.discovery import (
    _repo_to_item,
    discover_extra_repos,
    discover_from_awesome,
    discover_repos,
    load_extra_repos,
    scan_container_repos,
)
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.models import CatalogOutput, ToolItem
from agent_tool_hub.scorer import score_items
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)
```

Remove `import logging`. Also note: `resolve_token` is moved from in-function import to module-level (spec item 2 — dead code removal / move import).

- [ ] **Step 5: Add logger to `dedup.py`**

Add at top of `dedup.py`, after existing imports:
```python
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)
```

- [ ] **Step 6: Add logger to `scorer.py`**

Add at top of `scorer.py`, after existing imports:
```python
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)
```

- [ ] **Step 7: Run all tests to verify nothing broke**

Run: `python -m pytest -v`
Expected: All 35 tests PASS

- [ ] **Step 8: Run linter**

Run: `ruff check agent_tool_hub/ tests/`
Expected: No errors

- [ ] **Step 9: Commit**

```bash
git add agent_tool_hub/utils.py agent_tool_hub/github_client.py agent_tool_hub/discovery.py agent_tool_hub/pipeline.py agent_tool_hub/dedup.py agent_tool_hub/scorer.py
git commit -m "refactor: centralized get_logger and move resolve_token to module-level import"
```

---

### Task 2: Dead Code Removal and Test Data Cleanup

**Files:**
- Modify: `agent_tool_hub/github_client.py:68-84` (remove `owner_type` from `parse_repo_data`)
- Modify: `tests/test_github_client.py:35-37,58-60` (remove `has_wiki`, `open_issues_count`, `owner_type` assertion-irrelevant fields)

- [ ] **Step 1: Remove `owner_type` from `parse_repo_data()` return dict**

In `agent_tool_hub/github_client.py`, the `parse_repo_data` method currently returns `"owner_type": raw["owner"]["type"]` on line 83. Remove that line.

New `parse_repo_data` return dict:
```python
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
            "updated_at": raw.get("updated_at"),
            "owner_login": raw["owner"]["login"],
        }
```

- [ ] **Step 2: Remove dead test data from `tests/test_github_client.py`**

In `test_parse_repo_data` (line 35-37), remove `"has_wiki": True,` and `"open_issues_count": 5,` from the `raw` dict. These fields are never consumed by `parse_repo_data`.

In `test_parse_repo_data_no_license` (line 58-60), remove `"has_wiki": False,` and `"open_issues_count": 0,` from the `raw` dict.

Updated `test_parse_repo_data`:
```python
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
        "updated_at": "2026-04-01T00:00:00Z",
        "owner": {"login": "owner", "type": "Organization"},
    }
    repo = client.parse_repo_data(raw)
    assert repo["full_name"] == "owner/repo"
    assert repo["stars"] == 100
    assert repo["license"] == "MIT"
    assert repo["topics"] == ["mcp", "agent"]
```

Updated `test_parse_repo_data_no_license`:
```python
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
        "updated_at": None,
        "owner": {"login": "owner", "type": "User"},
    }
    repo = client.parse_repo_data(raw)
    assert repo["license"] is None
    assert repo["description"] == ""
```

- [ ] **Step 3: Run tests**

Run: `python -m pytest tests/test_github_client.py -v`
Expected: All 4 tests PASS

- [ ] **Step 4: Run linter**

Run: `ruff check agent_tool_hub/github_client.py tests/test_github_client.py`
Expected: No errors

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/github_client.py tests/test_github_client.py
git commit -m "refactor: remove dead owner_type field and unused test data"
```

---

### Task 3: Vague Name Renames

**Files:**
- Modify: `agent_tool_hub/dedup.py:33-35`
- Modify: `agent_tool_hub/discovery.py:40-52,197-202`
- Modify: `agent_tool_hub/github_client.py:146-147,197`
- Modify: `agent_tool_hub/pipeline.py:104`

- [ ] **Step 1: Rename `result` to `deduplicated_items` in `dedup.py`**

In `dedup.py`, lines 33-43, rename the `result` accumulator:
```python
    deduplicated_items = []
    for group in groups.values():
        group.sort(key=lambda item: item.stars, reverse=True)
        winner = group[0]
        merged_topics = set(winner.topics)
        for other in group[1:]:
            merged_topics.update(other.topics)
        winner.topics = sorted(merged_topics)
        deduplicated_items.append(winner)

    return deduplicated_items
```

Also rename the lambda `x` to `item` on the sort line (shown above).

- [ ] **Step 2: Rename `result` to `repo_full_names` in `extract_github_repos_from_readme` in `discovery.py`**

In `discovery.py`, lines 39-53:
```python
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
```

- [ ] **Step 3: Rename `result` to `repo_names` in `load_extra_repos` in `discovery.py`**

In `discovery.py`, lines 190-202:
```python
def load_extra_repos(path: str = "extra-repos.txt") -> list[str]:
    """Load community-contributed repos from extra-repos.txt."""
    try:
        with open(path) as f:
            lines = f.readlines()
    except FileNotFoundError:
        return []
    repo_names = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            repo_names.append(line)
    return repo_names
```

- [ ] **Step 4: Rename `data` to `search_json` in `search_repos` in `github_client.py`**

In `github_client.py`, lines 146-147:
```python
            search_json = response.json()
            items = search_json.get("items", [])
```

- [ ] **Step 5: Rename `data` to `user_json` in `fetch_user` in `github_client.py`**

In `github_client.py`, lines 197-201:
```python
        user_json = response.json()
        return {
            "login": user_json.get("login"),
            "followers": user_json.get("followers", 0),
        }
```

- [ ] **Step 6: Rename lambda `x` to `item` in `pipeline.py`**

In `pipeline.py`, line 104:
```python
        all_items.sort(key=lambda item: item.quality_score, reverse=True)
```

- [ ] **Step 7: Run all tests**

Run: `python -m pytest -v`
Expected: All 35 tests PASS

- [ ] **Step 8: Run linter**

Run: `ruff check agent_tool_hub/ tests/`
Expected: No errors

- [ ] **Step 9: Commit**

```bash
git add agent_tool_hub/dedup.py agent_tool_hub/discovery.py agent_tool_hub/github_client.py agent_tool_hub/pipeline.py
git commit -m "refactor: rename vague variables (result, data, lambda x)"
```

---

### Task 4: Fix `**overrides` in Test Scorer

**Files:**
- Modify: `tests/test_scorer.py:5-20`

- [ ] **Step 1: Replace `_make_item(**overrides)` with explicit keyword parameters**

Replace the entire `_make_item` function in `tests/test_scorer.py`:

```python
def _make_item(
    item_id: str = "test:owner/repo:name",
    item_type: ItemType = ItemType.SKILL,
    name: str = "test",
    description: str = "A well-described test tool for agent automation",
    stars: int = 100,
    forks: int = 10,
    updated_at: str | None = "2026-04-12T00:00:00Z",
    license: str | None = "MIT",
    author_followers: int = 0,
) -> ToolItem:
    """Create a ToolItem with sensible defaults for scorer tests."""
    return ToolItem(
        item_id=item_id,
        item_type=item_type,
        name=name,
        description=description,
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        stars=stars,
        forks=forks,
        updated_at=updated_at,
        license=license,
        author_followers=author_followers,
    )
```

- [ ] **Step 2: Run scorer tests**

Run: `python -m pytest tests/test_scorer.py -v`
Expected: All 7 tests PASS (no call sites change — they already use keyword args)

- [ ] **Step 3: Run linter**

Run: `ruff check tests/test_scorer.py`
Expected: No errors

- [ ] **Step 4: Commit**

```bash
git add tests/test_scorer.py
git commit -m "refactor: replace **overrides with explicit params in test_scorer"
```

---

### Task 5: Comments on Complex Code

**Files:**
- Modify: `agent_tool_hub/github_client.py` (lines 86-99, 203-216)
- Modify: `agent_tool_hub/discovery.py` (lines 56-98, 101-136)
- Modify: `agent_tool_hub/scorer.py` (lines 9, 34, 35, 42, 48)

- [ ] **Step 1: Add WHY comment to `_check_rate_limit()` in `github_client.py`**

Add comment block before the method body (after the docstring):
```python
    async def _check_rate_limit(self, *, is_search: bool = False) -> None:
        """Sleep if we're close to the rate limit."""
        # WHY separate pools: GitHub has two independent rate limit pools.
        # Search API: 30 requests/min. Core API: 5000 requests/hr.
        # We track each separately via the X-RateLimit-Resource header.
        # Buffer of 2 for search (tight pool), 50 for core (large pool).
        # The `+ 1` second on sleep adds a guard buffer so we don't
        # fire a request at the exact reset second and get 403'd.
        if is_search:
```

- [ ] **Step 2: Add WHY comment to `fetch_contributors_count()` in `github_client.py`**

Add comment before the URL construction:
```python
    async def fetch_contributors_count(
        self, full_name: str, *, client: httpx.AsyncClient
    ) -> int:
        """Fetch contributor count for a repo (first page, per_page=1, check Link header)."""
        # WHY per_page=1: We don't need the contributor data, just the count.
        # GitHub's Link header includes `page=N` for the last page — that N
        # equals the total contributor count. This avoids fetching all pages.
        url = f"{API_BASE}/repos/{full_name}/contributors?per_page=1&anon=true"
```

- [ ] **Step 3: Add WHY comment to `extract_items_from_tree()` in `discovery.py`**

Add comment inside the skill dedup block:
```python
            if item_type == ItemType.SKILL:
                # WHY directory-level dedup: SKILL.md is a marker file;
                # the directory (which may contain many files like helper.py,
                # config.json) is the atomic item. We deduplicate by
                # directory path so a skill with multiple files isn't
                # counted multiple times.
                skill_dir = path.rsplit("/SKILL.md", 1)[0]
```

- [ ] **Step 4: Add WHY comment to `_repo_to_item()` type detection in `discovery.py`**

Add comment before the type detection block:
```python
    # WHY this priority order: MCP_SERVER is checked first because
    # "agent" substring would otherwise match MCP repos that mention
    # "agent" in their description. More specific patterns first.
    searchable = f"{name} {description} {' '.join(topics)}".lower()
    if any(kw in searchable for kw in ("mcp-server", "mcp server", "model-context-protocol")):
```

- [ ] **Step 5: Add inline comments to magic numbers in `scorer.py`**

```python
RECENCY_DECAY = 0.005  # 50% score at ~139 days (ln(2) / 0.005)
```

In `_relevance`:
```python
    desc_quality = min(len(item.description) / 200, 1.0)  # 200 chars = full description score
    topic_richness = min(len(item.topics) / 5, 1.0)  # 5 topics = rich topic coverage
```

In `_maintenance`:
```python
    contributor_score = min(math.log1p(item.contributors_count) / math.log1p(20), 1.0)  # 20 = contributor saturation point
```

In `_credibility`:
```python
    return min(math.log1p(item.author_followers) / math.log1p(10000), 1.0)  # 10000 = follower saturation point
```

- [ ] **Step 6: Run all tests**

Run: `python -m pytest -v`
Expected: All 35 tests PASS

- [ ] **Step 7: Run linter**

Run: `ruff check agent_tool_hub/`
Expected: No errors

- [ ] **Step 8: Commit**

```bash
git add agent_tool_hub/github_client.py agent_tool_hub/discovery.py agent_tool_hub/scorer.py
git commit -m "docs: add WHY comments to complex code sections"
```

---

### Task 6: Error Handling Improvements

**Files:**
- Modify: `agent_tool_hub/github_client.py:173-189` (fetch_readme logging)
- Modify: `agent_tool_hub/github_client.py:117-136` (retry on transient failures)
- Modify: `agent_tool_hub/discovery.py:190-202` (OSError catch)
- Modify: `agent_tool_hub/pipeline.py:112-124` (_write_catalog error handling)
- Modify: `agent_tool_hub/scorer.py:19-28` (_recency debug log)

- [ ] **Step 1: Add `logger.warning` to `fetch_readme` on `HTTPError`**

In `github_client.py`, the `fetch_readme` method currently silently catches `httpx.HTTPError`. Add a warning log. Replace lines 188-189:

```python
            except httpx.HTTPError as exc:
                logger.warning(f"HTTP error fetching README for {full_name}: {exc}")
                return None
```

- [ ] **Step 2: Add retry on transient failures to `GitHubClient.get()`**

Replace the `get()` method in `github_client.py` with retry logic for `httpx.TimeoutException` and `httpx.ConnectError` only:

```python
    async def get(
        self, url: str, *, client: httpx.AsyncClient, is_search: bool = False
    ) -> httpx.Response | None:
        """Make a rate-limited GET request. Returns None on 404."""
        async with self._semaphore:
            await self._check_rate_limit(is_search=is_search)
            last_exc: Exception | None = None
            for attempt in range(2):
                try:
                    response = await client.get(url, headers=self.headers, timeout=15.0)
                    self._update_rate_limit(response)
                    if response.status_code == 404:
                        return None
                    if response.status_code == 403:
                        logger.warning(f"403 Forbidden: {url}")
                        await self._check_rate_limit(is_search=is_search)
                        return None
                    response.raise_for_status()
                    return response
                except (httpx.TimeoutException, httpx.ConnectError) as exc:
                    last_exc = exc
                    if attempt == 0:
                        logger.warning(f"Transient error for {url}, retrying in 2s: {exc}")
                        await asyncio.sleep(2)
                    else:
                        logger.warning(f"Retry failed for {url}: {exc}")
                        return None
                except httpx.HTTPError as exc:
                    logger.warning(f"HTTP error for {url}: {exc}")
                    return None
            return None
```

- [ ] **Step 3: Catch `OSError` instead of `FileNotFoundError` in `load_extra_repos`**

In `discovery.py`, replace the exception type in `load_extra_repos`:

```python
def load_extra_repos(path: str = "extra-repos.txt") -> list[str]:
    """Load community-contributed repos from extra-repos.txt."""
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError:
        return []
```

- [ ] **Step 4: Wrap `_write_catalog` in `try/except OSError`**

In `pipeline.py`, update `_write_catalog`:

```python
def _write_catalog(items: list[ToolItem], output_path: Path) -> None:
    """Write items to JSON catalog file."""
    item_types = sorted({i.item_type.value for i in items})
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).strftime("%Y-%m-%d"),
        total=len(items),
        item_types=item_types,
        items=items,
    )
    try:
        output_path.write_text(
            json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False) + "\n"
        )
    except OSError as exc:
        logger.error(f"Failed to write catalog to {output_path}: {exc}")
        raise
    logger.info(f"Wrote {len(items)} items to {output_path}")
```

- [ ] **Step 5: Add `logger.debug` to `_recency()` on parse failure**

In `scorer.py`, update the except block in `_recency`:

```python
def _recency(item: ToolItem) -> float:
    """Exponential decay on push age."""
    if not item.updated_at:
        return 0.0
    try:
        pushed = datetime.fromisoformat(item.updated_at.replace("Z", "+00:00"))
        age_days = (datetime.now(tz=UTC) - pushed).days
        return math.exp(-RECENCY_DECAY * max(age_days, 0))
    except (ValueError, TypeError) as exc:
        logger.debug(f"Failed to parse updated_at '{item.updated_at}' for {item.item_id}: {exc}")
        return 0.0
```

- [ ] **Step 6: Run all tests**

Run: `python -m pytest -v`
Expected: All 35 tests PASS

- [ ] **Step 7: Run linter**

Run: `ruff check agent_tool_hub/`
Expected: No errors

- [ ] **Step 8: Commit**

```bash
git add agent_tool_hub/github_client.py agent_tool_hub/discovery.py agent_tool_hub/pipeline.py agent_tool_hub/scorer.py
git commit -m "fix: improve error handling — retry transient failures, consistent logging"
```

---

### Task 7: Pipeline Checkpointing

**Files:**
- Create: `agent_tool_hub/checkpoint.py`
- Create: `tests/test_checkpoint.py`
- Modify: `.gitignore`
- Modify: `agent_tool_hub/pipeline.py`
- Modify: `agent_tool_hub/__main__.py`

- [ ] **Step 1: Add `.cache/` to `.gitignore`**

Append to `.gitignore`:
```
.cache/
```

- [ ] **Step 2: Write the failing test for `PipelineCheckpoint`**

Create `tests/test_checkpoint.py`:

```python
"""Tests for pipeline checkpointing."""

import json
import time

import pytest

from agent_tool_hub.checkpoint import PipelineCheckpoint


@pytest.fixture
def cache_dir(tmp_path):
    """Provide a temporary cache directory."""
    return tmp_path / ".cache"


@pytest.fixture
def checkpoint(cache_dir):
    """Provide a PipelineCheckpoint with 1-hour TTL."""
    return PipelineCheckpoint(cache_dir=cache_dir, ttl_hours=1)


def test_save_and_load(checkpoint):
    checkpoint.save(phase="01_search_repos", data=[{"full_name": "owner/repo"}])
    loaded = checkpoint.load(phase="01_search_repos")
    assert loaded == [{"full_name": "owner/repo"}]


def test_is_fresh_returns_false_when_no_cache(checkpoint):
    assert checkpoint.is_fresh(phase="01_search_repos") is False


def test_is_fresh_returns_true_after_save(checkpoint):
    checkpoint.save(phase="01_search_repos", data=["test"])
    assert checkpoint.is_fresh(phase="01_search_repos") is True


def test_is_fresh_returns_false_when_expired(cache_dir):
    checkpoint = PipelineCheckpoint(cache_dir=cache_dir, ttl_hours=0)
    checkpoint.save(phase="01_search_repos", data=["test"])
    # TTL of 0 hours means immediately expired
    assert checkpoint.is_fresh(phase="01_search_repos") is False


def test_clear_removes_all_cached_data(checkpoint):
    checkpoint.save(phase="01_search_repos", data=["test"])
    checkpoint.save(phase="02_awesome_repos", data=["test2"])
    checkpoint.clear()
    assert checkpoint.is_fresh(phase="01_search_repos") is False
    assert checkpoint.is_fresh(phase="02_awesome_repos") is False


def test_save_creates_cache_directory(cache_dir):
    checkpoint = PipelineCheckpoint(cache_dir=cache_dir, ttl_hours=1)
    assert not cache_dir.exists()
    checkpoint.save(phase="01_search_repos", data=["test"])
    assert cache_dir.exists()


def test_metadata_tracks_timestamps(checkpoint):
    checkpoint.save(phase="01_search_repos", data=["test"])
    metadata_path = checkpoint._cache_dir / "metadata.json"
    assert metadata_path.exists()
    metadata = json.loads(metadata_path.read_text())
    assert "01_search_repos" in metadata
    assert "timestamp" in metadata["01_search_repos"]
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python -m pytest tests/test_checkpoint.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'agent_tool_hub.checkpoint'`

- [ ] **Step 4: Implement `PipelineCheckpoint`**

Create `agent_tool_hub/checkpoint.py`:

```python
"""Pipeline checkpointing for crash recovery and incremental runs."""

import json
import shutil
import time
from pathlib import Path
from typing import Any

from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


class PipelineCheckpoint:
    """Save and restore pipeline phase results to disk."""

    def __init__(self, cache_dir: Path, ttl_hours: int = 24):
        self._cache_dir = cache_dir
        self._ttl_seconds = ttl_hours * 3600

    def is_fresh(self, phase: str) -> bool:
        """Check if a checkpoint exists and is within TTL."""
        phase_path = self._cache_dir / f"{phase}.json"
        if not phase_path.exists():
            return False
        metadata = self._load_metadata()
        phase_meta = metadata.get(phase)
        if phase_meta is None:
            return False
        age = time.time() - phase_meta["timestamp"]
        return age < self._ttl_seconds

    def load(self, phase: str) -> Any:
        """Load cached data for a phase."""
        phase_path = self._cache_dir / f"{phase}.json"
        logger.info(f"Loading checkpoint: {phase}")
        return json.loads(phase_path.read_text())

    def save(self, phase: str, data: Any) -> None:
        """Save data for a phase with timestamp."""
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        phase_path = self._cache_dir / f"{phase}.json"
        phase_path.write_text(json.dumps(data, ensure_ascii=False, default=str))
        self._update_metadata(phase=phase)
        logger.info(f"Saved checkpoint: {phase} ({phase_path.stat().st_size} bytes)")

    def clear(self) -> None:
        """Remove all cached data."""
        if self._cache_dir.exists():
            shutil.rmtree(self._cache_dir)
            logger.info("Cleared all checkpoints")

    def _load_metadata(self) -> dict:
        """Load metadata.json or return empty dict."""
        metadata_path = self._cache_dir / "metadata.json"
        if not metadata_path.exists():
            return {}
        return json.loads(metadata_path.read_text())

    def _update_metadata(self, phase: str) -> None:
        """Update metadata.json with timestamp for a phase."""
        metadata = self._load_metadata()
        metadata[phase] = {"timestamp": time.time()}
        metadata_path = self._cache_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2))
```

- [ ] **Step 5: Run checkpoint tests**

Run: `python -m pytest tests/test_checkpoint.py -v`
Expected: All 7 tests PASS

- [ ] **Step 6: Run linter**

Run: `ruff check agent_tool_hub/checkpoint.py tests/test_checkpoint.py`
Expected: No errors

- [ ] **Step 7: Integrate checkpointing into `run_pipeline()`**

Update `pipeline.py`. Add import at top:
```python
from agent_tool_hub.checkpoint import PipelineCheckpoint
```

Update `run_pipeline` signature and body:

```python
async def run_pipeline(
    output_path: Path = DEFAULT_OUTPUT,
    extra_repos_path: str = "extra-repos.txt",
    no_cache: bool = False,
    cache_ttl: int = 24,
    verbose: bool = False,
) -> list[ToolItem]:
    """Execute the full discovery-to-catalog pipeline."""
    token = resolve_token()
    gh = GitHubClient(token=token)

    checkpoint = PipelineCheckpoint(
        cache_dir=Path(".cache"),
        ttl_hours=cache_ttl,
    )
    if no_cache:
        checkpoint.clear()

    async with httpx.AsyncClient() as client:
        # 1. Search GitHub
        if checkpoint.is_fresh("01_search_repos"):
            repos = checkpoint.load("01_search_repos")
        else:
            repos = await discover_repos(gh, client=client, verbose=verbose)
            checkpoint.save("01_search_repos", repos)

        # 2. Parse awesome repos for additional candidates
        if checkpoint.is_fresh("02_awesome_repos"):
            awesome_repos = checkpoint.load("02_awesome_repos")
        else:
            awesome_repos = await discover_from_awesome(gh, repos, client=client, verbose=verbose)
            checkpoint.save("02_awesome_repos", awesome_repos)
        repos_with_awesome = repos + awesome_repos

        # 3. Load community-contributed repos
        extra_names = load_extra_repos(extra_repos_path)
        known = {r["full_name"] for r in repos_with_awesome}
        if checkpoint.is_fresh("03_all_repos"):
            extra = checkpoint.load("03_all_repos")
        else:
            extra = await discover_extra_repos(
                gh, extra_names, known, client=client, verbose=verbose,
            )
            checkpoint.save("03_all_repos", extra)
        all_repos = repos_with_awesome + extra

        # 4. Convert standalone repos to items + scan container repos
        standalone_items = [_repo_to_item(r) for r in all_repos]

        if checkpoint.is_fresh("04_tree_items"):
            tree_items_dicts = checkpoint.load("04_tree_items")
            tree_items = [ToolItem(**d) for d in tree_items_dicts]
        else:
            tree_items = await scan_container_repos(
                gh, all_repos, client=client, verbose=verbose,
            )
            checkpoint.save("04_tree_items", [t.model_dump() for t in tree_items])

        # 5. Combine and deduplicate
        all_items = standalone_items + tree_items
        logger.info(f"Total items before dedup: {len(all_items)}")

        all_items = deduplicate(all_items)
        logger.info(f"Items after dedup: {len(all_items)}")
        checkpoint.save("05_deduped_items", [i.model_dump() for i in all_items])

        # 6. Enrich
        if checkpoint.is_fresh("06_enriched_items"):
            enriched_dicts = checkpoint.load("06_enriched_items")
            all_items = [ToolItem(**d) for d in enriched_dicts]
        else:
            all_items = await _enrich_items(gh, all_items, client=client, verbose=verbose)
            checkpoint.save("06_enriched_items", [i.model_dump() for i in all_items])

        # 7. Score
        all_items = score_items(all_items)

        # 8. Sort by quality score
        all_items.sort(key=lambda item: item.quality_score, reverse=True)

        # 9. Write catalog
        _write_catalog(all_items, output_path)

    return all_items
```

Note: This requires the `verbose` parameter to be threaded through to discovery/enrichment functions (done in Task 8).

- [ ] **Step 8: Update `__main__.py` with `--no-cache` and `--cache-ttl` flags**

Add the new CLI flags to `agent_tool_hub/__main__.py`:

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
        help="Print item type/tier distribution after building",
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
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Force full re-run, ignore all checkpoints",
    )
    parser.add_argument(
        "--cache-ttl",
        type=int,
        default=24,
        help="Cache TTL in hours (default: 24)",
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
                no_cache=args.no_cache,
                cache_ttl=args.cache_ttl,
                verbose=args.verbose,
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

- [ ] **Step 9: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS (42 tests — 35 existing + 7 checkpoint)

- [ ] **Step 10: Run linter**

Run: `ruff check agent_tool_hub/ tests/`
Expected: No errors

- [ ] **Step 11: Commit**

```bash
git add .gitignore agent_tool_hub/checkpoint.py tests/test_checkpoint.py agent_tool_hub/pipeline.py agent_tool_hub/__main__.py
git commit -m "feat: add pipeline checkpointing for crash recovery and incremental runs"
```

---

### Task 8: tqdm Progress Bars

**Files:**
- Modify: `pyproject.toml` (add tqdm dependency)
- Modify: `agent_tool_hub/discovery.py` (add progress bars)
- Modify: `agent_tool_hub/pipeline.py` (add progress bars to enrichment)

- [ ] **Step 1: Add `tqdm>=4.66` to `pyproject.toml`**

Update the `dependencies` list:
```toml
dependencies = [
    "httpx>=0.27",
    "pydantic>=2.0",
    "tqdm>=4.66",
]
```

- [ ] **Step 2: Install the new dependency**

Run: `pip install tqdm>=4.66`

- [ ] **Step 3: Add tqdm bars to `discover_repos()` in `discovery.py`**

Add tqdm import at top of `discovery.py`:
```python
from tqdm import tqdm
```

Update `discover_repos`:
```python
async def discover_repos(
    gh: GitHubClient, *, client: httpx.AsyncClient, verbose: bool = False,
) -> list[dict]:
    """Run all search queries and collect unique repos."""
    all_queries = CORE_QUERIES + EXTENDED_QUERIES
    seen: dict[str, dict] = {}

    for query in tqdm(all_queries, desc="Searching GitHub", disable=verbose):
        logger.info(f"Searching: {query}")
        repos = await gh.search_repos(query, client=client)
        for repo in repos:
            full_name = repo["full_name"]
            if full_name not in seen:
                seen[full_name] = repo
        await asyncio.sleep(SEARCH_DELAY_SECONDS)

    logger.info(f"Search found {len(seen)} unique repos")
    return list(seen.values())
```

- [ ] **Step 4: Add tqdm bar to `discover_from_awesome()` in `discovery.py`**

```python
async def discover_from_awesome(
    gh: GitHubClient,
    repos: list[dict],
    *,
    client: httpx.AsyncClient,
    verbose: bool = False,
) -> list[dict]:
    """Parse awesome repos' READMEs to discover additional repos."""
    awesome_repos = [r for r in repos if is_awesome_repo(r["name"])]
    logger.info(f"Found {len(awesome_repos)} awesome repos to parse")

    extra_full_names: set[str] = set()
    known_full_names = {r["full_name"] for r in repos}

    for repo in tqdm(awesome_repos, desc="Parsing awesome repos", disable=verbose):
        readme = await gh.fetch_readme(repo["full_name"], client=client)
        if readme is None:
            continue
        linked = extract_github_repos_from_readme(readme)
        for full_name in linked:
            if full_name not in known_full_names:
                extra_full_names.add(full_name)

    logger.info(f"Awesome repos yielded {len(extra_full_names)} new repos")

    extra_repos = []
    for full_name in tqdm(extra_full_names, desc="Fetching awesome discoveries", disable=verbose):
        fetched = await gh.fetch_repo(full_name, client=client)
        if fetched is not None:
            extra_repos.append(fetched)

    return extra_repos
```

- [ ] **Step 5: Add tqdm bar to `discover_extra_repos()` in `discovery.py`**

```python
async def discover_extra_repos(
    gh: GitHubClient,
    extra_names: list[str],
    known: set[str],
    *,
    client: httpx.AsyncClient,
    verbose: bool = False,
) -> list[dict]:
    """Fetch metadata for community-contributed repos not already known."""
    new_repos = []
    names_to_fetch = [n for n in extra_names if n not in known]
    for full_name in tqdm(names_to_fetch, desc="Fetching extra repos", disable=verbose):
        fetched = await gh.fetch_repo(full_name, client=client)
        if fetched is not None:
            new_repos.append(fetched)
    return new_repos
```

- [ ] **Step 6: Add tqdm bar to `scan_container_repos()` in `discovery.py`**

```python
async def scan_container_repos(
    gh: GitHubClient,
    repos: list[dict],
    *,
    client: httpx.AsyncClient,
    verbose: bool = False,
) -> list[ToolItem]:
    """Scan container repos' trees to extract in-repo items."""
    container_repos = [r for r in repos if is_container_repo(r["full_name"])]
    logger.info(f"Scanning {len(container_repos)} container repos")

    all_items: list[ToolItem] = []
    for repo in tqdm(container_repos, desc="Scanning containers", disable=verbose):
        tree = await gh.fetch_tree(repo["full_name"], client=client)
        if tree is None:
            continue
        items = extract_items_from_tree(
            tree=tree,
            repo_full_name=repo["full_name"],
            repo_html_url=repo["html_url"],
        )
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
```

- [ ] **Step 7: Add tqdm bars to `_enrich_items()` in `pipeline.py`**

Add tqdm import at top of `pipeline.py`:
```python
from tqdm import tqdm
```

Update `_enrich_items`:
```python
async def _enrich_items(
    gh: GitHubClient,
    items: list[ToolItem],
    *,
    client: httpx.AsyncClient,
    verbose: bool = False,
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    for full_name, repo_group in tqdm(
        repo_items.items(), desc="Enriching repos", disable=verbose,
    ):
        count = await gh.fetch_contributors_count(full_name, client=client)
        for item in repo_group:
            item.contributors_count = count

    seen_owners: dict[str, int] = {}
    unique_owners = list(dict.fromkeys(
        item.repo_full_name.split("/")[0] for item in items
    ))
    for owner in tqdm(unique_owners, desc="Enriching authors", disable=verbose):
        user = await gh.fetch_user(owner, client=client)
        seen_owners[owner] = user["followers"] if user else 0

    for item in items:
        owner = item.repo_full_name.split("/")[0]
        item.author_followers = seen_owners[owner]

    return items
```

- [ ] **Step 8: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 9: Run linter**

Run: `ruff check agent_tool_hub/ tests/`
Expected: No errors

- [ ] **Step 10: Commit**

```bash
git add pyproject.toml agent_tool_hub/discovery.py agent_tool_hub/pipeline.py
git commit -m "feat: add tqdm progress bars to all pipeline phases"
```

---

### Task 9: Debug Logging

**Files:**
- Modify: `agent_tool_hub/discovery.py` (debug logs per query/awesome/tree)
- Modify: `agent_tool_hub/dedup.py` (debug logs for dedup counts)
- Modify: `agent_tool_hub/scorer.py` (debug logs for score stats)
- Modify: `agent_tool_hub/pipeline.py` (debug logs for enrichment)

- [ ] **Step 1: Add debug logging to `discover_repos()` in `discovery.py`**

Inside the loop, after searching, add:
```python
        repos = await gh.search_repos(query, client=client)
        logger.debug(f"Query '{query}' returned {len(repos)} repos")
```

- [ ] **Step 2: Add debug logging to `discover_from_awesome()` in `discovery.py`**

Inside the loop, after parsing README:
```python
        linked = extract_github_repos_from_readme(readme)
        logger.debug(f"Awesome repo '{repo['full_name']}' yielded {len(linked)} links")
```

- [ ] **Step 3: Add debug logging to `scan_container_repos()` in `discovery.py`**

Inside the loop, after extracting items:
```python
        logger.debug(f"Container '{repo['full_name']}' yielded {len(items)} items")
```

- [ ] **Step 4: Add debug logging to `deduplicate()` in `dedup.py`**

After within-repo dedup and after cross-repo dedup:
```python
def deduplicate(items: list[ToolItem]) -> list[ToolItem]:
    """Two-level dedup: within-repo then cross-repo."""
    # Level 1: Within-repo dedup
    seen_within: dict[tuple[str, str, str], ToolItem] = {}
    for item in items:
        key = (_normalize_name(item.name), item.item_type, item.repo_full_name)
        existing = seen_within.get(key)
        if existing is None or len(item.description) > len(existing.description):
            seen_within[key] = item

    within_repo_removed = len(items) - len(seen_within)
    logger.debug(f"Within-repo dedup removed {within_repo_removed} items")

    # Level 2: Cross-repo dedup
    groups: dict[tuple[str, str], list[ToolItem]] = defaultdict(list)
    for item in seen_within.values():
        key = (_normalize_name(item.name), item.item_type)
        groups[key].append(item)

    deduplicated_items = []
    for group in groups.values():
        group.sort(key=lambda item: item.stars, reverse=True)
        winner = group[0]
        merged_topics = set(winner.topics)
        for other in group[1:]:
            merged_topics.update(other.topics)
        winner.topics = sorted(merged_topics)
        deduplicated_items.append(winner)

    cross_repo_removed = len(seen_within) - len(deduplicated_items)
    logger.debug(f"Cross-repo dedup removed {cross_repo_removed} items")

    return deduplicated_items
```

- [ ] **Step 5: Add debug logging to `score_items()` in `scorer.py`**

After scoring all items, add stats:
```python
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

    quality_scores = [i.quality_score for i in items]
    logger.debug(
        f"Scoring complete: min={min(quality_scores):.1f}, "
        f"max={max(quality_scores):.1f}, "
        f"mean={sum(quality_scores) / len(quality_scores):.1f}"
    )

    return items
```

- [ ] **Step 6: Add debug logging to `_enrich_items()` in `pipeline.py`**

Inside the enrichment loops, add debug logs:

After fetching contributors:
```python
        count = await gh.fetch_contributors_count(full_name, client=client)
        logger.debug(f"Repo '{full_name}' has {count} contributors")
```

After fetching user:
```python
        user = await gh.fetch_user(owner, client=client)
        followers = user["followers"] if user else 0
        seen_owners[owner] = followers
        logger.debug(f"Author '{owner}' has {followers} followers")
```

- [ ] **Step 7: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 8: Run linter**

Run: `ruff check agent_tool_hub/ tests/`
Expected: No errors

- [ ] **Step 9: Commit**

```bash
git add agent_tool_hub/discovery.py agent_tool_hub/dedup.py agent_tool_hub/scorer.py agent_tool_hub/pipeline.py
git commit -m "feat: add debug logging for --verbose mode across all pipeline phases"
```

---

## Dependency Order

Tasks 1-6 are independent and can be executed in any order or in parallel.

Task 7 (checkpointing) depends on Task 1 (logger) being done first since it imports `get_logger`.

Task 8 (tqdm) depends on Task 7 (checkpointing) being done first because Task 7 modifies `run_pipeline()` signature to add `verbose` parameter, and Task 8 adds to it. Alternatively, if doing Task 8 first, the `verbose` parameter must be added independently — the code in both tasks shows the final state.

Task 9 (debug logging) depends on Task 1 (logger) since dedup/scorer get their loggers there.

**Recommended execution order:** 1 → (2, 3, 4, 5 in parallel) → 6 → 7 → 8 → 9

---

## Notes for Implementers

1. **ToolItem serialization for checkpoints:** `ToolItem` is a Pydantic model. Use `.model_dump()` to serialize to dict for JSON, and `ToolItem(**dict)` to deserialize. The `ItemType` enum serializes as a string value automatically.

2. **tqdm `disable` parameter:** When `verbose=True`, tqdm bars are disabled (`disable=True`) so `logger.debug()` output doesn't collide with progress bars. This is because `--verbose` enables `logging.DEBUG` which produces dense output.

3. **The `verbose` parameter:** It's threaded from CLI through `run_pipeline()` into `discover_repos()`, `discover_from_awesome()`, `discover_extra_repos()`, `scan_container_repos()`, and `_enrich_items()`. This means existing call signatures change — any existing callers (tests) that call these functions directly may need updating. Currently no tests call the async pipeline functions directly, so this is safe.

4. **Checkpoint phase naming:** Phases are named `01_search_repos`, `02_awesome_repos`, etc. The numeric prefix ensures deterministic ordering and makes it clear which checkpoint came from which phase.

5. **The in-function import of `resolve_token`:** Task 1 moves `from agent_tool_hub.github_client import resolve_token` to module-level in `pipeline.py`. This is listed under Task 1 (centralized logger) since it's part of the same import cleanup pass.
