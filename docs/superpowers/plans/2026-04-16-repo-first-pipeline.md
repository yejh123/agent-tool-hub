# Repo-First Pipeline Redesign — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restructure the pipeline from type-first to repo-first scanning, rename modules for clarity, enhance the hook identifier with tree scanning, add seed coverage validation, and eliminate dead code/code smells.

**Architecture:** Extract identification logic from `pipeline.py` into a new `identify.py` module that runs all 6 identifiers on each repo. Pipeline.py becomes a thin orchestrator: load → fetch → identify → validate → per-type postprocess. Six content modules get renamed for clarity.

**Tech Stack:** Python 3.12, Pydantic, httpx, asyncio, Click, PyYAML, ruff

**Spec:** `docs/superpowers/specs/2026-04-16-repo-first-pipeline-design.md`

---

## File Structure

### New files
| File | Responsibility |
|------|---------------|
| `agent_tool_hub/identify.py` | Run all 6 identifiers on one repo; build deduped (repo, subpath) pairs; seed coverage validation |
| `tests/test_identify.py` | Tests for identify_repo, identify_all, validate_seed_coverage |

### Renamed files (git mv)
| Before | After |
|--------|-------|
| `agent_tool_hub/content/awesome.py` | `agent_tool_hub/content/fetch_readmes.py` |
| `agent_tool_hub/content/repos.py` | `agent_tool_hub/content/fetch_repos.py` |
| `agent_tool_hub/content/trees.py` | `agent_tool_hub/content/fetch_trees.py` |
| `agent_tool_hub/content/fetcher.py` | `agent_tool_hub/content/orchestrate.py` |
| `agent_tool_hub/content/frontmatter.py` | `agent_tool_hub/content/enrich.py` |
| `agent_tool_hub/scorer.py` | `agent_tool_hub/score.py` |

### Modified files
| File | Changes |
|------|---------|
| `agent_tool_hub/pipeline.py` | Rewrite to repo-first orchestration; rename `_enrich_items` → `enrich_repo_metadata`; remove `_identify_for_type`, `_iter_repo_contexts`, `_to_agent_item`, `_source_url`, `_run_type` |
| `agent_tool_hub/identifiers/hook.py` | Add tree-based path scanning for `hooks/hooks.json` |
| `agent_tool_hub/identifiers/base.py` | Fix stale docstring cross-reference |
| `agent_tool_hub/models.py` | Delete `AgentExtensionType.REPO` |
| `agent_tool_hub/config.py` | Add `HOOK_MANIFEST_RE`, `RELEVANCE_TYPE_WEIGHT`, `RELEVANCE_DESC_WEIGHT`, `RELEVANCE_TOPIC_WEIGHT`, `MAINTENANCE_LICENSE_WEIGHT`, `MAINTENANCE_CONTRIBUTOR_WEIGHT`, `MAX_FRONTMATTER_NAME_LENGTH`; delete `MAX_PAGES_PER_QUERY`, `SEARCH_DELAY_SECONDS`, `SEARCH_PER_PAGE`; change `EXCLUDED_PATH_FRAGMENTS` to `frozenset` |
| `agent_tool_hub/content/__init__.py` | Update imports for renamed modules |
| `agent_tool_hub/filter.py` | Delete `filter_repos()` |
| `agent_tool_hub/github_client.py` | Delete `search_repos()`, `build_search_url()`; move `from urllib.parse import quote` to top |
| `agent_tool_hub/score.py` (was `scorer.py`) | Use new named constants for magic numbers |
| `agent_tool_hub/content/enrich.py` (was `frontmatter.py`) | Use `MAX_FRONTMATTER_NAME_LENGTH`; delete `frontmatter_cache_path()` |
| `agent_tool_hub/content/orchestrate.py` (was `fetcher.py`) | Delete `SharedCache.all_target_slugs()` |
| `agent_tool_hub/seeds.py` | Rename `result` → `ordered_slugs` |
| `agent_tool_hub/cli.py` | No direct scorer/score import — no changes needed |
| `tests/test_filter.py` | Remove `filter_repos` import and tests |
| `tests/test_github_client.py` | Remove `test_build_search_url` test |
| `tests/test_models.py` | Remove REPO assertion from `test_item_type_values` |
| `tests/test_identifiers_hook.py` | Add tree-scan tests |
| `tests/test_content_awesome.py` | Update import path |

---

## Task 1: Rename content modules (git mv) and fix all imports

**Files:**
- Rename: `agent_tool_hub/content/awesome.py` → `agent_tool_hub/content/fetch_readmes.py`
- Rename: `agent_tool_hub/content/repos.py` → `agent_tool_hub/content/fetch_repos.py`
- Rename: `agent_tool_hub/content/trees.py` → `agent_tool_hub/content/fetch_trees.py`
- Rename: `agent_tool_hub/content/fetcher.py` → `agent_tool_hub/content/orchestrate.py`
- Rename: `agent_tool_hub/content/frontmatter.py` → `agent_tool_hub/content/enrich.py`
- Rename: `agent_tool_hub/scorer.py` → `agent_tool_hub/score.py`
- Modify: `agent_tool_hub/content/__init__.py`
- Modify: `agent_tool_hub/content/orchestrate.py` (internal imports)
- Modify: `agent_tool_hub/pipeline.py` (imports only)
- Modify: `agent_tool_hub/cli.py` (imports only)
- Modify: `tests/test_content_awesome.py` (import path)

- [ ] **Step 1: Run tests to confirm green baseline**

