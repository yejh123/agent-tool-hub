# Pipeline Speedup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Speed up the pipeline ~4-5x by parallelizing core API calls via `asyncio.gather()` and adding robust retry logic for aggressive concurrency.

**Architecture:** Add a `gather_batched()` utility that runs coroutines concurrently in chunks. Raise the concurrency limit to 25. Enhance retry logic with exponential backoff, 429 handling, and 403 rate-limit-exhausted recovery. Convert all serial `for` loops (except search queries) to concurrent gather calls.

**Tech Stack:** Python 3.13, asyncio, httpx, tqdm

---

## File Structure

| File | Responsibility |
|------|---------------|
| `agent_tool_hub/config.py` | Raise `MAX_CONCURRENT_REQUESTS` to 25 |
| `agent_tool_hub/utils.py` | Add `gather_batched()` async helper |
| `agent_tool_hub/github_client.py` | Enhanced retry: 2 retries, exponential backoff, 429, 403 rate-limit |
| `agent_tool_hub/discovery.py` | Parallelize README fetch, repo fetch, tree scan |
| `agent_tool_hub/pipeline.py` | Parallelize enrichment (contributors + authors) |
| `tests/test_config.py` | Update `MAX_CONCURRENT_REQUESTS` assertion |

---

### Task 1: Enhanced Retry Logic in `GitHubClient.get()`

**Files:**
- Modify: `agent_tool_hub/github_client.py`

- [ ] **Step 1: Replace the `get()` method with enhanced retry logic**

Read `agent_tool_hub/github_client.py`. Replace the `get()` method (currently lines 122-150) with:

```python
    async def get(
        self, url: str, client: httpx.AsyncClient, is_search: bool = False
    ) -> httpx.Response | None:
        """Make a rate-limited GET request. Returns None on 404."""
        async with self._semaphore:
            await self._check_rate_limit(is_search=is_search)
            for attempt in range(3):
                try:
                    response = await client.get(url, headers=self.headers, timeout=15.0)
                    self._update_rate_limit(response)
                    if response.status_code == 404:
                        return None
                    if response.status_code == 429:
                        retry_after = int(response.headers.get("Retry-After", "60"))
                        logger.warning(
                            f"429 Rate limited, sleeping {retry_after}s: {url}"
                        )
                        await asyncio.sleep(retry_after)
                        continue
                    if response.status_code == 403:
                        remaining = response.headers.get("X-RateLimit-Remaining")
                        if remaining == "0":
                            reset = float(
                                response.headers.get("X-RateLimit-Reset", "0")
                            )
                            wait = max(0, reset - time.time()) + 1
                            logger.warning(
                                f"Rate limit exhausted, sleeping {wait:.0f}s: {url}"
                            )
                            await asyncio.sleep(wait)
                            continue
                        logger.warning(f"403 Forbidden (not rate limit): {url}")
                        return None
                    response.raise_for_status()
                    return response
                except (httpx.TimeoutException, httpx.ConnectError) as exc:
                    backoff = 2 ** (attempt + 1)
                    if attempt < 2:
                        logger.warning(
                            f"Transient error for {url}, "
                            f"retrying in {backoff}s (attempt {attempt + 1}/3): {exc}"
                        )
                        await asyncio.sleep(backoff)
                    else:
                        logger.warning(f"All retries failed for {url}: {exc}")
                        return None
                except httpx.HTTPError as exc:
                    logger.warning(f"HTTP error for {url}: {exc}")
                    return None
            return None
```

Key changes from current code:
- 3 attempts (up from 2)
- Exponential backoff: 2s, 4s (was fixed 2s)
- New: 429 → sleep `Retry-After` seconds, then retry
- New: 403 with `X-RateLimit-Remaining: 0` → sleep until reset, then retry
- 403 without rate-limit exhaustion → return None (as before)

- [ ] **Step 2: Run all tests**

Run: `python -m pytest -v`
Expected: All 42 tests PASS (no tests directly exercise `get()` with 429/403 responses)

- [ ] **Step 3: Run linter**

Run: `ruff check agent_tool_hub/github_client.py`
Expected: No errors

- [ ] **Step 4: Commit**

```bash
git add agent_tool_hub/github_client.py
git commit -m "fix: enhanced retry — 3 attempts, exponential backoff, 429 and 403 rate-limit handling"
```

---

### Task 2: Raise Concurrency Limit and Add `gather_batched()`

**Files:**
- Modify: `agent_tool_hub/config.py`
- Modify: `agent_tool_hub/utils.py`
- Modify: `tests/test_config.py`

