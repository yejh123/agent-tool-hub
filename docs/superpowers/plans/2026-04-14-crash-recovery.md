# Pipeline Crash Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent data loss on pipeline crashes by saving partial results after each batch and resuming from the last checkpoint on restart.

**Architecture:** Add atomic writes, partial checkpoint methods (`save_partial`/`load_partial`), and `complete` flag to `PipelineCheckpoint`. Each discovery/enrichment function loads partial results, skips already-fetched keys, fetches remaining items in batches with incremental saves, then marks the phase complete. Sets are sorted before iteration for deterministic ordering.

**Tech Stack:** Python 3.12, asyncio, json, pathlib

---

## File Structure

| File | Responsibility |
|------|---------------|
| `agent_tool_hub/checkpoint.py` | Atomic writes, `save_partial()`, `load_partial()`, `complete` flag in metadata |
| `agent_tool_hub/discovery.py` | Key-based resume + batch-level checkpointing in `discover_from_awesome`, `discover_extra_repos`, `scan_container_repos` |
| `agent_tool_hub/pipeline.py` | Pass checkpoint to discovery/enrichment; key-based resume in `_enrich_items` |
| `agent_tool_hub/config.py` | Add `BATCH_SIZE = 25` constant |
| `tests/test_checkpoint.py` | Tests for new checkpoint methods |

---

### Task 1: Atomic Writes in PipelineCheckpoint

**Files:**
- Modify: `agent_tool_hub/checkpoint.py`
- Test: `tests/test_checkpoint.py`

- [ ] **Step 1: Write the failing test for atomic write**

Add to `tests/test_checkpoint.py`:

```python
def test_save_uses_atomic_write(checkpoint, cache_dir):
    """Verify save writes via tmp file (no .tmp left behind)."""
    checkpoint.save(phase="test_phase", data=["hello"])
    # The .tmp file should not exist after a successful save
    tmp_path = cache_dir / "test_phase.json.tmp"
    assert not tmp_path.exists()
    # But the .json file should exist and be valid
    phase_path = cache_dir / "test_phase.json"
    assert phase_path.exists()
    loaded = json.loads(phase_path.read_text())
    assert loaded == ["hello"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_checkpoint.py::test_save_uses_atomic_write -v`