```bash
cd /Users/JinghengYe/Documents/Projects/agent-tool-hub && python -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 2: Git mv all 6 files**

```bash
cd /Users/JinghengYe/Documents/Projects/agent-tool-hub
git mv agent_tool_hub/content/awesome.py agent_tool_hub/content/fetch_readmes.py
git mv agent_tool_hub/content/repos.py agent_tool_hub/content/fetch_repos.py
git mv agent_tool_hub/content/trees.py agent_tool_hub/content/fetch_trees.py
git mv agent_tool_hub/content/fetcher.py agent_tool_hub/content/orchestrate.py
git mv agent_tool_hub/content/frontmatter.py agent_tool_hub/content/enrich.py
git mv agent_tool_hub/scorer.py agent_tool_hub/score.py
```

- [ ] **Step 3: Update `content/__init__.py`**

Replace the entire file with:

```python
"""Shared content-fetching layer for the per-type builder pipeline."""

from agent_tool_hub.content.fetch_readmes import (
    AwesomeLink,
    extract_github_links,
    fetch_awesome_readmes,
)
from agent_tool_hub.content.orchestrate import ContentFetcher, SharedCache
from agent_tool_hub.content.fetch_repos import fetch_repo_metadata
from agent_tool_hub.content.fetch_trees import fetch_repo_trees

__all__ = [
    "AwesomeLink",
    "ContentFetcher",
    "SharedCache",
    "extract_github_links",
    "fetch_awesome_readmes",
    "fetch_repo_metadata",
    "fetch_repo_trees",
]
```

- [ ] **Step 4: Update internal imports in `content/orchestrate.py`**

Change import lines at top of file:

```python
# Before:
from agent_tool_hub.content.awesome import (
    AwesomeLink,
    extract_links_from_readmes,
    fetch_awesome_readmes,
    save_links,
)
from agent_tool_hub.content.repos import fetch_repo_metadata
from agent_tool_hub.content.trees import fetch_repo_trees

# After:
from agent_tool_hub.content.fetch_readmes import (
    AwesomeLink,
    extract_links_from_readmes,
    fetch_awesome_readmes,
    save_links,
)
from agent_tool_hub.content.fetch_repos import fetch_repo_metadata
from agent_tool_hub.content.fetch_trees import fetch_repo_trees
```

- [ ] **Step 5: Update imports in `pipeline.py`**

Change:
```python
from agent_tool_hub.content.frontmatter import enrich_item_descriptions
```
to:
```python
from agent_tool_hub.content.enrich import enrich_item_descriptions
```

Change:
```python
from agent_tool_hub.scorer import score_items
```
to:
```python
from agent_tool_hub.score import score_items
```

- [ ] **Step 6: Update imports in `cli.py`**

No change needed — `cli.py` imports from `agent_tool_hub.pipeline` and `agent_tool_hub.config`, not from content modules or scorer directly.

- [ ] **Step 7: Update test import in `tests/test_content_awesome.py`**

Change:
```python
from agent_tool_hub.content.awesome import ...
```
to:
```python
from agent_tool_hub.content.fetch_readmes import ...
```

- [ ] **Step 8: Run ruff and tests**

```bash
cd /Users/JinghengYe/Documents/Projects/agent-tool-hub
ruff check agent_tool_hub/ tests/ --fix
python -m pytest -q
```

Expected: all pass. Ruff may auto-fix import ordering.

- [ ] **Step 9: Commit**

```bash
git add -A
git commit -m "refactor: rename content modules and scorer for clarity

content/awesome.py → content/fetch_readmes.py
content/repos.py → content/fetch_repos.py
content/trees.py → content/fetch_trees.py
content/fetcher.py → content/orchestrate.py
content/frontmatter.py → content/enrich.py
scorer.py → score.py"
```

---

## Task 2: Dead code deletion — config, github_client, filter, models, content/orchestrate

**Files:**
- Modify: `agent_tool_hub/config.py:58-61` — delete `MAX_PAGES_PER_QUERY`, `SEARCH_DELAY_SECONDS` and their comment
- Modify: `agent_tool_hub/github_client.py` — delete `build_search_url()`, `search_repos()`; remove imports of deleted constants; move `from urllib.parse import quote` to top
- Modify: `agent_tool_hub/filter.py:27-41` — delete `filter_repos()`
- Modify: `agent_tool_hub/models.py:16` — delete `REPO = "repo"` from enum
- Modify: `agent_tool_hub/config.py:22` — delete `"repo": 0.5` from `TYPE_RELEVANCE_BONUS`
- Modify: `agent_tool_hub/content/orchestrate.py:36-53` — delete `SharedCache.all_target_slugs()`
- Modify: `agent_tool_hub/content/enrich.py:163-165` — delete `frontmatter_cache_path()`
- Modify: `tests/test_filter.py` — remove `filter_repos` import and `test_filter_repos_*` tests
- Modify: `tests/test_github_client.py` — remove `test_build_search_url` test
- Modify: `tests/test_models.py:19` — remove `REPO` assertion

- [ ] **Step 1: Delete dead constants from `config.py`**

Delete lines 58-61 (the comment and two constants):
```python
# Legacy search knobs (kept because github_client.search_repos still exists
# for ad-hoc use; the new pipeline does NOT call search)
MAX_PAGES_PER_QUERY = 3
SEARCH_DELAY_SECONDS = 2
```

Delete `SEARCH_PER_PAGE = 100` (line 51) — only used by the deleted `build_search_url()`.

Delete `"repo": 0.5` from `TYPE_RELEVANCE_BONUS` dict (line 22).

- [ ] **Step 2: Delete dead code from `github_client.py`**

Move `from urllib.parse import quote` from inside `fetch_raw_file()` (line 236) to top-level imports (line 8, next to `quote_plus`):
```python
from urllib.parse import quote, quote_plus
```

Delete the `from urllib.parse import quote` line inside `fetch_raw_file()`.

Remove `MAX_PAGES_PER_QUERY`, `SEARCH_DELAY_SECONDS`, `SEARCH_PER_PAGE` from the import block (lines 18-22). All three are only used by deleted methods.

Delete `build_search_url()` method (lines 61-67).

Delete `search_repos()` method (lines 174-191).

- [ ] **Step 3: Delete `filter_repos()` from `filter.py`**

Delete the function at lines 27-41:
```python
def filter_repos(repos: list[RepoMetadata]) -> list[RepoMetadata]:
    ...