- [ ] **Step 1: Raise `MAX_CONCURRENT_REQUESTS` in `config.py`**

In `agent_tool_hub/config.py`, change line 57:

```python
MAX_CONCURRENT_REQUESTS = 25
```

- [ ] **Step 2: Update the test assertion in `tests/test_config.py`**

In `tests/test_config.py`, change the assertion in `test_constants_are_reasonable`:

```python
    assert MAX_CONCURRENT_REQUESTS == 25
```

- [ ] **Step 3: Add `gather_batched()` to `agent_tool_hub/utils.py`**

Read `agent_tool_hub/utils.py`. Add the following after the existing `get_logger` function:

```python
import asyncio
from collections.abc import Coroutine
from typing import Any


async def gather_batched(
    coros: list[Coroutine[Any, Any, Any]],
    batch_size: int = 25,
) -> list[Any]:
    """Run coroutines concurrently in batches, filtering out exceptions.

    Returns only successful results. Failed coroutines are logged and skipped,
    matching the existing behavior where fetch functions return None on failure.
    """
    logger = get_logger(__name__)
    successful_results: list[Any] = []
    for batch_start in range(0, len(coros), batch_size):
        batch = coros[batch_start:batch_start + batch_size]
        results = await asyncio.gather(*batch, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                logger.warning(f"Batch task failed: {result}")
            else:
                successful_results.append(result)
    return successful_results
```

Note: The `import logging` line already exists in `utils.py`. Add the `import asyncio`, `from collections.abc import Coroutine`, and `from typing import Any` at the top of the file.

The full `utils.py` should look like:

```python
"""Shared utilities for agent tool hub."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name."""
    return logging.getLogger(name)


async def gather_batched(
    coros: list[Coroutine[Any, Any, Any]],
    batch_size: int = 25,
) -> list[Any]:
    """Run coroutines concurrently in batches, filtering out exceptions.

    Returns only successful results. Failed coroutines are logged and skipped,
    matching the existing behavior where fetch functions return None on failure.
    """
    logger = get_logger(__name__)
    successful_results: list[Any] = []
    for batch_start in range(0, len(coros), batch_size):
        batch = coros[batch_start:batch_start + batch_size]
        results = await asyncio.gather(*batch, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                logger.warning(f"Batch task failed: {result}")
            else:
                successful_results.append(result)
    return successful_results
```

- [ ] **Step 4: Run all tests**

Run: `python -m pytest -v`
Expected: All 42 tests PASS

- [ ] **Step 5: Run linter**

Run: `ruff check agent_tool_hub/ tests/`
Expected: No errors

- [ ] **Step 6: Commit**

```bash
git add agent_tool_hub/config.py agent_tool_hub/utils.py tests/test_config.py
git commit -m "feat: raise concurrency to 25 and add gather_batched utility"
```

---

### Task 3: Parallelize Discovery Functions

**Files:**
- Modify: `agent_tool_hub/discovery.py`

This task converts 4 serial loops to concurrent `gather_batched()` calls. Search queries (`discover_repos`) stay serial.

- [ ] **Step 1: Add import for `gather_batched` at top of `discovery.py`**

```python
from agent_tool_hub.utils import gather_batched, get_logger
```

(Replace the existing `from agent_tool_hub.utils import get_logger` line.)

- [ ] **Step 2: Parallelize `discover_from_awesome()` — README fetch and repo metadata fetch**

Replace the entire `discover_from_awesome` function:

```python
async def discover_from_awesome(
    gh: GitHubClient, repos: list[dict], client: httpx.AsyncClient, verbose: bool = False
) -> list[dict]:
    """Parse awesome repos' READMEs to discover additional repos."""
    awesome_repos = [r for r in repos if is_awesome_repo(r["name"])]
    logger.info(f"Found {len(awesome_repos)} awesome repos to parse")

    extra_full_names: set[str] = set()
    known_full_names = {r["full_name"] for r in repos}

    # Fetch all READMEs concurrently
    readme_coros = [
        gh.fetch_readme(repo["full_name"], client=client) for repo in awesome_repos
    ]
    readmes = await gather_batched(readme_coros)
    logger.info(f"Fetched {len(readmes)} awesome READMEs")

    for readme in readmes:
        if readme is None:
            continue
        linked = extract_github_repos_from_readme(readme)
        for full_name in linked:
            if full_name not in known_full_names:
                extra_full_names.add(full_name)

    logger.info(f"Awesome repos yielded {len(extra_full_names)} new repos")

    # Fetch all discovered repo metadata concurrently
    repo_coros = [
        gh.fetch_repo(full_name, client=client) for full_name in extra_full_names
    ]
    fetched_repos = await gather_batched(repo_coros)

    return [r for r in fetched_repos if r is not None]
```

