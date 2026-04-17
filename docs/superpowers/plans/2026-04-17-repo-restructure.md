# Repo Restructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restructure `agent_tool_hub/` into phase-grouped folders (`fetch/`, `identify/`, `enrich/`, `validate/`, `utils/`), flatten shared primitives at root, split responsibilities out of `pipeline.py`, and apply 13 function renames plus 2 model field renames. No behavior changes.

**Architecture:** Keep `pipeline.py` as plain function composition (no `Pipeline` class, no `Stage` interface). Shared primitives (`models`, `config`, `seeds`, `errors`, `github_client`, `checkpoint`) live at package root. Phase folders group cohesive multi-file units. `utils/` holds only generic helpers with zero `agent_tool_hub.*` imports. `validate/` adopts the per-type folder shape already used by `identify/` to surface the per-type extensibility pattern.

**Tech Stack:** Python 3.11+, Pydantic, httpx, Click, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-04-17-repo-restructure-design.md` — read it before starting.

**Nature of this plan:** This is a restructure, not a feature build. The existing test suite (30+ test files) is the primary verification. **After every task, the full test suite must pass.** New tests are written only where new code is introduced (Task 1: `utils/atomic_write.py`). For every other task, the test step is: run existing tests, confirm green.

---

## Preflight

- [ ] **Step 0.1: Confirm clean working tree**

Run: `git status`
Expected: `nothing to commit, working tree clean` OR only uncommitted changes from the current restructure worktree. If there are unrelated changes, stop and resolve before starting.

- [ ] **Step 0.2: Run the full baseline test suite to establish green state**

Run: `python -m pytest -q`
Expected: all tests pass. Record the passing count; you will compare against it after each task.

- [ ] **Step 0.3: Verify Python version**

Run: `python --version`
Expected: `Python 3.11` or higher (the codebase uses `tomllib` and `StrEnum`).

---

## Task 1: Create `utils/` package

**Files:**
- Create: `agent_tool_hub/utils/__init__.py`
- Create: `agent_tool_hub/utils/logging.py`
- Create: `agent_tool_hub/utils/atomic_write.py`
- Create: `tests/test_utils_atomic_write.py`
- Delete: `agent_tool_hub/utils.py`
- Modify: every file currently doing `from agent_tool_hub.utils import get_logger` (17 files)
- Modify: `agent_tool_hub/checkpoint.py` (use `atomic_write_text` instead of `self._atomic_write`)

**Goal of the task:** Replace the single-module `utils.py` with a `utils/` package. Move logging helpers into `utils/logging.py` unchanged. Extract the atomic-write pattern from `checkpoint._atomic_write` into a reusable `utils/atomic_write.py`. Update all importers.

- [ ] **Step 1.1: Create the `utils/` package directory**

Create the empty package init:

```python
# agent_tool_hub/utils/__init__.py
"""Generic utilities with zero imports from agent_tool_hub.*."""
```

- [ ] **Step 1.2: Create `utils/logging.py` by copying `utils.py` verbatim**

Create `agent_tool_hub/utils/logging.py` with the exact content of the current `agent_tool_hub/utils.py`:

```python
"""Shared utilities for agent tool hub."""

import logging
from datetime import datetime

from agent_tool_hub.config import LOG_DIR

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name."""
    return logging.getLogger(name)


def setup_logging(verbose: bool = False) -> None:
    """Configure root logger with console and file handlers."""
    log_level = logging.DEBUG if verbose else logging.INFO

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root_logger.addHandler(console_handler)

    LOG_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    file_handler = logging.FileHandler(
        LOG_DIR / f"agent_tool_hub_{timestamp}.log", encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root_logger.addHandler(file_handler)
```

Note: this module imports from `agent_tool_hub.config` (for `LOG_DIR`). That violates the "zero `agent_tool_hub.*` imports" rule. **This is a known gap** — `LOG_DIR` is a path constant and is the only project-specific thing in this file. Accept the import for this task; the rule applies to future additions to `utils/`, and `logging.py` is grandfathered in with this single cross-import. A follow-up could parameterize `setup_logging(log_dir=...)` to remove even this import, but that's out of scope.

- [ ] **Step 1.3: Write failing test for `atomic_write_text`**

Create `tests/test_utils_atomic_write.py`:

```python
"""Tests for agent_tool_hub.utils.atomic_write."""

from pathlib import Path

import pytest

from agent_tool_hub.utils.atomic_write import atomic_write_text


def test_atomic_write_creates_parent_dirs(tmp_path: Path):
    target = tmp_path / "sub" / "dir" / "file.json"
    atomic_write_text(path=target, content='{"ok": true}')
    assert target.read_text(encoding="utf-8") == '{"ok": true}'


def test_atomic_write_overwrites_existing(tmp_path: Path):
    target = tmp_path / "file.txt"
    target.write_text("old", encoding="utf-8")
    atomic_write_text(path=target, content="new")
    assert target.read_text(encoding="utf-8") == "new"


def test_atomic_write_leaves_no_tmp_on_success(tmp_path: Path):
    target = tmp_path / "file.txt"
    atomic_write_text(path=target, content="hello")
    tmp_files = list(tmp_path.glob("*.tmp"))
    assert tmp_files == []


def test_atomic_write_writes_utf8(tmp_path: Path):
    target = tmp_path / "unicode.txt"
    atomic_write_text(path=target, content="héllo 🌍")
    assert target.read_text(encoding="utf-8") == "héllo 🌍"
```

- [ ] **Step 1.4: Run the failing test**

Run: `python -m pytest tests/test_utils_atomic_write.py -v`
Expected: all four tests FAIL with `ModuleNotFoundError: No module named 'agent_tool_hub.utils.atomic_write'`.

- [ ] **Step 1.5: Implement `utils/atomic_write.py`**

Create `agent_tool_hub/utils/atomic_write.py`:

```python
"""Atomic file writes via tmp-file + rename."""

from pathlib import Path


def atomic_write_text(path: Path, content: str) -> None:
    """Write ``content`` to ``path`` atomically.

    Creates parent directories if needed. Writes to ``path.tmp`` first,
    then renames to ``path``. On success, no ``.tmp`` file remains. If
    the process crashes mid-write, the target file is either unchanged
    or a stale ``.tmp`` is left behind (callers should clean these up
    with their own sweep).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    tmp_path.rename(path)
```

Note on tmp-suffix scheme: the existing `checkpoint._atomic_write` uses `path.with_suffix(".tmp")` which *replaces* the original suffix (e.g., `foo.json` → `foo.tmp`). The new version uses `path.suffix + ".tmp"` which *appends* (e.g., `foo.json` → `foo.json.tmp`). Appending is safer because two files with different extensions don't collide on their `.tmp` form. This is a minor behavior improvement, not a regression — the checkpoint's `cleanup_stale_tmp_files` uses `glob("*.tmp")` which matches both schemes.

- [ ] **Step 1.6: Run the tests and verify they pass**

Run: `python -m pytest tests/test_utils_atomic_write.py -v`
Expected: all four tests PASS.

- [ ] **Step 1.7: Update `checkpoint.py` to use the new helper**

In `agent_tool_hub/checkpoint.py`:

Replace the import line:

```python
from agent_tool_hub.utils import get_logger
```

with:

```python
from agent_tool_hub.utils.atomic_write import atomic_write_text
from agent_tool_hub.utils.logging import get_logger
```

Replace the `_atomic_write` method body (lines 98-103):

```python
    def _atomic_write(self, path: Path, content: str) -> None:
        """Write content atomically via tmp file + rename."""
        atomic_write_text(path=path, content=content)