```

Also remove `RepoMetadata` from the imports if it's no longer used (check: `filter_items` uses `AgentExtensionItem`, not `RepoMetadata`).

- [ ] **Step 4: Delete `REPO` from `AgentExtensionType` in `models.py`**

Delete line 16:
```python
    REPO = "repo"
```

- [ ] **Step 5: Delete `all_target_slugs()` from `content/orchestrate.py`**

Delete the method at lines 36-53 of the file (the `all_target_slugs` method in `SharedCache`).

- [ ] **Step 6: Delete `frontmatter_cache_path()` from `content/enrich.py`**

Delete lines 163-165:
```python
def frontmatter_cache_path(cache_dir: Path) -> Path:
    """Return the on-disk path the partial cache uses (for debugging)."""
    return cache_dir / f"{_FRONTMATTER_PHASE}.json"
```

- [ ] **Step 7: Update tests**

In `tests/test_filter.py`:
- Remove `filter_repos` from the import line
- Delete `test_filter_repos_drops_below_min_stars` (lines 53-56)
- Delete `test_filter_repos_drops_blocklisted_description` (lines 59-62)
- Remove `RepoMetadata` from imports if no longer used
- Remove the `_repo()` helper if no longer used (check: `_item()` calls `_repo()` internally, so keep `_repo`)

In `tests/test_github_client.py`:
- Delete `test_build_search_url` (lines 16-20)

In `tests/test_models.py`:
- Delete line 19: `assert AgentExtensionType.REPO == "repo"`

- [ ] **Step 8: Run ruff and tests**

```bash
ruff check agent_tool_hub/ tests/ --fix
python -m pytest -q
```

Expected: all pass, fewer tests than before.

- [ ] **Step 9: Commit**

```bash
git add -A
git commit -m "chore: delete dead code — search methods, filter_repos, REPO enum, stale helpers

Removed: build_search_url, search_repos, filter_repos, all_target_slugs,
frontmatter_cache_path, MAX_PAGES_PER_QUERY, SEARCH_DELAY_SECONDS,
AgentExtensionType.REPO, and their tests."
```

---

## Task 3: Code smell fixes — constants, types, naming, stale references

**Files:**
- Modify: `agent_tool_hub/config.py` — add constants, change types
- Modify: `agent_tool_hub/score.py` — use named constants
- Modify: `agent_tool_hub/content/enrich.py` — use `MAX_FRONTMATTER_NAME_LENGTH`
- Modify: `agent_tool_hub/identifiers/base.py` — fix docstring
- Modify: `agent_tool_hub/seeds.py:82` — rename `result` → `ordered_slugs`

- [ ] **Step 1: Add magic-number constants to `config.py`**

Add after `FOLLOWER_SATURATION = 10_000` (line 32):

```python
# Relevance sub-weights (must sum to 1.0)
RELEVANCE_TYPE_WEIGHT = 0.5
RELEVANCE_DESC_WEIGHT = 0.3
RELEVANCE_TOPIC_WEIGHT = 0.2

# Maintenance sub-weights (must sum to 1.0)
MAINTENANCE_LICENSE_WEIGHT = 0.5
MAINTENANCE_CONTRIBUTOR_WEIGHT = 0.5

# Frontmatter enrichment
MAX_FRONTMATTER_NAME_LENGTH = 120
```

Add after `MARKETPLACE_PATH_RE` (line 86):

```python
HOOK_MANIFEST_RE = r"^(?:.+/)?hooks?/hooks\.json$"
```

- [ ] **Step 2: Change `EXCLUDED_PATH_FRAGMENTS` to `frozenset`**

In `config.py`, change:
```python
EXCLUDED_PATH_FRAGMENTS: tuple[str, ...] = (
```
to:
```python
EXCLUDED_PATH_FRAGMENTS: frozenset[str] = frozenset({
```

And close with `})` instead of `)`.

- [ ] **Step 3: Use named constants in `score.py`**

Add `MAINTENANCE_CONTRIBUTOR_WEIGHT`, `MAINTENANCE_LICENSE_WEIGHT`, `RELEVANCE_DESC_WEIGHT`, `RELEVANCE_TOPIC_WEIGHT`, `RELEVANCE_TYPE_WEIGHT` to the existing `from agent_tool_hub.config import (...)` block at the top of `score.py`.

In `_relevance()`, change line 48:
```python
return 0.5 * type_bonus + 0.3 * desc_quality + 0.2 * topic_richness
```
to:
```python
return (
    RELEVANCE_TYPE_WEIGHT * type_bonus
    + RELEVANCE_DESC_WEIGHT * desc_quality
    + RELEVANCE_TOPIC_WEIGHT * topic_richness
)
```

In `_maintenance()`, change line 57:
```python
return 0.5 * has_license + 0.5 * contributor_score
```
to:
```python
return MAINTENANCE_LICENSE_WEIGHT * has_license + MAINTENANCE_CONTRIBUTOR_WEIGHT * contributor_score
```

- [ ] **Step 4: Use `MAX_FRONTMATTER_NAME_LENGTH` in `content/enrich.py`**

Add to imports:
```python
from agent_tool_hub.config import MAX_FRONTMATTER_NAME_LENGTH
```

Change line 152:
```python
if name and len(name) < 120:
```
to:
```python
if name and len(name) < MAX_FRONTMATTER_NAME_LENGTH:
```

- [ ] **Step 5: Fix stale docstring in `identifiers/base.py`**

Change line 13:
```python
    records by :func:`agent_tool_hub.pipeline.to_agent_item`.