Note: tqdm bars are removed from this function. With concurrent execution, individual item progress bars don't work well. The `logger.info` lines provide phase-level feedback instead.

- [ ] **Step 3: Parallelize `discover_extra_repos()`**

Replace the entire function:

```python
async def discover_extra_repos(
    gh: GitHubClient,
    extra_names: list[str],
    known: set[str],
    client: httpx.AsyncClient,
    verbose: bool = False,
) -> list[dict]:
    """Fetch metadata for community-contributed repos not already known."""
    names_to_fetch = [n for n in extra_names if n not in known]
    if not names_to_fetch:
        return []
    repo_coros = [
        gh.fetch_repo(full_name, client=client) for full_name in names_to_fetch
    ]
    fetched_repos = await gather_batched(repo_coros)
    return [r for r in fetched_repos if r is not None]
```

- [ ] **Step 4: Parallelize `scan_container_repos()`**

Replace the entire function:

```python
async def scan_container_repos(
    gh: GitHubClient, repos: list[dict], client: httpx.AsyncClient, verbose: bool = False
) -> list[ToolItem]:
    """Scan container repos' trees to extract in-repo items."""
    container_repos = [r for r in repos if is_container_repo(r["full_name"])]
    logger.info(f"Scanning {len(container_repos)} container repos")

    # Fetch all trees concurrently
    tree_coros = [
        gh.fetch_tree(repo["full_name"], client=client) for repo in container_repos
    ]
    trees = await gather_batched(tree_coros)

    all_items: list[ToolItem] = []
    for repo, tree in zip(container_repos, trees, strict=False):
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

**Important:** `gather_batched` filters out exceptions, so when a tree fetch fails the result is omitted. But `zip(container_repos, trees)` assumes 1:1 correspondence. Since `gather_batched` drops failures, the indices won't line up. Fix: don't use `gather_batched` here — use `asyncio.gather` directly with `return_exceptions=True` so we preserve ordering:

```python
async def scan_container_repos(
    gh: GitHubClient, repos: list[dict], client: httpx.AsyncClient, verbose: bool = False
) -> list[ToolItem]:
    """Scan container repos' trees to extract in-repo items."""
    container_repos = [r for r in repos if is_container_repo(r["full_name"])]
    logger.info(f"Scanning {len(container_repos)} container repos")

    # Fetch all trees concurrently, preserving order for zip
    tree_coros = [
        gh.fetch_tree(repo["full_name"], client=client) for repo in container_repos
    ]
    trees = await asyncio.gather(*tree_coros, return_exceptions=True)

    all_items: list[ToolItem] = []
    for repo, tree in zip(container_repos, trees, strict=True):
        if isinstance(tree, Exception):
            logger.warning(f"Failed to fetch tree for {repo['full_name']}: {tree}")
            continue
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

- [ ] **Step 5: Remove unused `tqdm` import if no longer used in discovery.py**

Check if `tqdm` is still used in `discover_repos()`. It is — the search query loop still uses tqdm. So keep the import.

However, `discover_from_awesome`, `discover_extra_repos`, and `scan_container_repos` no longer use tqdm. That's fine — the import stays for `discover_repos`.

- [ ] **Step 6: Run all tests**

Run: `python -m pytest -v`
Expected: All 42 tests PASS

- [ ] **Step 7: Run linter**

Run: `ruff check agent_tool_hub/discovery.py`
Expected: No errors

- [ ] **Step 8: Commit**

```bash
git add agent_tool_hub/discovery.py
git commit -m "feat: parallelize discovery — concurrent README, repo, and tree fetches"
```

---

### Task 4: Parallelize Enrichment

**Files:**
- Modify: `agent_tool_hub/pipeline.py`

- [ ] **Step 1: Add `gather_batched` import to `pipeline.py`**

Replace:
```python
from agent_tool_hub.utils import get_logger
```
With:
```python
from agent_tool_hub.utils import gather_batched, get_logger
```

- [ ] **Step 2: Replace `_enrich_items()` with concurrent version**

Replace the entire `_enrich_items` function:

```python
async def _enrich_items(
    gh: GitHubClient,
    items: list[ToolItem],
    client: httpx.AsyncClient,
    verbose: bool = False,
) -> list[ToolItem]:
    """Enrich items with contributor count and author followers."""
    # Group items by repo
    repo_items: dict[str, list[ToolItem]] = {}
    for item in items:
        repo_items.setdefault(item.repo_full_name, []).append(item)

    # Fetch all contributor counts concurrently
    repo_names = list(repo_items.keys())
    contributor_coros = [
        gh.fetch_contributors_count(full_name, client=client)
        for full_name in repo_names
    ]
    contributor_counts = await asyncio.gather(*contributor_coros, return_exceptions=True)

    for full_name, count in zip(repo_names, contributor_counts, strict=True):
        if isinstance(count, Exception):
            logger.warning(f"Failed to fetch contributors for {full_name}: {count}")
            count = 0
        logger.debug(f"Repo '{full_name}' has {count} contributors")
        for item in repo_items[full_name]:
            item.contributors_count = count

    # Fetch all author profiles concurrently
    unique_owners = list(dict.fromkeys(item.repo_full_name.split("/")[0] for item in items))
    user_coros = [gh.fetch_user(owner, client=client) for owner in unique_owners]
    user_results = await asyncio.gather(*user_coros, return_exceptions=True)

    seen_owners: dict[str, int] = {}
    for owner, user in zip(unique_owners, user_results, strict=True):
        if isinstance(user, Exception):
            logger.warning(f"Failed to fetch user {owner}: {user}")
            followers = 0
        else:
            followers = user["followers"] if user else 0
        seen_owners[owner] = followers
        logger.debug(f"Author '{owner}' has {followers} followers")

    for item in items:
        owner = item.repo_full_name.split("/")[0]
        item.author_followers = seen_owners[owner]

    return items
```

Note: Uses `asyncio.gather` directly (not `gather_batched`) because we need 1:1 correspondence with the input list for the zip. The semaphore inside `GitHubClient.get()` already limits concurrency to 25.

- [ ] **Step 3: Add `asyncio` import to pipeline.py if not already present**

Check if `asyncio` is imported. It is NOT currently imported in `pipeline.py`. Add it:

```python
import asyncio
```

at the top of the file, after the docstring and before the other imports.

- [ ] **Step 4: Remove unused `tqdm` import from pipeline.py**

`_enrich_items` was the only function in `pipeline.py` that used `tqdm`. Now it doesn't. Remove:

```python
from tqdm import tqdm
```

- [ ] **Step 5: Run all tests**

Run: `python -m pytest -v`
Expected: All 42 tests PASS

- [ ] **Step 6: Run linter**

Run: `ruff check agent_tool_hub/pipeline.py`
Expected: No errors

- [ ] **Step 7: Commit**

```bash
git add agent_tool_hub/pipeline.py
git commit -m "feat: parallelize enrichment — concurrent contributor and author fetches"
```

---

## Dependency Order

Task 1 (retry logic) should be done first — it's the safety net for aggressive concurrency.

Task 2 (concurrency limit + gather_batched) should be done second — it provides the tools for Tasks 3 and 4.

Tasks 3 and 4 can be done in parallel after Tasks 1 and 2 are complete (they modify different files).

**Recommended order:** 1 → 2 → (3, 4 in parallel)

---

## Notes for Implementers

1. **Why `asyncio.gather` instead of `gather_batched` for ordered results:** `scan_container_repos` and `_enrich_items` need to zip results back to their inputs. `gather_batched` filters out exceptions which breaks the 1:1 correspondence. Use `asyncio.gather(*coros, return_exceptions=True)` directly and handle exceptions inline.

2. **Why `gather_batched` for unordered results:** `discover_from_awesome` and `discover_extra_repos` collect results into a flat list where order doesn't matter. `gather_batched` is simpler here — it handles batching and exception filtering.

3. **Semaphore already limits concurrency:** `GitHubClient.get()` wraps every request in `async with self._semaphore`. Even if we `asyncio.gather` 200 coroutines, only 25 run at a time. This is the throttle that prevents overwhelming the API.

4. **tqdm removal:** With concurrent execution, per-item tqdm bars don't work (all items in a batch complete simultaneously). The `logger.info` lines at phase boundaries provide sufficient feedback. `discover_repos` keeps its tqdm bar since it remains serial.

5. **Search queries stay serial:** `discover_repos` is unchanged. The search API has a 30 req/min limit with mandatory 2s delays between queries. Parallelizing would immediately trigger rate limiting.