```

(Keep the method as a thin wrapper — internal callers use `self._atomic_write`, so preserving the method avoids a wider edit in this task. A follow-up could inline it, but that's out of scope.)

- [ ] **Step 1.8: Update all other importers of `agent_tool_hub.utils`**

Find them:

Run: `grep -rn "from agent_tool_hub.utils import" agent_tool_hub/ tests/`

Replace every occurrence of `from agent_tool_hub.utils import get_logger` with `from agent_tool_hub.utils.logging import get_logger`. Same for `setup_logging` if present.

Files expected to need this change (based on current grep): `agent_tool_hub/cli.py`, `agent_tool_hub/checkpoint.py` (done in 1.7), `agent_tool_hub/dedup.py`, `agent_tool_hub/filter.py`, `agent_tool_hub/github_client.py`, `agent_tool_hub/identify.py`, `agent_tool_hub/pipeline.py`, `agent_tool_hub/score.py`, `agent_tool_hub/seeds.py`, `agent_tool_hub/validate.py`, `agent_tool_hub/content/enrich.py`, `agent_tool_hub/content/fetch_readmes.py`, `agent_tool_hub/content/fetch_repos.py`, `agent_tool_hub/content/fetch_trees.py`, `agent_tool_hub/content/orchestrate.py`, `agent_tool_hub/identifiers/hook.py`, `agent_tool_hub/identifiers/mcp_server.py`, `agent_tool_hub/identifiers/plugin.py`.

- [ ] **Step 1.9: Delete the old `utils.py`**

Run: `rm agent_tool_hub/utils.py`

- [ ] **Step 1.10: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass, including the 4 new ones from 1.3. Pass count should be baseline + 4.

- [ ] **Step 1.11: Commit**

```bash
git add agent_tool_hub/utils/ agent_tool_hub/checkpoint.py agent_tool_hub/cli.py \
        agent_tool_hub/dedup.py agent_tool_hub/filter.py agent_tool_hub/github_client.py \
        agent_tool_hub/identify.py agent_tool_hub/pipeline.py agent_tool_hub/score.py \
        agent_tool_hub/seeds.py agent_tool_hub/validate.py \
        agent_tool_hub/content/ agent_tool_hub/identifiers/ \
        tests/test_utils_atomic_write.py
git rm agent_tool_hub/utils.py
git commit -m "$(cat <<'EOF'
refactor(utils): split utils.py into utils/ package

- utils/logging.py holds the existing get_logger/setup_logging.
- utils/atomic_write.py is new: extracted from checkpoint._atomic_write
  for reuse by the upcoming catalog_writer.py. Appends .tmp suffix
  instead of replacing, which is safer for files with distinct
  extensions.
- Update 18 importers to use the new paths.

Part of the repo restructure. See docs/superpowers/specs/
2026-04-17-repo-restructure-design.md.
EOF
)"
```

---

## Task 2: Create `fetch/` package

**Files:**
- Create: `agent_tool_hub/fetch/__init__.py`
- Create: `agent_tool_hub/fetch/shared_cache.py`
- Create: `agent_tool_hub/fetch/fetcher.py`
- Create: `agent_tool_hub/fetch/marketplaces.py`
- Move: `agent_tool_hub/content/fetch_readmes.py` → `agent_tool_hub/fetch/awesome_readmes.py`
- Move: `agent_tool_hub/content/fetch_repos.py` → `agent_tool_hub/fetch/repo_metadata.py`
- Move: `agent_tool_hub/content/fetch_trees.py` → `agent_tool_hub/fetch/repo_trees.py`
- Modify: `agent_tool_hub/pipeline.py` (remove `_fetch_marketplaces`, update imports)
- Modify: `tests/test_content_awesome.py` → `tests/test_fetch_awesome.py` (rename + update imports)
- Modify: any other test importing from `agent_tool_hub.content.*`

**Goal of the task:** Move the shared-fetch layer from `content/` (ambiguous name) to `fetch/` (names the phase). Split `orchestrate.py` into `shared_cache.py` (dataclass) + `fetcher.py` (function — class dissolves). Extract `_fetch_marketplaces` from `pipeline.py` into `fetch/marketplaces.py`. `content/enrich.py` stays put for now (Task 4).

- [ ] **Step 2.1: Create `fetch/__init__.py` with public re-exports**

Create `agent_tool_hub/fetch/__init__.py`:

```python
"""Phase 1: shared fetch layer (awesome READMEs → repo metadata → trees)."""

from agent_tool_hub.fetch.awesome_readmes import (
    AwesomeLink,
    extract_github_links,
    extract_links_from_readmes,
    fetch_awesome_readmes,
    save_links_checkpoint,
)
from agent_tool_hub.fetch.fetcher import fetch_shared_content
from agent_tool_hub.fetch.marketplaces import fetch_marketplace_files
from agent_tool_hub.fetch.repo_metadata import fetch_repo_metadata
from agent_tool_hub.fetch.repo_trees import fetch_repo_trees
from agent_tool_hub.fetch.shared_cache import SharedCache

__all__ = [
    "AwesomeLink",
    "SharedCache",
    "extract_github_links",
    "extract_links_from_readmes",
    "fetch_awesome_readmes",
    "fetch_marketplace_files",
    "fetch_repo_metadata",
    "fetch_repo_trees",
    "fetch_shared_content",
    "save_links_checkpoint",
]
```

Note: `save_links_checkpoint` is the renamed form of current `save_links`. The rename happens in this task.

- [ ] **Step 2.2: Move `fetch_readmes.py` → `awesome_readmes.py` and rename `save_links`**

Run: `git mv agent_tool_hub/content/fetch_readmes.py agent_tool_hub/fetch/awesome_readmes.py`

In the moved file, rename the function `save_links` → `save_links_checkpoint`. Find the definition and all call sites within the file and update.

Also update the logger `__name__` is unchanged (implicit via `get_logger(__name__)`, but note the logger name in logs will change from `agent_tool_hub.content.fetch_readmes` to `agent_tool_hub.fetch.awesome_readmes` — acceptable).

- [ ] **Step 2.3: Move `fetch_repos.py` → `repo_metadata.py` and rename helper**

Run: `git mv agent_tool_hub/content/fetch_repos.py agent_tool_hub/fetch/repo_metadata.py`

In the moved file, rename `_parsed_to_metadata` → `_api_response_to_metadata`. Find the definition and all call sites within the file and update.

- [ ] **Step 2.4: Move `fetch_trees.py` → `repo_trees.py`**

Run: `git mv agent_tool_hub/content/fetch_trees.py agent_tool_hub/fetch/repo_trees.py`

No renames inside this file.

- [ ] **Step 2.5: Split `orchestrate.py` — create `shared_cache.py`**

Create `agent_tool_hub/fetch/shared_cache.py`:

```python
"""SharedCache: in-memory snapshot of the shared fetch layer."""

from dataclasses import dataclass, field

from agent_tool_hub.fetch.awesome_readmes import AwesomeLink
from agent_tool_hub.models import RepoMetadata


@dataclass
class SharedCache:
    """In-memory snapshot of the shared fetch layer."""

    awesome_slugs: list[str] = field(default_factory=list)
    readmes: dict[str, str | None] = field(default_factory=dict)
    links_by_source: dict[str, list[AwesomeLink]] = field(default_factory=dict)
    repos: dict[str, RepoMetadata] = field(default_factory=dict)
    trees: dict[str, list[dict]] = field(default_factory=dict)
```

- [ ] **Step 2.6: Split `orchestrate.py` — create `fetcher.py` as a function**

Create `agent_tool_hub/fetch/fetcher.py`:

```python
"""Top-level shared fetch: awesome → links → metadata → trees."""

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import DEFAULT_SHARED_CACHE_SUBDIR, PipelineConfig
from agent_tool_hub.fetch.awesome_readmes import (
    extract_links_from_readmes,
    fetch_awesome_readmes,
    save_links_checkpoint,
)
from agent_tool_hub.fetch.repo_metadata import fetch_repo_metadata
from agent_tool_hub.fetch.repo_trees import fetch_repo_trees
from agent_tool_hub.fetch.shared_cache import SharedCache
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionType
from agent_tool_hub.seeds import Seeds, union_awesome_repos
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