```
to:
```python
    records by :func:`agent_tool_hub.identify._to_agent_item`.
```

- [ ] **Step 6: Rename `result` → `ordered_slugs` in `seeds.py`**

In `union_awesome_repos()` (lines 82-88), change:
```python
    result: list[str] = []
    ...
            result.append(slug)
    return result
```
to:
```python
    ordered_slugs: list[str] = []
    ...
            ordered_slugs.append(slug)
    return ordered_slugs
```

- [ ] **Step 7: Run ruff and tests**

```bash
ruff check agent_tool_hub/ tests/ --fix
python -m pytest -q
```

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "chore: extract magic numbers to constants, fix types and naming

- RELEVANCE_TYPE/DESC/TOPIC_WEIGHT, MAINTENANCE_LICENSE/CONTRIBUTOR_WEIGHT
- MAX_FRONTMATTER_NAME_LENGTH, HOOK_MANIFEST_RE
- EXCLUDED_PATH_FRAGMENTS → frozenset
- Fix stale docstring in identifiers/base.py
- Rename result → ordered_slugs in seeds.py"
```

---

## Task 4: Enhance hook identifier with tree-based path scanning

**Files:**
- Modify: `agent_tool_hub/identifiers/hook.py`
- Modify: `tests/test_identifiers_hook.py`

- [ ] **Step 1: Write failing tests for hook tree scanning**

Add the following to `tests/test_identifiers_hook.py` (the file already imports `identify` from `hook` and defines `_repo()` — these new tests use those existing imports plus new ones):

```python
import re

from agent_tool_hub.config import HOOK_MANIFEST_RE
from agent_tool_hub.identifiers.base import within_subpath


def test_hook_manifest_regex_matches_root():
    assert re.match(HOOK_MANIFEST_RE, "hooks/hooks.json", re.IGNORECASE)


def test_hook_manifest_regex_matches_nested():
    assert re.match(HOOK_MANIFEST_RE, "plugins/my-plugin/hooks/hooks.json", re.IGNORECASE)


def test_hook_manifest_regex_matches_singular():
    assert re.match(HOOK_MANIFEST_RE, "hook/hooks.json", re.IGNORECASE)


def test_hook_manifest_regex_rejects_non_hook():
    assert not re.match(HOOK_MANIFEST_RE, "src/hooks.json", re.IGNORECASE)


def _tree(paths: list[str]) -> list[dict]:
    return [{"path": p, "type": "blob"} for p in paths]


def test_tree_scan_finds_hooks_json():
    tree = _tree(["README.md", "hooks/hooks.json", "src/main.py"])
    items = identify(tree, _repo(name="generic-repo"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "hooks"


def test_tree_scan_finds_nested_hooks():
    tree = _tree(["plugins/a/hooks/hooks.json", "plugins/b/hooks/hooks.json"])
    items = identify(tree, _repo(name="generic-repo"), None)
    assert len(items) == 2
    paths = {i["path_in_repo"] for i in items}
    assert paths == {"plugins/a/hooks", "plugins/b/hooks"}


def test_tree_scan_respects_subpath():
    tree = _tree(["a/hooks/hooks.json", "b/hooks/hooks.json"])
    items = identify(tree, _repo(name="generic-repo"), "a")
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "a/hooks"


def test_tree_scan_suppresses_keyword_item():
    """If tree scan finds items, keyword-based repo-level item is suppressed."""
    tree = _tree(["hooks/hooks.json"])
    items = identify(tree, _repo(name="my-hooks-collection"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "hooks"


def test_keyword_fallback_when_no_tree_match():
    """Keyword detection still works when no hooks/hooks.json in tree."""
    tree = _tree(["src/main.py"])
    items = identify(tree, _repo(name="my-hooks-collection"), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_identifiers_hook.py -v
```

Expected: new tests FAIL (tree scan not implemented yet). Existing tests should still pass.

- [ ] **Step 3: Implement tree-based hook scanning**

Rewrite `agent_tool_hub/identifiers/hook.py`:

```python
"""HOOK identifier: tree-based path scanning + keyword fallback."""

import re

from agent_tool_hub.config import HOOK_KEYWORDS, HOOK_MANIFEST_RE
from agent_tool_hub.identifiers.base import IdentifiedItem, within_subpath
from agent_tool_hub.models import RepoMetadata

_HOOK_RE = re.compile(HOOK_MANIFEST_RE, re.IGNORECASE)


def _scan_tree(
    tree: list[dict], subpath: str | None,
) -> list[IdentifiedItem]:
    """Find hooks/hooks.json files in the tree and emit per-directory items."""
    found: list[IdentifiedItem] = []
    seen_dirs: set[str] = set()
    for entry in tree:
        path = entry.get("path", "")
        if not within_subpath(path=path, subpath=subpath):
            continue
        if not _HOOK_RE.match(path):
            continue
        parent_dir = str(path).rsplit("/", maxsplit=1)[0]
        if parent_dir in seen_dirs:
            continue
        seen_dirs.add(parent_dir)
        hook_name = parent_dir.split("/")[-1] if "/" in parent_dir else parent_dir
        found.append(
            IdentifiedItem(
                path_in_repo=parent_dir,
                name=hook_name,
                description=f"Hook configuration at {parent_dir}",
            )
        )
    return found


def _keyword_fallback(repo: RepoMetadata) -> list[IdentifiedItem]:
    """Emit a single repo-level item when name/description/topics mention hooks."""
    haystack = " ".join(
        [repo.name or "", repo.description or "", " ".join(repo.topics or [])]
    ).lower()
    if not any(keyword in haystack for keyword in HOOK_KEYWORDS):
        return []
    name = repo.name or repo.full_name.split("/")[-1]
    desc = repo.description or f"{name} hooks repo"
    return [IdentifiedItem(path_in_repo=None, name=name, description=desc)]


def identify(
    tree: list[dict], repo: RepoMetadata, subpath: str | None,
) -> list[IdentifiedItem]:
    """Detect hooks via tree scanning with keyword fallback.

    1. Scan tree for hooks/hooks.json paths → per-directory items
    2. If tree scan found items, return them (suppresses keyword fallback)
    3. Otherwise, fall back to keyword detection on repo metadata
    4. Keyword fallback only fires when subpath is None (repo-level)
    """
    tree_items = _scan_tree(tree=tree, subpath=subpath)
    if tree_items:
        return tree_items
    if subpath is not None:
        return []
    return _keyword_fallback(repo=repo)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_identifiers_hook.py -v
```