Expected: PASS (existing behavior already doesn't leave .tmp files — this test validates the baseline)

- [ ] **Step 3: Add `_atomic_write` method and update `save` and `_update_metadata`**

In `agent_tool_hub/checkpoint.py`, add the `_atomic_write` method and update `save` and `_update_metadata` to use it:

```python
    def _atomic_write(self, path: Path, content: str) -> None:
        """Write content atomically via tmp file + rename."""
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(content)
        tmp_path.rename(path)

    def save(self, phase: str, data: Any) -> None:
        """Save data for a phase with timestamp."""
        phase_path = self._cache_dir / f"{phase}.json"
        self._atomic_write(
            phase_path,
            json.dumps(data, indent=2, ensure_ascii=False, default=str),
        )
        self._update_metadata(phase=phase, complete=True)
        logger.info(f"Saved checkpoint: {phase} ({phase_path.stat().st_size} bytes)")

    def _update_metadata(self, phase: str, complete: bool = True) -> None:
        """Update metadata.json with timestamp for a phase."""
        metadata = self._load_metadata()
        metadata[phase] = {"timestamp": time.time(), "complete": complete}
        metadata_path = self._cache_dir / "metadata.json"
        self._atomic_write(metadata_path, json.dumps(metadata, indent=2))
```

Add a method to clean up stale `.tmp` files on startup (spec §2 requirement):

```python
    def cleanup_stale_tmp_files(self) -> None:
        """Remove stale .tmp files left by interrupted atomic writes."""
        if not self._cache_dir.exists():
            return
        for tmp_path in self._cache_dir.glob("*.tmp"):
            logger.warning(f"Removing stale tmp file: {tmp_path}")
            tmp_path.unlink()
```

Also update `is_fresh` to check the `complete` flag:

```python
    def is_fresh(self, phase: str) -> bool:
        """Check if a checkpoint exists, is within TTL, and is complete.

        Freshness is TTL-based only. Config/query changes are not tracked;
        use --no-cache to force a full re-run after modifying queries or
        extra-repos.txt.
        """
        phase_path = self._cache_dir / f"{phase}.json"
        if not phase_path.exists():
            return False
        metadata = self._load_metadata()
        phase_meta = metadata.get(phase)
        if phase_meta is None:
            return False
        if not phase_meta.get("complete", True):
            return False
        age = time.time() - phase_meta["timestamp"]
        return age < self._ttl_seconds
```

Remove the `self._cache_dir.mkdir(parents=True, exist_ok=True)` from the old `save` method since `_atomic_write` handles it.

- [ ] **Step 4: Write test for stale `.tmp` cleanup**

Add to `tests/test_checkpoint.py`:

```python
def test_cleanup_stale_tmp_files(checkpoint, cache_dir):
    """Verify stale .tmp files are removed on cleanup."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    stale_tmp = cache_dir / "partial.json.tmp"
    stale_tmp.write_text('{"incomplete": true}')
    assert stale_tmp.exists()

    checkpoint.cleanup_stale_tmp_files()
    assert not stale_tmp.exists()
```

- [ ] **Step 5: Run all tests**

Run: `python -m pytest tests/test_checkpoint.py -v`
Expected: All 9 tests PASS

- [ ] **Step 6: Run linter**

Run: `ruff check agent_tool_hub/checkpoint.py tests/test_checkpoint.py`
Expected: No errors

- [ ] **Step 7: Commit**

```bash
git add agent_tool_hub/checkpoint.py tests/test_checkpoint.py
git commit -m "feat: atomic writes and complete flag in PipelineCheckpoint"
```

---

### Task 2: Partial Checkpoint Methods

**Files:**
- Modify: `agent_tool_hub/checkpoint.py`
- Test: `tests/test_checkpoint.py`

- [ ] **Step 1: Write failing tests for `save_partial` and `load_partial`**

Add to `tests/test_checkpoint.py`:

```python
def test_load_partial_returns_empty_dict_when_no_data(checkpoint):
    result = checkpoint.load_partial(phase="02a_readmes")
    assert result == {}


def test_save_partial_and_load_partial(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"owner/repo1": "readme1"})
    loaded = checkpoint.load_partial(phase="02a_readmes")
    assert loaded == {"owner/repo1": "readme1"}


def test_save_partial_accumulates(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"owner/repo1": "readme1"})
    checkpoint.save_partial(
        phase="02a_readmes",
        partial_data={"owner/repo1": "readme1", "owner/repo2": "readme2"},
    )
    loaded = checkpoint.load_partial(phase="02a_readmes")
    assert loaded == {"owner/repo1": "readme1", "owner/repo2": "readme2"}


def test_partial_checkpoint_is_not_fresh(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"key": "value"})
    assert checkpoint.is_fresh(phase="02a_readmes") is False


def test_complete_save_after_partial_is_fresh(checkpoint):
    checkpoint.save_partial(phase="02a_readmes", partial_data={"key": "value"})
    checkpoint.save(phase="02a_readmes", data=["final result"])
    assert checkpoint.is_fresh(phase="02a_readmes") is True
    assert checkpoint.load(phase="02a_readmes") == ["final result"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_checkpoint.py -v -k "partial"`
Expected: FAIL — `save_partial` and `load_partial` don't exist yet

- [ ] **Step 3: Implement `save_partial` and `load_partial`**

Add to `PipelineCheckpoint` class in `agent_tool_hub/checkpoint.py`:

```python
    def save_partial(self, phase: str, partial_data: dict) -> None:
        """Save partial results for a phase (key-value dict).

        Marks the phase as incomplete in metadata. On pipeline restart,
        load_partial() retrieves these results so the phase can resume
        from where it left off.
        """
        phase_path = self._cache_dir / f"{phase}.json"
        self._atomic_write(
            phase_path,
            json.dumps(partial_data, indent=2, ensure_ascii=False, default=str),
        )
        self._update_metadata(phase=phase, complete=False)

    def load_partial(self, phase: str) -> dict:
        """Load partial results for a phase. Returns empty dict if none exist."""
        phase_path = self._cache_dir / f"{phase}.json"
        if not phase_path.exists():
            return {}
        try:
            data = json.loads(phase_path.read_text())
        except json.JSONDecodeError:
            logger.warning(f"Corrupt partial checkpoint for {phase}, starting fresh")
            return {}
        if not isinstance(data, dict):
            return {}
        logger.info(f"Loaded partial checkpoint: {phase} ({len(data)} items)")
        return data
```

- [ ] **Step 4: Run all tests**

Run: `python -m pytest tests/test_checkpoint.py -v`
Expected: All 13 tests PASS

- [ ] **Step 5: Run linter**

Run: `ruff check agent_tool_hub/checkpoint.py tests/test_checkpoint.py`
Expected: No errors

- [ ] **Step 6: Commit**

```bash
git add agent_tool_hub/checkpoint.py tests/test_checkpoint.py
git commit -m "feat: add save_partial and load_partial for incremental checkpointing"
```

---

### Task 3: Add BATCH_SIZE Constant

**Files:**
- Modify: `agent_tool_hub/config.py`

- [ ] **Step 1: Add `BATCH_SIZE` constant**

In `agent_tool_hub/config.py`, add after line 57 (`MAX_CONCURRENT_REQUESTS = 25`):

```python
BATCH_SIZE = 25
```

- [ ] **Step 2: Run linter**

Run: `ruff check agent_tool_hub/config.py`
Expected: No errors

- [ ] **Step 3: Commit**

```bash
git add agent_tool_hub/config.py
git commit -m "feat: add BATCH_SIZE constant for incremental checkpointing"
```

---

### Task 4: Incremental Checkpointing in `discover_from_awesome`

**Files:**
- Modify: `agent_tool_hub/discovery.py`

This is the most complex function to convert. It has two stages: (a) fetch READMEs, (b) fetch repo metadata. Each becomes a sub-phase with its own checkpoint.

- [ ] **Step 1: Add checkpoint import and update function signature**

In `agent_tool_hub/discovery.py`, add the checkpoint import:

```python
from agent_tool_hub.checkpoint import PipelineCheckpoint
from agent_tool_hub.config import BATCH_SIZE, CORE_QUERIES, EXTENDED_QUERIES, SEARCH_DELAY_SECONDS
```

(Replace the existing `from agent_tool_hub.config import CORE_QUERIES, EXTENDED_QUERIES, SEARCH_DELAY_SECONDS` line.)

- [ ] **Step 2: Replace `discover_from_awesome` with incremental version**

Replace the entire function (lines 167-196) with:

```python
async def discover_from_awesome(
    gh: GitHubClient,
    repos: list[dict],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[dict]:
    """Parse awesome repos' READMEs to discover additional repos."""
    awesome_repos = [r for r in repos if is_awesome_repo(r["name"])]
    logger.info(f"Found {len(awesome_repos)} awesome repos to parse")

    known_full_names = {r["full_name"] for r in repos}

    # Sub-phase A: Fetch all READMEs with incremental checkpointing
    partial_readmes: dict[str, str | None] = {}
    if checkpoint:
        partial_readmes = checkpoint.load_partial("02a_awesome_readmes")

    readme_keys = [repo["full_name"] for repo in awesome_repos]
    keys_to_fetch = [k for k in readme_keys if k not in partial_readmes]
    logger.info(
        f"Fetching {len(keys_to_fetch)} READMEs "
        f"({len(partial_readmes)} already cached)"
    )

    for batch_start in range(0, len(keys_to_fetch), BATCH_SIZE):
        batch_keys = keys_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_readme(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch README for {key}: {result}")
                partial_readmes[key] = None
            else:
                partial_readmes[key] = result
        if checkpoint:
            checkpoint.save_partial("02a_awesome_readmes", partial_readmes)

    if checkpoint:
        checkpoint.save("02a_awesome_readmes", partial_readmes)

    # Extract repo names from READMEs
    extra_full_names: set[str] = set()
    for readme in partial_readmes.values():
        if readme is None:
            continue
        linked = extract_github_repos_from_readme(readme)
        for full_name in linked:
            if full_name not in known_full_names:
                extra_full_names.add(full_name)

    logger.info(f"Awesome repos yielded {len(extra_full_names)} new repos")

    # Sub-phase B: Fetch repo metadata with incremental checkpointing
    # Sort for deterministic ordering (sets have non-deterministic iteration)
    sorted_extra_names = sorted(extra_full_names)

    partial_repos: dict[str, dict | None] = {}
    if checkpoint:
        partial_repos = checkpoint.load_partial("02b_awesome_repos")

    names_to_fetch = [n for n in sorted_extra_names if n not in partial_repos]
    logger.info(
        f"Fetching {len(names_to_fetch)} repo metadata "
        f"({len(partial_repos)} already cached)"
    )

    for batch_start in range(0, len(names_to_fetch), BATCH_SIZE):
        batch_keys = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_repo(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch repo {key}: {result}")
                partial_repos[key] = None
            else:
                partial_repos[key] = result
        if checkpoint:
            checkpoint.save_partial("02b_awesome_repos", partial_repos)

    if checkpoint:
        checkpoint.save("02b_awesome_repos", partial_repos)

    return [r for r in partial_repos.values() if r is not None]
```

- [ ] **Step 3: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 4: Run linter**

Run: `ruff check agent_tool_hub/discovery.py`
Expected: No errors

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/discovery.py
git commit -m "feat: incremental checkpointing in discover_from_awesome"
```

---

### Task 5: Incremental Checkpointing in `discover_extra_repos`

**Files:**
- Modify: `agent_tool_hub/discovery.py`

- [ ] **Step 1: Replace `discover_extra_repos` with incremental version**

Replace the entire function (currently lines 214-227 approximately, but may have shifted after Task 4) with:

```python
async def discover_extra_repos(
    gh: GitHubClient,
    extra_names: list[str],
    known: set[str],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[dict]:
    """Fetch metadata for community-contributed repos not already known."""
    names_to_check = [n for n in extra_names if n not in known]
    if not names_to_check:
        return []

    partial_repos: dict[str, dict | None] = {}
    if checkpoint:
        partial_repos = checkpoint.load_partial("03_extra_repos")

    names_to_fetch = [n for n in names_to_check if n not in partial_repos]
    logger.info(
        f"Fetching {len(names_to_fetch)} extra repos "
        f"({len(partial_repos)} already cached)"
    )

    for batch_start in range(0, len(names_to_fetch), BATCH_SIZE):
        batch_keys = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_repo(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch repo {key}: {result}")
                partial_repos[key] = None
            else:
                partial_repos[key] = result
        if checkpoint:
            checkpoint.save_partial("03_extra_repos", partial_repos)

    if checkpoint:
        checkpoint.save("03_extra_repos", partial_repos)

    return [r for r in partial_repos.values() if r is not None]
```

- [ ] **Step 2: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 3: Run linter**

Run: `ruff check agent_tool_hub/discovery.py`
Expected: No errors

- [ ] **Step 4: Commit**

```bash
git add agent_tool_hub/discovery.py
git commit -m "feat: incremental checkpointing in discover_extra_repos"
```

---

### Task 6: Incremental Checkpointing in `scan_container_repos`

**Files:**
- Modify: `agent_tool_hub/discovery.py`

- [ ] **Step 1: Replace `scan_container_repos` with incremental version**

Replace the entire function with:

```python
async def scan_container_repos(
    gh: GitHubClient,
    repos: list[dict],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[ToolItem]:
    """Scan container repos' trees to extract in-repo items."""
    container_repos = [r for r in repos if is_container_repo(r["full_name"])]
    logger.info(f"Scanning {len(container_repos)} container repos")

    # Key-based resume: load previously fetched trees
    partial_trees: dict[str, list[dict] | None] = {}
    if checkpoint:
        partial_trees = checkpoint.load_partial("04_trees")

    keys_to_fetch = [r["full_name"] for r in container_repos if r["full_name"] not in partial_trees]
    logger.info(
        f"Fetching {len(keys_to_fetch)} trees "
        f"({len(partial_trees)} already cached)"
    )

    for batch_start in range(0, len(keys_to_fetch), BATCH_SIZE):
        batch_keys = keys_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_tree(key, client=client) for key in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch tree for {key}: {result}")
                partial_trees[key] = None
            else:
                partial_trees[key] = result
        if checkpoint:
            checkpoint.save_partial("04_trees", partial_trees)

    if checkpoint:
        checkpoint.save("04_trees", partial_trees)

    # Process trees into items
    all_items: list[ToolItem] = []
    for repo in container_repos:
        tree = partial_trees.get(repo["full_name"])
        if tree is None:
            continue
        items = extract_items_from_tree(
            tree=tree,
            repo_full_name=repo["full_name"],
            repo_html_url=repo["html_url"],
        )
        logger.debug(f"Container '{repo['full_name']}' yielded {len(items)} items")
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

Note: This replaces the `asyncio.gather` + `zip(strict=True)` pattern with key-based lookup from the partial dict. No more ordering dependency — each repo looks up its tree by `full_name`.

- [ ] **Step 2: Remove unused `gather_batched` import if no longer used**

Check if `gather_batched` is still used anywhere in `discovery.py`. After Tasks 4-6, all three functions that used it now use inline batch loops instead. `discover_repos` never used it. Remove:

```python
from agent_tool_hub.utils import gather_batched, get_logger
```

Replace with:

```python
from agent_tool_hub.utils import get_logger
```

- [ ] **Step 3: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 4: Run linter**

Run: `ruff check agent_tool_hub/discovery.py`
Expected: No errors

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/discovery.py
git commit -m "feat: incremental checkpointing in scan_container_repos"
```

---

### Task 7: Incremental Checkpointing in `_enrich_items`

**Files:**
- Modify: `agent_tool_hub/pipeline.py`

- [ ] **Step 1: Add checkpoint import**

In `agent_tool_hub/pipeline.py`, add:

```python
from agent_tool_hub.config import BATCH_SIZE
```

The `PipelineCheckpoint` import already exists in `pipeline.py` (line 11).

- [ ] **Step 2: Replace `_enrich_items` with incremental version**

Replace the entire function (lines 31-74) with:

```python
async def _enrich_items(
    gh: GitHubClient,
    items: list[ToolItem],
    client: httpx.AsyncClient,
    verbose: bool = False,
    checkpoint: PipelineCheckpoint | None = None,
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    # Group items by repo
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    # Sub-phase A: Fetch contributor counts with incremental checkpointing
    repo_names = list(repo_items.keys())

    partial_contributors: dict[str, int] = {}
    if checkpoint:
        partial_contributors = checkpoint.load_partial("06a_contributor_counts")

    names_to_fetch = [n for n in repo_names if n not in partial_contributors]
    logger.info(
        f"Fetching {len(names_to_fetch)} contributor counts "
        f"({len(partial_contributors)} already cached)"
    )

    for batch_start in range(0, len(names_to_fetch), BATCH_SIZE):
        batch_keys = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [
            gh.fetch_contributors_count(full_name, client=client)
            for full_name in batch_keys
        ]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch contributors for {key}: {result}")
                partial_contributors[key] = 0
            else:
                partial_contributors[key] = result
        if checkpoint:
            checkpoint.save_partial("06a_contributor_counts", partial_contributors)

    if checkpoint:
        checkpoint.save("06a_contributor_counts", partial_contributors)

    for full_name, count in partial_contributors.items():
        logger.debug(f"Repo '{full_name}' has {count} contributors")
        for item in repo_items.get(full_name, []):
            item.contributors_count = count

    # Sub-phase B: Fetch author profiles with incremental checkpointing
    unique_owners = list(dict.fromkeys(
        item.repo_full_name.split("/")[0] for item in items
    ))

    partial_authors: dict[str, int] = {}
    if checkpoint:
        partial_authors = checkpoint.load_partial("06b_author_profiles")

    owners_to_fetch = [o for o in unique_owners if o not in partial_authors]
    logger.info(
        f"Fetching {len(owners_to_fetch)} author profiles "
        f"({len(partial_authors)} already cached)"
    )

    for batch_start in range(0, len(owners_to_fetch), BATCH_SIZE):
        batch_keys = owners_to_fetch[batch_start:batch_start + BATCH_SIZE]
        batch_coros = [gh.fetch_user(owner, client=client) for owner in batch_keys]
        results = await asyncio.gather(*batch_coros, return_exceptions=True)
        for key, result in zip(batch_keys, results):
            if isinstance(result, Exception):
                logger.warning(f"Failed to fetch user {key}: {result}")
                partial_authors[key] = 0
            else:
                followers = result["followers"] if result else 0
                partial_authors[key] = followers
        if checkpoint:
            checkpoint.save_partial("06b_author_profiles", partial_authors)

    if checkpoint:
        checkpoint.save("06b_author_profiles", partial_authors)

    for owner, followers in partial_authors.items():
        logger.debug(f"Author '{owner}' has {followers} followers")

    for item in items:
        owner = item.repo_full_name.split("/")[0]
        item.author_followers = partial_authors.get(owner, 0)

    return items
```

- [ ] **Step 3: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 4: Run linter**

Run: `ruff check agent_tool_hub/pipeline.py`
Expected: No errors

- [ ] **Step 5: Commit**

```bash
git add agent_tool_hub/pipeline.py
git commit -m "feat: incremental checkpointing in _enrich_items"
```

---

### Task 8: Wire Checkpoint Through Pipeline Orchestrator

**Files:**
- Modify: `agent_tool_hub/pipeline.py`

- [ ] **Step 1: Update `run_pipeline` to pass checkpoint to all functions**

In `run_pipeline`, add cleanup call after checkpoint initialization (after line 88):

```python
    checkpoint = PipelineCheckpoint(cache_dir=Path(".cache"), ttl_hours=cache_ttl)
    if no_cache:
        checkpoint.clear()
    checkpoint.cleanup_stale_tmp_files()
```

Then update these call sites:

**Phase 2** — change lines 103-105:

```python
        # 2. Parse awesome repos for additional candidates
        if checkpoint.is_fresh("02_awesome_repos"):
            awesome_repos = checkpoint.load("02_awesome_repos")
        else:
            awesome_repos = await discover_from_awesome(
                gh, repos, client=client, verbose=verbose, checkpoint=checkpoint
            )
            checkpoint.save("02_awesome_repos", awesome_repos)
```

**Phase 3** — change lines 113-117:

```python
        # 3. Load community-contributed repos
        extra_names = load_extra_repos(extra_repos_path)
        known = {r["full_name"] for r in repos_with_awesome}
        if checkpoint.is_fresh("03_all_repos"):
            extra = checkpoint.load("03_all_repos")
        else:
            extra = await discover_extra_repos(
                gh, extra_names, known, client=client, verbose=verbose,
                checkpoint=checkpoint,
            )
            checkpoint.save("03_all_repos", extra)
```

**Phase 4** — change lines 126-128:

```python
        if checkpoint.is_fresh("04_tree_items"):
            tree_items_dicts = checkpoint.load("04_tree_items")
            tree_items = [ToolItem(**d) for d in tree_items_dicts]
        else:
            tree_items = await scan_container_repos(
                gh, all_repos, client=client, verbose=verbose, checkpoint=checkpoint
            )
            checkpoint.save("04_tree_items", [t.model_dump() for t in tree_items])
```

**Phase 6** — change lines 144-146:

```python
        if checkpoint.is_fresh("06_enriched_items"):
            enriched_dicts = checkpoint.load("06_enriched_items")
            all_items = [ToolItem(**d) for d in enriched_dicts]
        else:
            all_items = await _enrich_items(
                gh, all_items, client=client, verbose=verbose, checkpoint=checkpoint
            )
            checkpoint.save("06_enriched_items", [i.model_dump() for i in all_items])
```

- [ ] **Step 2: Run all tests**

Run: `python -m pytest -v`
Expected: All tests PASS

- [ ] **Step 3: Run linter**

Run: `ruff check agent_tool_hub/pipeline.py`
Expected: No errors

- [ ] **Step 4: Commit**

```bash
git add agent_tool_hub/pipeline.py
git commit -m "feat: wire checkpoint through pipeline orchestrator for crash recovery"
```

---

## Dependency Order

Task 1 → Task 2 → Task 3 → Tasks 4, 5, 6 (can be parallel, different functions) → Task 7 → Task 8

Tasks 4, 5, 6 all modify `discovery.py` so they should be done sequentially despite being logically independent.

**Recommended order:** 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8

---

## Notes for Implementers

1. **Why key-based, not index-based:** Sets iterate in non-deterministic order across Python restarts (hash randomization). Index-based skip would skip wrong items after a restart. Key-based resume uses `{full_name: result}` dicts so each item is identified by its unique key.

2. **Why `sorted()` on sets:** `extra_full_names` in `discover_from_awesome` is a `set`. Before creating coroutines, convert to `sorted()` for deterministic ordering. This ensures logging and progress are consistent across runs.

3. **Why atomic writes:** `Path.write_text()` truncates then writes. A crash mid-write corrupts the file. Write-then-rename (`tmp_path.rename(path)`) is atomic on POSIX — the file appears with full contents or not at all.

4. **Why exceptions become `None`/`0`:** Exceptions can't be serialized to JSON. Storing them as strings via `default=str` would bypass `isinstance(result, Exception)` checks on reload. Instead, failed fetches are stored as `None` (for repo/tree/readme data) or `0` (for counts).

5. **Sub-phase naming convention:** `02a_awesome_readmes`, `02b_awesome_repos`, `06a_contributor_counts`, `06b_author_profiles`. Parent phases (`02_awesome_repos`, `06_enriched_items`) are marked complete by `run_pipeline` after all sub-phases finish.