async def fetch_shared_content(
    gh: GitHubClient,
    client: httpx.AsyncClient,
    config: PipelineConfig,
    seeds: Seeds,
    types: list[AgentExtensionType],
) -> SharedCache:
    """Run every shared stage and return a populated SharedCache."""
    checkpoint = PipelineCheckpoint(
        cache_dir=config.cache_dir / DEFAULT_SHARED_CACHE_SUBDIR,
        ttl_hours=config.ttl_hours,
    )
    checkpoint.cleanup_stale_tmp_files()

    awesome_slugs = union_awesome_repos(seeds=seeds, types=types)
    logger.info(
        f"Shared layer: {len(awesome_slugs)} awesome repos across {len(types)} types"
    )

    readmes = await fetch_awesome_readmes(
        slugs=awesome_slugs,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        no_cache=config.no_cache,
    )

    links_by_source = extract_links_from_readmes(readmes=readmes)
    save_links_checkpoint(links_by_source=links_by_source, checkpoint=checkpoint)

    unique_links = {link["full_name"] for links in links_by_source.values() for link in links}
    all_target_slugs = sorted(unique_links | set(awesome_slugs))
    logger.info(
        f"Link extraction: {len(unique_links)} unique link targets "
        f"→ {len(all_target_slugs)} repos to fetch"
    )

    repos = await fetch_repo_metadata(
        slugs=all_target_slugs,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        no_cache=config.no_cache,
    )

    live_slugs = list(repos.keys())
    trees = await fetch_repo_trees(
        slugs=live_slugs,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
        no_cache=config.no_cache,
    )

    return SharedCache(
        awesome_slugs=awesome_slugs,
        readmes=readmes,
        links_by_source=links_by_source,
        repos=repos,
        trees=trees,
    )
```

This replaces the `ContentFetcher` class. The class held `self.gh`, `self.client`, `self.checkpoint`, `self.no_cache` as fields; the function takes them as parameters. No state survives between calls in the original class, so nothing is lost.

- [ ] **Step 2.7: Create `fetch/marketplaces.py` — extracted from `pipeline.py`**

Create `agent_tool_hub/fetch/marketplaces.py`:

```python
"""Fetch marketplace.json bodies for repos that contain one."""

import asyncio

import httpx
from tqdm import tqdm

from agent_tool_hub.fetch.shared_cache import SharedCache
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.identifiers.plugin import find_marketplace_paths
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