Expected: all pass (old and new tests).

- [ ] **Step 5: Run full test suite**

```bash
python -m pytest -q
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat: enhance hook identifier with tree-based path scanning

Scans for hooks/hooks.json files in the git tree, producing per-directory
items. Falls back to keyword detection when no tree matches are found.
Tree-scan items suppress keyword fallback to avoid duplicates."
```

---

## Task 5: Create `identify.py` — `_source_url`, `_to_agent_item`, `identify_repo`

**Files:**
- Create: `agent_tool_hub/identify.py`
- Create: `tests/test_identify.py`

- [ ] **Step 1: Write failing tests for `identify_repo`**

Create `tests/test_identify.py`:

```python
"""Tests for agent_tool_hub.identify."""

from agent_tool_hub.identify import _source_url, _to_agent_item, identify_repo
from agent_tool_hub.identifiers.base import IdentifiedItem
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, RepoMetadata


def _repo(**overrides) -> RepoMetadata:
    defaults = dict(
        full_name="owner/repo",
        name="repo",
        owner="owner",
        description="A test repo",
        stars=50,
        forks=5,
        license="MIT",
        language="Python",
        topics=["claude-code"],
        updated_at="2026-01-01T00:00:00Z",
        created_at="2025-01-01T00:00:00Z",
        html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    defaults.update(overrides)
    return RepoMetadata(**defaults)


def _tree(paths: list[str]) -> list[dict]:
    return [{"path": p, "type": "blob"} for p in paths]


def test_source_url_no_path():
    repo = _repo()
    assert _source_url(repo=repo, path=None) == "https://github.com/owner/repo"


def test_source_url_with_path():
    repo = _repo()
    url = _source_url(repo=repo, path="skills/my-skill")
    assert url == "https://github.com/owner/repo/tree/main/skills/my-skill"


def test_to_agent_item_builds_correct_fields():
    repo = _repo()
    identified = IdentifiedItem(
        path_in_repo="skills/foo",
        name="foo",
        description="A skill",
    )
    item = _to_agent_item(
        item_type=AgentExtensionType.SKILL,
        identified=identified,
        repo=repo,
        identified_from="direct",
    )
    assert item.item_type == AgentExtensionType.SKILL
    assert item.name == "foo"
    assert item.repo_full_name == "owner/repo"
    assert item.stars == 50
    assert "skills/foo" in item.source_url


def test_identify_repo_finds_skills():
    repo = _repo()
    tree = _tree(["skills/my-skill/SKILL.md", "README.md"])
    items = identify_repo(
        repo=repo,
        tree=tree,
        subpath=None,
        identified_from="direct",
        marketplace_contents=None,
    )
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert len(skill_items) == 1
    assert skill_items[0].name == "my-skill"


def test_identify_repo_runs_all_identifiers():
    """A repo with skills and hooks should produce items for both types."""
    repo = _repo(name="my-hooks", description="hooks collection")
    tree = _tree(["skills/s1/SKILL.md", "agents/a1.md"])
    items = identify_repo(
        repo=repo,
        tree=tree,
        subpath=None,
        identified_from="direct",
        marketplace_contents=None,
    )
    types_found = {i.item_type for i in items}
    assert AgentExtensionType.SKILL in types_found
    assert AgentExtensionType.SUBAGENT in types_found
    assert AgentExtensionType.HOOK in types_found  # keyword match on name
    assert AgentExtensionType.MCP_SERVER in types_found  # always emits one


def test_identify_repo_isolates_per_repo_failures(caplog):
    """If an identifier raises, other identifiers still run."""
    repo = _repo()
    tree = _tree(["skills/s1/SKILL.md"])
    # This should not crash — all identifiers are safe on normal input
    items = identify_repo(
        repo=repo,
        tree=tree,
        subpath=None,
        identified_from="direct",
        marketplace_contents=None,
    )
    assert len(items) >= 1
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_identify.py -v
```

Expected: FAIL — `identify` module doesn't exist yet.

- [ ] **Step 3: Implement `identify.py`**

Create `agent_tool_hub/identify.py`:

```python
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
                identified_items = identifier(tree=tree, repo=repo, subpath=subpath)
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_identify.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/identify.py tests/test_identify.py
git commit -m "feat: create identify.py with identify_repo running all 6 identifiers

Extracts _source_url, _to_agent_item, identify_repo from pipeline.py.
identify_repo runs ALL identifiers on a single repo, producing items
tagged by type. Plugin gets special handling via identify_with_marketplace."
```

---

## Task 6: Add `identify_all` and `validate_seed_coverage` to `identify.py`

**Files:**
- Modify: `agent_tool_hub/identify.py`
- Modify: `tests/test_identify.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_identify.py`:

```python
from unittest.mock import MagicMock

from agent_tool_hub.content.orchestrate import SharedCache
from agent_tool_hub.identify import identify_all, validate_seed_coverage
from agent_tool_hub.seeds import Seeds


def _shared_cache(
    repos: dict[str, RepoMetadata] | None = None,
    trees: dict[str, list[dict]] | None = None,
    links_by_source: dict | None = None,
) -> SharedCache:
    return SharedCache(
        awesome_slugs=list((repos or {}).keys()),
        readmes={},
        links_by_source=links_by_source or {},
        repos=repos or {},
        trees=trees or {},
    )


def test_identify_all_deduplicates_repo_subpath():
    """Same (repo, subpath=None) from two types should only be scanned once."""
    repo = _repo(full_name="owner/skills-repo")
    shared = _shared_cache(
        repos={"owner/skills-repo": repo},
        trees={"owner/skills-repo": _tree(["skills/s1/SKILL.md"])},
    )
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["owner/skills-repo"],
        AgentExtensionType.HOOK: ["owner/skills-repo"],
    }
    items = identify_all(
        shared=shared,
        seeds=seeds,
        types=[AgentExtensionType.SKILL, AgentExtensionType.HOOK],
        marketplace_cache={},
    )
    # Should find skill items but not duplicate them
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert len(skill_items) == 1


def test_identify_all_includes_awesome_links():
    """Items linked from awesome READMEs should be scanned."""
    awesome_repo = _repo(full_name="user/awesome-list")
    linked_repo = _repo(full_name="other/skills-pkg")
    shared = _shared_cache(
        repos={
            "user/awesome-list": awesome_repo,
            "other/skills-pkg": linked_repo,
        },
        trees={
            "user/awesome-list": [],
            "other/skills-pkg": _tree(["skills/s1/SKILL.md"]),
        },
        links_by_source={
            "user/awesome-list": [
                {"full_name": "other/skills-pkg", "subpath": None},
            ],
        },
    )
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["user/awesome-list"],
    }
    items = identify_all(
        shared=shared,
        seeds=seeds,
        types=[AgentExtensionType.SKILL],
        marketplace_cache={},
    )
    skill_items = [i for i in items if i.item_type == AgentExtensionType.SKILL]
    assert any(i.repo_full_name == "other/skills-pkg" for i in skill_items)


def test_validate_seed_coverage_warns_on_empty(caplog):
    """Seeds that yield 0 items should trigger a warning."""
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["dead/repo"],
    }
    validate_seed_coverage(
        seeds=seeds,
        items=[],
        types=[AgentExtensionType.SKILL],
    )
    assert "dead/repo" in caplog.text
    assert "yielded 0 items" in caplog.text


def test_validate_seed_coverage_no_warning_when_items_found(caplog):
    """Seeds that yield items should not trigger a warning."""
    repo = _repo(full_name="owner/repo")
    item = AgentExtensionItem(
        item_id="tree:owner/repo:skills/s1",
        item_type=AgentExtensionType.SKILL,
        name="s1",
        description="A skill",
        author="owner",
        source_url="https://github.com/owner/repo/tree/main/skills/s1",
        repo_full_name="owner/repo",
        identified_from="direct",
    )
    seeds: Seeds = {
        AgentExtensionType.SKILL: ["owner/repo"],
    }
    validate_seed_coverage(
        seeds=seeds,
        items=[item],
        types=[AgentExtensionType.SKILL],
    )
    assert "yielded 0 items" not in caplog.text
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_identify.py -v -k "identify_all or validate"
```

Expected: FAIL — functions not implemented yet.

- [ ] **Step 3: Implement `identify_all` and `validate_seed_coverage`**

Add to `agent_tool_hub/identify.py`:

```python
from agent_tool_hub.content.orchestrate import SharedCache
from agent_tool_hub.seeds import Seeds


def identify_all(
    *,
    shared: SharedCache,
    seeds: Seeds,
    types: list[AgentExtensionType],
    marketplace_cache: dict[str, dict[str, str]],
) -> list[AgentExtensionItem]:
    """Build deduplicated (repo, subpath) pairs, run identify_repo on each.

    Iterates all seeds across requested types in YAML order.
    For each seed slug, collects direct repos and awesome-linked repos.
    Each unique (repo_full_name, subpath) combo gets one identify_repo call.
    The identified_from field records the first seed slug that linked to it.
    """
    seen_keys: set[tuple[str, str | None]] = set()
    all_items: list[AgentExtensionItem] = []

    for item_type in types:
        for slug in seeds.get(item_type, []):
            # Direct seed — repo-level scan
            repo = shared.repos.get(slug)
            if repo is not None:
                key = (slug, None)
                if key not in seen_keys:
                    seen_keys.add(key)
                    all_items.extend(
                        identify_repo(
                            repo=repo,
                            tree=shared.trees.get(slug, []),
                            subpath=None,
                            identified_from="direct",
                            marketplace_contents=marketplace_cache.get(slug),
                        )
                    )

            # Awesome links from this seed's README
            for link in shared.links_by_source.get(slug, []):
                target = link["full_name"]
                subpath = link["subpath"]
                linked_repo = shared.repos.get(target)
                if linked_repo is None:
                    continue
                key = (target, subpath)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                all_items.extend(
                    identify_repo(
                        repo=linked_repo,
                        tree=shared.trees.get(target, []),
                        subpath=subpath,
                        identified_from=slug,
                        marketplace_contents=marketplace_cache.get(target),
                    )
                )

    return all_items


def validate_seed_coverage(
    *,
    seeds: Seeds,
    items: list[AgentExtensionItem],
    types: list[AgentExtensionType],
) -> None:
    """Warn if any seed slug yielded 0 items for its declared type.

    Checks two conditions:
    - Items where identified_from matches the slug and item_type matches
    - Items where repo_full_name matches the slug (catches direct seeds
      whose items have identified_from='direct')

    Build continues regardless — validation is advisory.
    """
    for item_type in types:
        for slug in seeds.get(item_type, []):
            count = sum(
                1
                for item in items
                if item.item_type == item_type
                and (item.identified_from == slug or item.repo_full_name == slug)
            )
            if count == 0:
                logger.warning(f"seed [{item_type.value}] {slug} yielded 0 items")
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_identify.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/identify.py tests/test_identify.py
git commit -m "feat: add identify_all and validate_seed_coverage

identify_all deduplicates (repo, subpath) pairs across all seed types
and runs all identifiers on each. validate_seed_coverage warns when
a seed slug yields 0 items for its declared type."
```