async def fetch_marketplace_files(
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
            full_name=full_name, path=mkt_path, ref=ref, client=client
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
```

Note: imports `from agent_tool_hub.identifiers.plugin` — that module still exists at this point. Task 3 will rename `identifiers/` to `identify/`, at which point this import updates.

- [ ] **Step 2.8: Update `pipeline.py` to use the new fetch module**

In `agent_tool_hub/pipeline.py`:

Delete the `_fetch_marketplaces` function (lines 39-71 in the current file).

Delete the top-of-file imports that are now obsolete:

```python
from agent_tool_hub.content import ContentFetcher, SharedCache
from agent_tool_hub.identifiers.plugin import find_marketplace_paths
```

Add:

```python
from agent_tool_hub.fetch import (
    SharedCache,
    fetch_marketplace_files,
    fetch_shared_content,
)
```

In `build_types`, replace the `ContentFetcher` usage and the `_fetch_marketplaces` call:

```python
        # Phase 1: Shared fetch (runs once for all types)
        shared = await fetch_shared_content(
            gh=gh, client=client, config=config, seeds=seeds, types=types
        )

        # Phase 2: Marketplace files (plugin-specific extra fetch)
        need_marketplace = AgentExtensionType.PLUGIN in types
        marketplace_cache: dict[str, dict[str, str]] = (
            await fetch_marketplace_files(shared=shared, gh=gh, client=client)
            if need_marketplace
            else {}
        )
```

- [ ] **Step 2.9: Delete `content/__init__.py` entries that re-exported fetch modules**

`agent_tool_hub/content/__init__.py` currently re-exports `ContentFetcher`, `SharedCache`, fetch submodules. Edit it to keep only what `content/enrich.py` still needs (if anything). At minimum, trim the `__all__` list and the imports that point to moved modules.

Run: `cat agent_tool_hub/content/__init__.py`

Remove any imports of modules that now live under `fetch/`. The file should end up with only whatever supports `content/enrich.py` (which is still here until Task 4).

If nothing remains, reduce it to:

```python
"""Transitional stub — see agent_tool_hub/fetch/ and agent_tool_hub/enrich/."""
```

- [ ] **Step 2.10: Delete the now-empty `content/orchestrate.py`**

Run: `git rm agent_tool_hub/content/orchestrate.py`

Its contents are now in `fetch/shared_cache.py` + `fetch/fetcher.py`.

- [ ] **Step 2.11: Rename the content-awesome test file and update its imports**

Run: `git mv tests/test_content_awesome.py tests/test_fetch_awesome.py`

Open `tests/test_fetch_awesome.py` and update imports:

- `from agent_tool_hub.content.fetch_readmes import ...` → `from agent_tool_hub.fetch.awesome_readmes import ...`
- Any reference to `save_links` → `save_links_checkpoint`
- `from agent_tool_hub.content.orchestrate import SharedCache` → `from agent_tool_hub.fetch.shared_cache import SharedCache` (or `from agent_tool_hub.fetch import SharedCache`)

- [ ] **Step 2.12: Update any other tests that import from `agent_tool_hub.content.*`**

Run: `grep -rn "from agent_tool_hub.content" tests/`

For each hit:
- `...content.fetch_readmes` → `...fetch.awesome_readmes`
- `...content.fetch_repos` → `...fetch.repo_metadata`
- `...content.fetch_trees` → `...fetch.repo_trees`
- `...content.orchestrate` → `...fetch.shared_cache` (for `SharedCache`) or `...fetch.fetcher` (if anything needs the function)
- `...content import SharedCache, ContentFetcher` → `from agent_tool_hub.fetch import SharedCache` (drop `ContentFetcher` — it's gone)

Update `_parsed_to_metadata` → `_api_response_to_metadata` if any test imports it.

- [ ] **Step 2.13: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass (same count as after Task 1).

- [ ] **Step 2.14: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(fetch): create fetch/ package from content/ shared-fetch layer

- Move content/fetch_readmes.py → fetch/awesome_readmes.py (rename
  save_links → save_links_checkpoint).
- Move content/fetch_repos.py → fetch/repo_metadata.py (rename
  _parsed_to_metadata → _api_response_to_metadata).
- Move content/fetch_trees.py → fetch/repo_trees.py.
- Split content/orchestrate.py into fetch/shared_cache.py (SharedCache
  dataclass) and fetch/fetcher.py (fetch_shared_content function —
  ContentFetcher class dissolved, no state worth preserving).
- Extract pipeline._fetch_marketplaces → fetch/marketplaces.py::
  fetch_marketplace_files.
- Rename tests/test_content_awesome.py → tests/test_fetch_awesome.py.

content/enrich.py stays put for Task 4. Part of the repo restructure.
EOF
)"
```

---

## Task 3: Rename `identifiers/` → `identify/` and merge in `identify.py`

**Files:**
- Rename directory: `agent_tool_hub/identifiers/` → `agent_tool_hub/identify/`
- Move: `agent_tool_hub/identify.py` → `agent_tool_hub/identify/runner.py`
- Modify: `agent_tool_hub/identify/__init__.py` (re-export runner functions)
- Modify: `agent_tool_hub/pipeline.py` (update imports)
- Modify: `agent_tool_hub/fetch/marketplaces.py` (update `identifiers.plugin` import)
- Modify: tests importing from `agent_tool_hub.identifiers.*` or `agent_tool_hub.identify`

**Goal of the task:** Unify the identifier matchers and their runner into one `identify/` package. Apply three renames: `identify_all` → `identify_all_items`, `identify_repo` → `identify_repo_items`, `_to_agent_item` → `_identified_to_agent_item`.

- [ ] **Step 3.1: Rename the directory**

Run: `git mv agent_tool_hub/identifiers agent_tool_hub/identify`

- [ ] **Step 3.2: Move `identify.py` into the new folder as `runner.py`**

Run: `git mv agent_tool_hub/identify.py agent_tool_hub/identify/runner.py`

Now two things named `identify` would collide — the old `identify.py` module and the new `identify/` package. Git's mv sequence above handles this: the folder already exists (from step 3.1), and `identify.py` was a file, so there's no collision; the file simply lands inside the folder.

- [ ] **Step 3.3: Apply the three function renames inside `runner.py`**

Open `agent_tool_hub/identify/runner.py`. Apply these renames throughout:

- `def identify_repo(` → `def identify_repo_items(`
- `def identify_all(` → `def identify_all_items(`
- `def _to_agent_item(` → `def _identified_to_agent_item(`

Also update internal call sites within `runner.py`:
- `_to_agent_item(...)` → `_identified_to_agent_item(...)` (appears in `identify_repo_items`)
- `identify_repo(...)` → `identify_repo_items(...)` (appears in `identify_all_items`)
- Also update `_source_url` imports if needed (it's a local helper, unchanged).

Update the module imports at the top:

```python
from agent_tool_hub.content.orchestrate import SharedCache
```

changes to:

```python
from agent_tool_hub.fetch.shared_cache import SharedCache
```

And:

```python
from agent_tool_hub.identifiers import IDENTIFIERS
from agent_tool_hub.identifiers.base import IdentifiedItem, build_item_id
from agent_tool_hub.identifiers.plugin import identify_with_marketplace
```

changes to:

```python
from agent_tool_hub.identify import IDENTIFIERS
from agent_tool_hub.identify.base import IdentifiedItem, build_item_id
from agent_tool_hub.identify.plugin import identify_with_marketplace
```

- [ ] **Step 3.4: Update `identify/__init__.py` to re-export runner functions**

Currently `agent_tool_hub/identifiers/__init__.py` (now `agent_tool_hub/identify/__init__.py`) exports the `IDENTIFIERS` dict. Extend it to also re-export the runner functions:

```python
"""Phase 2: identify agent extension items from repo trees."""

from agent_tool_hub.identify import (
    command,
    hook,
    mcp_server,
    plugin,
    skill,
    subagent,
)
from agent_tool_hub.identify.base import IdentifiedItem, Identifier, build_item_id
from agent_tool_hub.identify.runner import (
    identify_all_items,
    identify_repo_items,
    validate_seed_coverage,
)
from agent_tool_hub.models import AgentExtensionType

IDENTIFIERS: dict[AgentExtensionType, Identifier] = {
    AgentExtensionType.SKILL: skill.identify,
    AgentExtensionType.SUBAGENT: subagent.identify,
    AgentExtensionType.COMMAND: command.identify,
    AgentExtensionType.HOOK: hook.identify,
    AgentExtensionType.PLUGIN: plugin.identify,
    AgentExtensionType.MCP_SERVER: mcp_server.identify,
}

__all__ = [
    "IDENTIFIERS",
    "IdentifiedItem",
    "Identifier",
    "build_item_id",
    "command",
    "hook",
    "identify_all_items",
    "identify_repo_items",
    "mcp_server",
    "plugin",
    "skill",
    "subagent",
    "validate_seed_coverage",
]
```

- [ ] **Step 3.5: Update imports inside the identify submodules**

The per-type modules (`identify/skill.py`, `identify/plugin.py`, etc.) previously did `from agent_tool_hub.identifiers.base import ...`. Run:

Run: `grep -rn "from agent_tool_hub.identifiers" agent_tool_hub/identify/`

For each hit, replace `identifiers` with `identify` in the import path.

- [ ] **Step 3.6: Update `pipeline.py` imports**

In `agent_tool_hub/pipeline.py`:

```python
from agent_tool_hub.identify import identify_all, validate_seed_coverage
```

becomes:

```python
from agent_tool_hub.identify import identify_all_items, validate_seed_coverage
```

Update the call site:

```python
all_items = identify_all(
    shared=shared, seeds=seeds, types=types, marketplace_cache=marketplace_cache
)
```

becomes:

```python
all_items = identify_all_items(
    shared=shared, seeds=seeds, types=types, marketplace_cache=marketplace_cache
)
```

- [ ] **Step 3.7: Update `fetch/marketplaces.py` import**

In `agent_tool_hub/fetch/marketplaces.py`, replace:

```python
from agent_tool_hub.identifiers.plugin import find_marketplace_paths
```

with:

```python
from agent_tool_hub.identify.plugin import find_marketplace_paths
```

- [ ] **Step 3.8: Update all tests that import from `agent_tool_hub.identifiers.*` or `agent_tool_hub.identify`**

Run: `grep -rn "agent_tool_hub.identifiers\|agent_tool_hub\.identify " tests/`

Rewrite `agent_tool_hub.identifiers` → `agent_tool_hub.identify` throughout.

For `tests/test_identify.py` specifically, also update the three function-name references:
- `identify_all` → `identify_all_items`
- `identify_repo` → `identify_repo_items`
- `_to_agent_item` → `_identified_to_agent_item`

- [ ] **Step 3.9: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 3.10: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(identify): merge identifiers/ + identify.py into identify/

- Rename identifiers/ → identify/ (folder now holds matchers + runner).
- Move identify.py → identify/runner.py.
- Rename identify_all → identify_all_items, identify_repo →
  identify_repo_items, _to_agent_item → _identified_to_agent_item
  (all clarify that items, not the repo, are what's identified).
- Update pipeline.py, fetch/marketplaces.py, and tests to use new paths.

Part of the repo restructure.
EOF
)"
```

---

## Task 4: Create `enrich/` package

**Files:**
- Create: `agent_tool_hub/enrich/__init__.py`
- Create: `agent_tool_hub/enrich/frontmatter.py`
- Create: `agent_tool_hub/enrich/readme.py`
- Create: `agent_tool_hub/enrich/github_counts.py`
- Delete: `agent_tool_hub/content/enrich.py`
- Modify: `agent_tool_hub/pipeline.py` (remove `enrich_repo_metadata`, `enrich_readme_descriptions`; update imports)
- Modify: `tests/test_enrich.py` (update imports)
- Modify: `agent_tool_hub/content/__init__.py` (now empty — delete folder)

**Goal of the task:** Split the per-item enrichment stages into three focused modules and move the two remaining enrichers out of `pipeline.py`. Rename `enrich_repo_metadata` → `enrich_github_counts`.

- [ ] **Step 4.1: Create `enrich/frontmatter.py` from the frontmatter half of `content/enrich.py`**

Open `agent_tool_hub/content/enrich.py`. Copy everything **except** `extract_readme_description` (and its helper regexes `_TITLE_RE`, `_BADGE_RE`, `_HTML_TAG_RE`, `_SETEXT_UNDERLINE_RE`) into a new file `agent_tool_hub/enrich/frontmatter.py`.

This includes:
- Module docstring (adapt to say "frontmatter enrichment" only)
- Imports (drop the ones only used by `extract_readme_description`)
- `_FRONTMATTER_PHASE`, `_FM_RE`, `_KNOWN_KEYS`, `_KEY_RE`
- `_metadata_candidates`
- `_parse_frontmatter_lenient`, `_parse_frontmatter`, `_parse_metadata`
- `_extract_name_desc`
- `_HOOK_EVENT_TYPES`, `_extract_hook_desc`
- `enrich_item_descriptions`

Update the `from agent_tool_hub.utils import get_logger` import to `from agent_tool_hub.utils.logging import get_logger`.

- [ ] **Step 4.2: Create `enrich/readme.py` with the README extractor + orchestrator**

Create `agent_tool_hub/enrich/readme.py`:

```python
"""README-level enrichment: extract the first meaningful paragraph."""

import asyncio
import re

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionItem, RepoMetadata
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

_README_FILENAMES = ("README.md", "readme.md", "Readme.md")
_READ_ME_PHASE = "readme_desc"

_TITLE_RE = re.compile(r"^#{1,6}\s")
_BADGE_RE = re.compile(r"^\[!\[")
_HTML_TAG_RE = re.compile(r"^<")
_SETEXT_UNDERLINE_RE = re.compile(r"^(={3,}|-{3,})\s*$")


def extract_readme_description(readme_text: str) -> str | None:
    """Extract the first meaningful paragraph from a README.

    Skips ATX headings (``# ...``), setext headings (underlined with
    ``===`` or ``---``), badges, blank lines, HTML tags, and GitHub
    alerts.  Returns the first remaining non-empty line, stripped,
    or ``None`` if nothing qualifies.
    """
    lines = readme_text.splitlines()
    skip_indices: set[int] = set()

    for i, line in enumerate(lines):
        if _SETEXT_UNDERLINE_RE.match(line.strip()) and i > 0:
            prev = lines[i - 1].strip()
            if prev and not _SETEXT_UNDERLINE_RE.match(prev):
                skip_indices.add(i - 1)
                skip_indices.add(i)

    for i, line in enumerate(lines):
        if i in skip_indices:
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if _TITLE_RE.match(stripped):
            continue
        if _BADGE_RE.match(stripped):
            continue
        if _HTML_TAG_RE.match(stripped):
            continue
        if stripped.startswith("[!"):
            continue
        return stripped
    return None


async def enrich_readme_descriptions(
    items: list[AgentExtensionItem],
    repos: dict[str, RepoMetadata],
    gh: GitHubClient,
    client: httpx.AsyncClient,
    checkpoint: PipelineCheckpoint,
) -> list[AgentExtensionItem]:
    """Fetch the README under each item's source path and extract the first line.

    For items with ``path_in_repo``, fetches ``{path_in_repo}/README.md``.
    For repo-level items (no path), fetches the repo root README.
    Dedupes by ``(repo_full_name, path_in_repo)`` so each README is
    fetched at most once.  Uses partial checkpoints for resumption.
    """
    readme_cache: dict[str, str | None] = checkpoint.load_partial(_READ_ME_PHASE)

    seen_keys: dict[str, tuple[str, str | None]] = {}
    for item in items:
        cache_key = f"{item.repo_full_name}:{item.path_in_repo or ''}"
        if cache_key not in seen_keys:
            seen_keys[cache_key] = (item.repo_full_name, item.path_in_repo)

    pending = [
        (key, slug, path) for key, (slug, path) in seen_keys.items() if key not in readme_cache
    ]

    if pending:
        logger.info(f"enrich: fetching {len(pending)} path-level READMEs")

        async def _fetch_one(cache_key: str, slug: str, path: str | None) -> tuple[str, str | None]:
            repo = repos.get(slug)
            ref = repo.default_branch if repo else "main"
            if path:
                for fname in _README_FILENAMES:
                    text = await gh.fetch_raw_file(
                        full_name=slug, path=f"{path}/{fname}", ref=ref, client=client
                    )
                    if text is not None:
                        return cache_key, extract_readme_description(readme_text=text)
                return cache_key, None
            text = await gh.fetch_readme(full_name=slug, client=client)
            if text is None:
                return cache_key, None
            return cache_key, extract_readme_description(readme_text=text)

        for batch_start in range(0, len(pending), BATCH_SIZE):
            batch = pending[batch_start : batch_start + BATCH_SIZE]
            coros = [_fetch_one(k, s, p) for k, s, p in batch]
            for coro in asyncio.as_completed(coros):
                cache_key, desc = await coro
                readme_cache[cache_key] = desc
            checkpoint.save_partial(phase=_READ_ME_PHASE, partial_data=readme_cache)

    updated = 0
    for item in items:
        cache_key = f"{item.repo_full_name}:{item.path_in_repo or ''}"
        desc = readme_cache.get(cache_key)
        if desc:
            item.readme_description = desc
            updated += 1
    logger.info(f"enrich: readme_description set on {updated}/{len(items)} items")
    return items
```

Note: the phase key `"readme_desc"` is preserved exactly so existing caches remain valid.

- [ ] **Step 4.3: Create `enrich/github_counts.py` from `pipeline.enrich_repo_metadata`**

Create `agent_tool_hub/enrich/github_counts.py`:

```python
"""Contributor and owner-follower counts — keyed per repo and per owner."""

import asyncio

import httpx

from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE
from agent_tool_hub.github_client import GitHubClient
from agent_tool_hub.models import AgentExtensionItem
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


async def enrich_github_counts(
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
```

Phase keys `"contributors"` and `"followers"` are preserved to keep existing caches valid.

- [ ] **Step 4.4: Create `enrich/__init__.py`**

Create `agent_tool_hub/enrich/__init__.py`:

```python
"""Phase 3: per-item enrichment (frontmatter, README, GitHub counts)."""

from agent_tool_hub.enrich.frontmatter import enrich_item_descriptions
from agent_tool_hub.enrich.github_counts import enrich_github_counts
from agent_tool_hub.enrich.readme import (
    enrich_readme_descriptions,
    extract_readme_description,
)

__all__ = [
    "enrich_github_counts",
    "enrich_item_descriptions",
    "enrich_readme_descriptions",
    "extract_readme_description",
]
```

- [ ] **Step 4.5: Delete `content/enrich.py` and `content/` itself if empty**

Run: `git rm agent_tool_hub/content/enrich.py`

Check if anything else remains:

Run: `ls agent_tool_hub/content/`

If only `__init__.py` (or nothing), delete the folder:

Run: `git rm -r agent_tool_hub/content/`

- [ ] **Step 4.6: Update `pipeline.py`**

Delete the two enrich functions (`enrich_repo_metadata`, `enrich_readme_descriptions`) from `pipeline.py`. They were lines 74-192 in the pre-task file — after earlier tasks the line numbers shift.

Delete the imports that supported those functions and `content/`:

```python
from agent_tool_hub.content.enrich import (
    enrich_item_descriptions,
    extract_readme_description,
)
```

Add:

```python
from agent_tool_hub.enrich import (
    enrich_github_counts,
    enrich_item_descriptions,
    enrich_readme_descriptions,
)
```

(Drop `extract_readme_description` — only `enrich_readme_descriptions` used it, and it's now internal to `enrich/readme.py`. Also drop the `_README_FILENAMES` constant at the top of `pipeline.py`.)

In the per-type loop inside `build_types`, replace:

```python
            type_items = await enrich_repo_metadata(
                items=type_items, gh=gh, client=client, checkpoint=type_checkpoint
            )
            type_items = await enrich_readme_descriptions(
                items=type_items,
                repos=shared.repos,
                gh=gh,
                client=client,
                checkpoint=type_checkpoint,
            )
```

with:

```python
            type_items = await enrich_github_counts(
                items=type_items, gh=gh, client=client, checkpoint=type_checkpoint
            )
            type_items = await enrich_readme_descriptions(
                items=type_items,
                repos=shared.repos,
                gh=gh,
                client=client,
                checkpoint=type_checkpoint,
            )
```

- [ ] **Step 4.7: Update `tests/test_enrich.py`**

Run: `grep -n "content.enrich\|enrich_repo_metadata\|extract_readme_description" tests/test_enrich.py`

Replace import paths:

- `from agent_tool_hub.content.enrich import ...` → split by symbol:
  - frontmatter-related symbols → `from agent_tool_hub.enrich.frontmatter import ...`
  - README-related symbols → `from agent_tool_hub.enrich.readme import ...`

If the test imports `enrich_repo_metadata`, rename call sites to `enrich_github_counts` and update the import to `from agent_tool_hub.enrich.github_counts import enrich_github_counts`.

- [ ] **Step 4.8: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 4.9: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(enrich): create enrich/ package; remove content/

- enrich/frontmatter.py: frontmatter parsing + enrich_item_descriptions
  (was the bulk of content/enrich.py).
- enrich/readme.py: extract_readme_description + enrich_readme_descriptions
  (moved out of pipeline.py; ex-extract_readme_description moved from
  content/enrich.py so both README concerns live together).
- enrich/github_counts.py: enrich_github_counts (was pipeline.enrich_
  repo_metadata; renamed because it only fetches counts, not general
  metadata).
- Delete content/ (all modules migrated; no callers remain).
- Phase keys "contributors", "followers", "readme_desc", "frontmatter"
  preserved verbatim — existing .cache/ entries remain valid.

Part of the repo restructure.
EOF
)"
```

---

## Task 5: Create `catalog_writer.py`

**Files:**
- Create: `agent_tool_hub/catalog_writer.py`
- Modify: `agent_tool_hub/pipeline.py` (remove `_write_catalog`, update imports)

**Goal of the task:** Move the catalog-write function out of `pipeline.py` so orchestration does not own output. Use `utils.atomic_write.atomic_write_text` from Task 1.

- [ ] **Step 5.1: Create `catalog_writer.py`**

Create `agent_tool_hub/catalog_writer.py`:

```python
"""Write a catalog JSON file atomically."""

import json
from datetime import UTC, datetime
from pathlib import Path

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType, CatalogOutput
from agent_tool_hub.utils.atomic_write import atomic_write_text
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)


def write_catalog(
    item_type: AgentExtensionType,
    items: list[AgentExtensionItem],
    output_dir: Path,
) -> Path:
    """Write a typed catalog JSON file atomically.

    Returns the written path.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).date().isoformat(),
        item_type=item_type,
        total=len(items),
        items=items,
    )
    out_path = output_dir / f"agent-{item_type.value}.json"
    atomic_write_text(
        path=out_path,
        content=json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False),
    )
    logger.info(f"wrote {out_path} ({len(items)} items)")
    return out_path
```

Note: this still uses the `version` field name — the field rename happens in Task 7, and this task must remain behavior-identical. A keyword-argument construction keeps the field name local to one call that Task 7 will update.

- [ ] **Step 5.2: Update `pipeline.py`**

Delete the `_write_catalog` function from `pipeline.py`. Remove any imports that only supported it (`json`, `datetime.UTC`, `datetime.datetime`, `CatalogOutput` if not used elsewhere).

Add:

```python
from agent_tool_hub.catalog_writer import write_catalog
```

Update the call site inside the per-type loop:

```python
_write_catalog(item_type=item_type, items=type_items, output_dir=config.output_dir)
```

becomes:

```python
write_catalog(item_type=item_type, items=type_items, output_dir=config.output_dir)
```

- [ ] **Step 5.3: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 5.4: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(catalog_writer): extract write_catalog from pipeline.py

- catalog_writer.py uses utils.atomic_write (added in Task 1) so the
  atomic write path is no longer duplicated between checkpoint.py and
  the output writer.
- Name "catalog_writer" is specific to avoid collision with the
  output/ directory that holds generated JSON.

Part of the repo restructure.
EOF
)"
```

---

## Task 6: Split `validate.py` into `validate/`

**Files:**
- Create: `agent_tool_hub/validate/__init__.py`
- Create: `agent_tool_hub/validate/base.py`
- Create: `agent_tool_hub/validate/skill.py`
- Create: `agent_tool_hub/validate/subagent.py`
- Create: `agent_tool_hub/validate/command.py`
- Create: `agent_tool_hub/validate/plugin.py`
- Create: `agent_tool_hub/validate/hook.py`
- Create: `agent_tool_hub/validate/mcp_server.py`
- Delete: `agent_tool_hub/validate.py`

**Goal of the task:** Surface the per-type validation pattern (already present as 6 `_validate_*` functions + `_VALIDATORS` dict) as a folder mirroring `identify/`.

- [ ] **Step 6.1: Create `validate/base.py`**

Create `agent_tool_hub/validate/base.py`:

```python
"""Validator type alias and dispatcher for per-type validation."""

from collections.abc import Callable

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

ItemValidator = Callable[[AgentExtensionItem], list[str]]


def validate_items(
    items: list[AgentExtensionItem],
    validators: dict[AgentExtensionType, ItemValidator],
) -> list[AgentExtensionItem]:
    """Run per-type validation on all items. Mutates and returns items.

    Invalid items get ``is_valid=False`` and ``extra={"errors": [...]}``.
    No items are dropped — callers decide what to do with invalid items.
    """
    invalid_count = 0
    for item in items:
        validator = validators.get(item.item_type)
        if validator is None:
            continue
        errors = validator(item)
        if errors:
            item.is_valid = False
            item.extra = {"errors": errors}
            invalid_count += 1
    logger.info(f"validate: {len(items) - invalid_count}/{len(items)} valid")
    return items
```

Note: the `item.extra` field name is preserved here; Task 7 renames it to `validation_errors` everywhere.

- [ ] **Step 6.2: Create one file per type**

Create `agent_tool_hub/validate/skill.py`:

```python
"""Skill-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo:
        errors.append("missing path_in_repo")
    if not item.description:
        errors.append("missing description (no SKILL.md frontmatter)")
    return errors
```

Create `agent_tool_hub/validate/subagent.py`:

```python
"""Subagent-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
        errors.append("path_in_repo must end with .md")
    return errors
```

Create `agent_tool_hub/validate/command.py`:

```python
"""Command-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.path_in_repo or not item.path_in_repo.endswith(".md"):
        errors.append("path_in_repo must end with .md")
    return errors
```

Create `agent_tool_hub/validate/plugin.py`:

```python
"""Plugin-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no plugin.json metadata)")
    return errors
```

Create `agent_tool_hub/validate/hook.py`:

```python
"""Hook-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no hooks.json or unrecognised event types)")
    return errors
```

Create `agent_tool_hub/validate/mcp_server.py`:

```python
"""MCP-server-specific validation rules."""

from agent_tool_hub.models import AgentExtensionItem


def validate(item: AgentExtensionItem) -> list[str]:
    errors: list[str] = []
    if not item.description:
        errors.append("missing description (no package.json/pyproject.toml)")
    return errors
```

- [ ] **Step 6.3: Create `validate/__init__.py`**

Create `agent_tool_hub/validate/__init__.py`:

```python
"""Per-type structural validation.

Runs after enrichment to mark items that lack required metadata.
Invalid items are kept in the catalog with ``is_valid=False`` and
error details in ``extra["errors"]`` — downstream consumers decide
whether to filter them out.
"""

from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.validate import (
    command,
    hook,
    mcp_server,
    plugin,
    skill,
    subagent,
)
from agent_tool_hub.validate.base import ItemValidator, validate_items as _validate_items

_VALIDATORS: dict[AgentExtensionType, ItemValidator] = {
    AgentExtensionType.SKILL: skill.validate,
    AgentExtensionType.SUBAGENT: subagent.validate,
    AgentExtensionType.COMMAND: command.validate,
    AgentExtensionType.PLUGIN: plugin.validate,
    AgentExtensionType.HOOK: hook.validate,
    AgentExtensionType.MCP_SERVER: mcp_server.validate,
}


def validate_items(items: list[AgentExtensionItem]) -> list[AgentExtensionItem]:
    """Entry point — public API preserves the existing signature."""
    return _validate_items(items=items, validators=_VALIDATORS)


__all__ = ["ItemValidator", "validate_items"]
```

- [ ] **Step 6.4: Delete the old `validate.py`**

Run: `git rm agent_tool_hub/validate.py`

- [ ] **Step 6.5: Update `tests/test_validate.py` if it imports private helpers**

Run: `grep -n "from agent_tool_hub.validate" tests/test_validate.py`

If tests import `_validate_skill`, `_validate_plugin`, etc., update them to import from the new per-type modules:

- `_validate_skill` → `from agent_tool_hub.validate.skill import validate` (called as `validate(item)`)
- Same pattern for the others.

If tests only import `validate_items`, no test changes needed — the public API is preserved by `validate/__init__.py`.

- [ ] **Step 6.6: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 6.7: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(validate): split validate.py into validate/ folder

Surface the per-type validation pattern (6 _validate_* functions +
_VALIDATORS registry) as a folder mirroring identify/. One file per
type; base.py holds the generic dispatcher; __init__.py holds the
registry and re-exports validate_items.

Public API unchanged: consumers still call validate.validate_items(items).

Reference shape for future per-type extensions to filter/, score/,
and dedup/ (see spec "Future per-type extensions").

Part of the repo restructure.
EOF
)"
```

---

## Task 7: Rename model fields (`extra` → `validation_errors`, `version` → `generated_on`)

**Files:**
- Modify: `agent_tool_hub/models.py`
- Modify: `agent_tool_hub/validate/base.py` (writes `item.extra`)
- Modify: `agent_tool_hub/cli.py` (reads `i.extra["errors"]`)
- Modify: `agent_tool_hub/catalog_writer.py` (constructs `CatalogOutput(version=...)`)
- Modify: tests that read `item.extra` or `catalog.version`
- Modify: any `.cache/` JSON reader code if it reads these fields (should be none — the fields are model-level only)

**Goal of the task:** Rename two vague model fields to reveal intent. The field contents and shapes are unchanged.

- [ ] **Step 7.1: Edit `models.py`**

In `agent_tool_hub/models.py`:

Replace:

```python
    extra: dict = Field(
        default_factory=dict, description="Validation error details when is_valid=False"
    )
```

with:

```python
    validation_errors: dict = Field(
        default_factory=dict, description="Validation error details when is_valid=False"
    )
```

Replace:

```python
    version: str = Field(description="Date stamp YYYY-MM-DD")
```

with:

```python
    generated_on: str = Field(description="Date stamp YYYY-MM-DD")
```

- [ ] **Step 7.2: Update `validate/base.py`**

Replace:

```python
            item.extra = {"errors": errors}
```

with:

```python
            item.validation_errors = {"errors": errors}
```

- [ ] **Step 7.3: Update `cli.py`**

Run: `grep -n "\.extra\b" agent_tool_hub/cli.py`

Replace:

```python
                for err in i.extra.get("errors", []):
```

with:

```python
                for err in i.validation_errors.get("errors", []):
```

- [ ] **Step 7.4: Update `catalog_writer.py`**

Replace:

```python
    catalog = CatalogOutput(
        version=datetime.now(tz=UTC).date().isoformat(),
```

with:

```python
    catalog = CatalogOutput(
        generated_on=datetime.now(tz=UTC).date().isoformat(),
```

- [ ] **Step 7.5: Find and update all remaining field-access sites**

Run: `grep -rn "\.extra\b\|\.version\b" agent_tool_hub/ tests/`

For each hit on a `AgentExtensionItem` instance, replace `.extra` → `.validation_errors`. For each hit on a `CatalogOutput` instance (or its dict form), replace `.version` → `.generated_on`.

Be careful: `.version` can also appear as Python `sys.version`, `pydantic.version`, etc. Only change ones on `CatalogOutput` instances or the JSON key when reading back a catalog.

If any test does `assert catalog["version"] == ...` or `data["version"]`, change to `"generated_on"`.

- [ ] **Step 7.6: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 7.7: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(models): rename AgentExtensionItem.extra → validation_errors
and CatalogOutput.version → generated_on

Both old names were vague: "extra" told you nothing about what it
held (only validation error details), and "version" suggested semver
when the value is a date stamp.

This changes the JSON output schema: agent-*.json files now have a
top-level "generated_on" field instead of "version", and items have
"validation_errors" instead of "extra". Downstream consumers must
update.

Part of the repo restructure.
EOF
)"
```

---

## Task 8: Refactor `pipeline.py` into `build_catalogs` + `_build_catalog_for_type`; apply remaining renames

**Files:**
- Modify: `agent_tool_hub/pipeline.py` (full rewrite)
- Modify: `agent_tool_hub/cli.py` (rename functions, update call to renamed `build_catalogs`)
- Modify: `agent_tool_hub/seeds.py` (rename `union_awesome_repos` → `collect_awesome_repo_slugs`)
- Modify: `agent_tool_hub/fetch/fetcher.py` (update call to the renamed seeds helper)
- Modify: `agent_tool_hub/github_client.py` (rename `parse_repo_data` → `parse_repo_response`)
- Modify: `agent_tool_hub/fetch/repo_metadata.py` (update call to the renamed client method)
- Modify: tests affected by these renames

**Goal of the task:** Make `pipeline.py` read as pure orchestration (two functions). Apply the remaining nine function renames.

- [ ] **Step 8.1: Rename `union_awesome_repos` → `collect_awesome_repo_slugs`**

In `agent_tool_hub/seeds.py`, rename the function definition.

Run: `grep -rn "union_awesome_repos" agent_tool_hub/ tests/`

Update every call site. Known call sites: `agent_tool_hub/fetch/fetcher.py`, possibly tests.

- [ ] **Step 8.2: Rename `GitHubClient.parse_repo_data` → `parse_repo_response`**

In `agent_tool_hub/github_client.py`, rename the method.

Run: `grep -rn "parse_repo_data" agent_tool_hub/ tests/`

Update every call site. Known call site: `agent_tool_hub/fetch/repo_metadata.py` (`_one()` internal helper calls it, and `fetch_repo` in the client itself).

- [ ] **Step 8.3: Rewrite `pipeline.py`**

Replace the full contents of `agent_tool_hub/pipeline.py` with:

```python
"""Top-level pipeline orchestration.

Two functions:
* ``build_catalogs`` runs shared fetch + identify once across all types,
  then fans out to per-type postprocessing.
* ``_build_catalog_for_type`` runs filter → dedup → enrich × 3 →
  validate → score → write for one type, keyed on its own checkpoint.
"""

import asyncio

import httpx

from agent_tool_hub.catalog_writer import write_catalog
from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import PipelineConfig
from agent_tool_hub.dedup import deduplicate
from agent_tool_hub.enrich import (
    enrich_github_counts,
    enrich_item_descriptions,
    enrich_readme_descriptions,
)
from agent_tool_hub.fetch import (
    SharedCache,
    fetch_marketplace_files,
    fetch_shared_content,
)
from agent_tool_hub.filter import filter_items
from agent_tool_hub.github_client import GitHubClient, resolve_token
from agent_tool_hub.identify import identify_all_items, validate_seed_coverage
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType
from agent_tool_hub.score import score_items
from agent_tool_hub.seeds import load_seeds
from agent_tool_hub.utils.logging import get_logger
from agent_tool_hub.validate import validate_items

logger = get_logger(__name__)


async def build_catalogs(
    types: list[AgentExtensionType],
    config: PipelineConfig | None = None,
    gh: GitHubClient | None = None,
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Top-level controller. Runs shared fetch + identify once across all
    types, then fans out to per-type postprocessing.
    """
    if config is None:
        config = PipelineConfig()
    if gh is None:
        gh = GitHubClient(token=resolve_token())

    seeds = load_seeds(path=config.seeds_path)

    async with httpx.AsyncClient() as client:
        shared = await fetch_shared_content(
            gh=gh, client=client, config=config, seeds=seeds, types=types
        )
        marketplace_cache: dict[str, dict[str, str]] = (
            await fetch_marketplace_files(shared=shared, gh=gh, client=client)
            if AgentExtensionType.PLUGIN in types
            else {}
        )
        all_items = identify_all_items(
            shared=shared, seeds=seeds, types=types, marketplace_cache=marketplace_cache
        )
        validate_seed_coverage(seeds=seeds, items=all_items, types=types)

        catalogs: dict[AgentExtensionType, list[AgentExtensionItem]] = {}
        for item_type in types:
            items_of_type = [i for i in all_items if i.item_type == item_type]
            catalogs[item_type] = await _build_catalog_for_type(
                item_type=item_type,
                items=items_of_type,
                shared=shared,
                gh=gh,
                client=client,
                config=config,
            )
    return catalogs


async def _build_catalog_for_type(
    item_type: AgentExtensionType,
    items: list[AgentExtensionItem],
    shared: SharedCache,
    gh: GitHubClient,
    client: httpx.AsyncClient,
    config: PipelineConfig,
) -> list[AgentExtensionItem]:
    """Per-type pipeline: filter → dedup → enrich × 3 → validate → score → write."""
    checkpoint = PipelineCheckpoint(
        cache_dir=config.cache_dir / item_type.value, ttl_hours=config.ttl_hours
    )
    checkpoint.cleanup_stale_tmp_files()

    checkpoint.save(phase="01_identified", data=[i.model_dump() for i in items])
    logger.info(f"[{item_type.value}] identified {len(items)} raw items")

    items = filter_items(items)
    items = deduplicate(items)

    if config.enrich_descriptions:
        items = await enrich_item_descriptions(
            items=items,
            repos=shared.repos,
            gh=gh,
            client=client,
            checkpoint=checkpoint,
        )
    items = await enrich_github_counts(
        items=items, gh=gh, client=client, checkpoint=checkpoint
    )
    items = await enrich_readme_descriptions(
        items=items,
        repos=shared.repos,
        gh=gh,
        client=client,
        checkpoint=checkpoint,
    )
    items = validate_items(items=items)
    items = score_items(items)
    items.sort(key=lambda i: i.quality_score, reverse=True)
    checkpoint.save(phase="05_scored", data=[i.model_dump() for i in items])

    write_catalog(item_type=item_type, items=items, output_dir=config.output_dir)
    return items


# --- Backward-compat alias (remove after cli.py is updated in same commit) ---
build_types = build_catalogs
```

**Important:** remove the trailing `build_types = build_catalogs` alias line as soon as `cli.py` is updated in Step 8.4. It exists only to allow the intermediate state to pass tests if a test or script still imports the old name from an already-installed egg. Delete it before the commit.

- [ ] **Step 8.4: Update `cli.py`**

Apply renames in `agent_tool_hub/cli.py`:

- `from agent_tool_hub.pipeline import build_types` → `from agent_tool_hub.pipeline import build_catalogs`
- `def build_cmd(` → `def build_catalog_cmd(`
- `def build_all_cmd(` → `def build_all_catalogs_cmd(`
- `def _print_stats(` → `def _print_type_stats(`
- Inside `build_catalog_cmd` and `build_all_catalogs_cmd`: `asyncio.run(build_types(...))` → `asyncio.run(build_catalogs(...))`
- The Click decorators: `@main.command("build")` and `@main.command("build-all")` — **keep the subcommand strings unchanged** (`"build"`, `"build-all"`). Users type these.
- Update the `_print_stats(...)` call sites to `_print_type_stats(...)`.

- [ ] **Step 8.5: Delete the backward-compat alias from `pipeline.py`**

Re-open `agent_tool_hub/pipeline.py` and delete the last three lines added in Step 8.3:

```python
# --- Backward-compat alias (remove after cli.py is updated in same commit) ---
build_types = build_catalogs
```

- [ ] **Step 8.6: Update any remaining callers of renamed functions**

Run: `grep -rn "build_types\|build_cmd\|build_all_cmd\|_print_stats\|union_awesome_repos\|parse_repo_data\|_parsed_to_metadata\|save_links\b" agent_tool_hub/ tests/`

Every remaining hit (if any) must be updated to the new name. Expected hits after the earlier steps: possibly `tests/test_*.py`.

- [ ] **Step 8.7: Run the full test suite**

Run: `python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 8.8: Commit**

```bash
git add -A
git commit -m "$(cat <<'EOF'
refactor(pipeline): split build_types into build_catalogs +
_build_catalog_for_type; apply remaining renames

Pipeline orchestration is now two functions:
* build_catalogs: runs shared fetch + identify once across types,
  then dispatches per-type.
* _build_catalog_for_type: runs filter → dedup → enrich × 3 →
  validate → score → write for one type.

Adds a test seam: build_catalogs accepts gh: GitHubClient | None.

Renames applied:
* pipeline.build_types → build_catalogs
* cli.build_cmd → build_catalog_cmd (CLI subcommand string "build"
  unchanged)
* cli.build_all_cmd → build_all_catalogs_cmd ("build-all" unchanged)
* cli._print_stats → _print_type_stats
* seeds.union_awesome_repos → collect_awesome_repo_slugs
* github_client.GitHubClient.parse_repo_data → parse_repo_response
* fetch.repo_metadata._parsed_to_metadata → _api_response_to_metadata
* fetch.awesome_readmes.save_links → save_links_checkpoint

Part of the repo restructure.
EOF
)"
```

---

## Task 9: Final test-suite sweep and end-to-end smoke test

**Files:**
- No new code; only running tests and a smoke pipeline invocation.

**Goal of the task:** Confirm the restructure is complete and behaviorally identical to the pre-restructure baseline.

- [ ] **Step 9.1: Search for any remaining stale references**

Run each of these searches. All should return zero hits in `agent_tool_hub/` (non-test) files:

```bash
grep -rn "agent_tool_hub\.content" agent_tool_hub/ tests/
grep -rn "agent_tool_hub\.identifiers" agent_tool_hub/ tests/
grep -rn "agent_tool_hub\.utils import" agent_tool_hub/ tests/
grep -rn "build_types\|_build_type_catalog" agent_tool_hub/ tests/
grep -rn "enrich_repo_metadata\b" agent_tool_hub/ tests/
grep -rn "identify_all\b\|identify_repo\b" agent_tool_hub/ tests/
grep -rn "union_awesome_repos\|parse_repo_data\|_parsed_to_metadata" agent_tool_hub/ tests/
grep -rn "\.extra\b" agent_tool_hub/ tests/
```

Any hit outside the rename commits themselves is a missed update — fix and amend the relevant task's commit (or add a new commit).

- [ ] **Step 9.2: Confirm `content/` and `identifiers/` and `utils.py` no longer exist**

Run:

```bash
test ! -d agent_tool_hub/content && echo "ok: no content/"
test ! -d agent_tool_hub/identifiers && echo "ok: no identifiers/"
test ! -f agent_tool_hub/utils.py && echo "ok: no utils.py"
test ! -f agent_tool_hub/validate.py && echo "ok: no validate.py"
test ! -f agent_tool_hub/identify.py && echo "ok: no identify.py"
```

Expected: all four lines print "ok".

- [ ] **Step 9.3: Lint the package**

Run: `ruff check agent_tool_hub/ tests/`
Expected: no errors. Fix any imports that ruff flags as unused (common after moves).

- [ ] **Step 9.4: Run the full test suite one more time**

Run: `python -m pytest -v`
Expected: all tests pass. Pass count equals baseline + 4 (the atomic-write tests from Task 1).

- [ ] **Step 9.5: End-to-end smoke test**

Create a tiny seeds file for the smoke test (if one doesn't already exist at `seeds/test-seeds.yaml`):

Run: `ls seeds/test-seeds.yaml 2>/dev/null || cat seeds/awesome-seeds.yaml | head -20`

Run the pipeline against a single type:

```bash
agent-tool-hub build skill --seeds seeds/test-seeds.yaml --output-dir /tmp/smoke-output --no-cache --stats
```

(If `seeds/test-seeds.yaml` doesn't exist, use the real seeds but expect a longer run.)

Expected: command exits 0, writes `/tmp/smoke-output/agent-skill.json`, prints stats.

- [ ] **Step 9.6: Inspect the smoke output for the renamed JSON fields**

Run: `python -c "import json; d = json.load(open('/tmp/smoke-output/agent-skill.json')); print('generated_on:', d.get('generated_on')); print('has version?:', 'version' in d); print('first item keys:', list(d['items'][0].keys()) if d.get('items') else 'no items')"`

Expected:
- `generated_on: YYYY-MM-DD` (a date string)
- `has version?: False`
- First-item keys include `validation_errors` (not `extra`).

- [ ] **Step 9.7: Commit nothing (this task only verifies)**

If all steps above passed, the restructure is complete. If any step failed, go back to the relevant task, fix it, and re-run from Step 9.1.

---

## Out-of-scope follow-ups (noted for the next round)

These were considered during design and deferred:

1. **`batch_gather` utility** — the async-batching pattern (`for batch_start in range(0, len(pending), BATCH_SIZE): …`) repeats in `enrich/github_counts.py`, `enrich/readme.py`, and `enrich/frontmatter.py`. Extract after the restructure lands when the call-site shape is clearer.
2. **Per-type folder conversion** of `filter.py`, `score.py`, `dedup.py` — wait until the actual per-type rules are designed. The spec's "Future Per-Type Extensions" section names `identify/` and `validate/` as the reference shape and guarantees that folder conversion will not require changes outside the converted module.
3. **`utils/logging.py` import-rule gap** — `utils/logging.py` imports `LOG_DIR` from `config.py`, violating the "zero `agent_tool_hub.*` imports" rule. Parameterize `setup_logging(log_dir=...)` to close the gap.
4. **`checkpoint._atomic_write` inlining** — Task 1 kept the method as a thin wrapper around the new util to limit edit scope. A follow-up can inline it and remove the method.