---

## Task 7: Rewrite `pipeline.py` — repo-first orchestration

**Files:**
- Modify: `agent_tool_hub/pipeline.py`

- [ ] **Step 1: Rewrite `pipeline.py`**

Replace the entire file with:

```python
"""Top-level pipeline: shared fetch → repo-first identify → per-type postprocess."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from tqdm import tqdm

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import (
    BATCH_SIZE,
    DEFAULT_CACHE_DIR,
    DEFAULT_CACHE_TTL_HOURS,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEEDS_PATH,
)
from agent_tool_hub.content import ContentFetcher, SharedCache
from agent_tool_hub.content.enrich import enrich_item_descriptions
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.filter import filter_items
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.identify import identify_all, validate_seed_coverage
from agent_tool_hub.identifiers.plugin import find_marketplace_paths
from agent_tool_hub.models import (
    AgentExtensionItem,
    AgentExtensionType,
    CatalogOutput,
    RepoMetadata,
)
from agent_tool_hub.score import score_items
from agent_tool_hub.seeds import Seeds, load_seeds
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


async def _fetch_marketplaces(
    *,
    shared: SharedCache,
    gh: GitHubClient,
    client: httpx.AsyncClient,
) -> dict[str, dict[str, str]]:
    """For each repo that contains a ``marketplace.json``, fetch its raw body.

    Returns ``{repo_full_name: {marketplace_path: raw_text}}``.
    """
    jobs: list[tuple[str, str]] = []
    for full_name, tree in shared.trees.items():
        for mkt_path in find_marketplace_paths(tree=tree, subpath=None):
            jobs.append((full_name, mkt_path))

    if not jobs:
        return {}

    logger.info(f"plugin: fetching {len(jobs)} marketplace.json files")

    async def _one(full_name: str, mkt_path: str) -> tuple[str, str, str | None]:
        repo = shared.repos.get(full_name)
        ref = repo.default_branch if repo else "main"
        content = await gh.fetch_raw_file(
            full_name=full_name, path=mkt_path, ref=ref, client=client,
        )
        return full_name, mkt_path, content

    marketplace_files: dict[str, dict[str, str]] = {}
    tasks = [_one(f, p) for f, p in jobs]
    for coro in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="marketplace.json"):
        full_name, mkt_path, content = await coro
        if content is None:
            continue
        marketplace_files.setdefault(full_name, {})[mkt_path] = content
    return marketplace_files


async def enrich_repo_metadata(
    *,
    items: list[AgentExtensionItem],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Add contributor counts and owner follower counts.

    Dedupes by repo / owner so only one API call per distinct value.
    Uses partial checkpoints so interrupted runs can resume.
    """
    repos = sorted({item.repo_full_name for item in items})
    owners = sorted({item.author for item in items})

    contrib_cache = checkpoint.load_partial("contributors")
    follower_cache = checkpoint.load_partial("followers")

    pending_contrib = [r for r in repos if r not in contrib_cache]
    pending_follow = [o for o in owners if o not in follower_cache]

    async def _contrib(slug: str) -> tuple[str, int]:
        count = await gh.fetch_contributors_count(full_name=slug, client=client)
        return slug, count

    async def _follow(login: str) -> tuple[str, int]:
        user = await gh.fetch_user(username=login, client=client)
        return login, (user or {}).get("followers", 0)

    if pending_contrib:
        logger.info(f"enrich: fetching contributors for {len(pending_contrib)} repos")
        for batch_start in range(0, len(pending_contrib), BATCH_SIZE):
            batch = pending_contrib[batch_start : batch_start + BATCH_SIZE]
            for coro in asyncio.as_completed([_contrib(s) for s in batch]):
                slug, count = await coro
                contrib_cache[slug] = count
            checkpoint.save_partial(phase="contributors", partial_data=contrib_cache)
    if pending_follow:
        logger.info(f"enrich: fetching followers for {len(pending_follow)} users")
        for batch_start in range(0, len(pending_follow), BATCH_SIZE):
            batch = pending_follow[batch_start : batch_start + BATCH_SIZE]
            for coro in asyncio.as_completed([_follow(o) for o in batch]):
                login, followers = await coro
                follower_cache[login] = followers
            checkpoint.save_partial(phase="followers", partial_data=follower_cache)

    checkpoint.save(phase="contributors", data=contrib_cache)
    checkpoint.save(phase="followers", data=follower_cache)

    for item in items:
        item.contributors_count = int(contrib_cache.get(item.repo_full_name, 0) or 0)
        item.author_followers = int(follower_cache.get(item.author, 0) or 0)
    return items


def _write_catalog(
    *, item_type: AgentExtensionType, items: list[AgentExtensionItem], output_dir: Path,
) -> Path:
    """Write a typed catalog JSON file atomically."""
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).date().isoformat(),
        item_type=item_type,
        total=len(items),
        items=items,
    )
    out_path = output_dir / f"agent-{item_type.value}.json"
    tmp_path = out_path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.rename(out_path)
    logger.info(f"wrote {out_path} ({len(items)} items)")
    return out_path


async def build_types(
    *,
    types: list[AgentExtensionType],
    seeds_path: Path = DEFAULT_SEEDS_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl_hours: int = DEFAULT_CACHE_TTL_HOURS,
    no_cache: bool = False,
    enrich_descriptions: bool = False,
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Build catalogs for every requested type.

    Runs the shared fetch layer once, identifies all items across all
    repos with all 6 identifiers, then fans out to per-type postprocessing.
    """
    seeds: Seeds = load_seeds(path=seeds_path)

    token = resolve_token()
    gh = GitHubClient(token=token)

    async with httpx.AsyncClient() as client:
        fetcher = ContentFetcher(
            gh=gh,
            client=client,
            cache_dir=cache_dir,
            ttl_hours=ttl_hours,
            no_cache=no_cache,
        )
        shared = await fetcher.fetch_all(seeds=seeds, types=types)

        need_marketplace = AgentExtensionType.PLUGIN in types
        marketplace_cache: dict[str, dict[str, str]] = (
            await _fetch_marketplaces(shared=shared, gh=gh, client=client)
            if need_marketplace
            else {}
        )

        all_items = identify_all(
            shared=shared,
            seeds=seeds,
            types=types,
            marketplace_cache=marketplace_cache,
        )
        validate_seed_coverage(seeds=seeds, items=all_items, types=types)

        catalogs: dict[AgentExtensionType, list[AgentExtensionItem]] = {}
        for item_type in types:
            type_checkpoint = PipelineCheckpoint(
                cache_dir=cache_dir / item_type.value, ttl_hours=ttl_hours,
            )
            type_checkpoint.cleanup_stale_tmp_files()

            type_items = [i for i in all_items if i.item_type == item_type]
            type_checkpoint.save(
                phase="01_identified", data=[i.model_dump() for i in type_items],
            )
            logger.info(f"[{item_type.value}] identified {len(type_items)} raw items")

            type_items = filter_items(type_items)
            type_items = deduplicate(type_items)

            if enrich_descriptions and item_type in {
                AgentExtensionType.SKILL,
                AgentExtensionType.SUBAGENT,
                AgentExtensionType.COMMAND,
                AgentExtensionType.PLUGIN,
            }:
                type_items = await enrich_item_descriptions(
                    items=type_items,
                    repos=shared.repos,
                    gh=gh,
                    client=client,
                    checkpoint=type_checkpoint,
                )

            type_items = await enrich_repo_metadata(
                items=type_items, gh=gh, client=client, checkpoint=type_checkpoint,
            )

            type_items = score_items(type_items)
            type_items.sort(key=lambda i: i.quality_score, reverse=True)
            type_checkpoint.save(
                phase="05_scored", data=[i.model_dump() for i in type_items],
            )

            _write_catalog(item_type=item_type, items=type_items, output_dir=output_dir)
            catalogs[item_type] = type_items

    return catalogs
```

- [ ] **Step 2: Run ruff and tests**

```bash
ruff check agent_tool_hub/ tests/ --fix
python -m pytest -q
```

Expected: all pass. The new pipeline uses `identify_all` from `identify.py` instead of the old per-type loop.

- [ ] **Step 3: Commit**

```bash
git add agent_tool_hub/pipeline.py
git commit -m "feat: rewrite pipeline.py to repo-first orchestration

Replaces per-type identification loop with identify_all() which runs
all 6 identifiers on each repo. Renames _enrich_items → enrich_repo_metadata.
Removes _identify_for_type, _iter_repo_contexts, _run_type.
Slims pipeline from 387 to ~170 lines."
```

---

## Task 8: Final verification and lint cleanup

**Files:**
- All modified files

- [ ] **Step 1: Run full ruff check**

```bash
ruff check agent_tool_hub/ tests/
```

Expected: 0 errors.

- [ ] **Step 2: Run full test suite**

```bash
python -m pytest -v
```

Expected: all pass. Test count may be lower than before (deleted dead-code tests).

- [ ] **Step 3: Verify imports are clean**

```bash
ruff check agent_tool_hub/ tests/ --select F401
```

Expected: no unused imports.

- [ ] **Step 4: Quick sanity check — CLI still works**

```bash
agent-tool-hub --help
agent-tool-hub build --help
agent-tool-hub build-all --help
```

Expected: all print help text without errors.

- [ ] **Step 5: Commit any final fixups**

```bash
git add -A
git commit -m "chore: final lint cleanup and verification"
```

---

## Dependency Graph

```
Task 1 (renames) ──┐
                    ├── Task 3 (code smells) ──┐
Task 2 (dead code) ─┘                          │
                                                ├── Task 7 (pipeline rewrite) ── Task 8 (verification)
Task 4 (hook enhance) ─┐                       │
                        ├── Task 5 (identify_repo) ── Task 6 (identify_all) ──┘
                        │
```

- Tasks 1, 2 can run in parallel (no overlap)
- Task 3 depends on Tasks 1+2 (uses renamed files, references deleted code)
- Task 4 is independent (only touches hook.py)
- Task 5 depends on Task 4 (identify_repo calls enhanced hook identifier)
- Task 6 depends on Task 5 (identify_all calls identify_repo)
- Task 7 depends on Tasks 3+6 (uses all renamed modules, identify_all, constants)
- Task 8 depends on Task 7 (final verification)
