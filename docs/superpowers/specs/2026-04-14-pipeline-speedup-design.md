# Agent Tool Hub — Pipeline Speedup Spec

## Goal

Speed up the pipeline by parallelizing core API calls via `asyncio.gather()` and adding robust retry logic for aggressive concurrency.

## Scope

3 areas of change applied to the existing `agent_tool_hub/` package.

---

## 1. Raise Concurrency Limit

Change `MAX_CONCURRENT_REQUESTS` from 10 to 25 in `config.py`.

The core API allows 5000 req/hr (~83/min). At 25 concurrent with ~200ms average latency, throughput is ~125 req/min — well within limits. The semaphore in `GitHubClient` already enforces this cap.

---

## 2. Concurrent Batch Execution

### New helper: `gather_batched()` in `utils.py`

```python
async def gather_batched(
    coros: list[Coroutine],
    batch_size: int = 25,
) -> list:
    """Run coroutines concurrently in batches, filtering out exceptions."""
```

Runs coroutines through `asyncio.gather(*batch, return_exceptions=True)` in chunks of `batch_size`. Exceptions are logged and filtered out (return only successful results). This matches the current behavior where `fetch_repo` etc. return `None` on failure.

### Functions to parallelize

| Function | Current pattern | New pattern |
|----------|----------------|-------------|
| `discover_from_awesome()` — README fetch | `for repo: await fetch_readme()` | `gather_batched([fetch_readme(r) for r in awesome_repos])` |
| `discover_from_awesome()` — repo metadata | `for name: await fetch_repo()` | `gather_batched([fetch_repo(n) for n in names])` |
| `discover_extra_repos()` | `for name: await fetch_repo()` | `gather_batched([fetch_repo(n) for n in names])` |
| `scan_container_repos()` | `for repo: await fetch_tree()` | `gather_batched([fetch_tree(r) for r in repos])` |
| `_enrich_items()` — contributors | `for name: await fetch_contributors_count()` | `gather_batched([fetch_contributors_count(n) for n in names])` |
| `_enrich_items()` — authors | `for owner: await fetch_user()` | `gather_batched([fetch_user(o) for o in owners])` |

### What stays serial

- **`discover_repos()`** — search queries. The search API has a 30 req/min limit and requires a 2s delay between queries. This must remain serial.
- **`search_repos()`** — pagination within a single query. Pages are fetched sequentially with a 2s delay.

### tqdm interaction

`tqdm` progress bars don't work naturally with `asyncio.gather` (all items complete at once per batch). Two options:
- Wrap each coroutine to call `tqdm.update(1)` on completion.
- Simpler: use a batch-level progress bar (one tick per batch of 25).

Use the simpler batch-level approach. Each batch tick represents up to 25 items completing.

---

## 3. Enhanced Retry Logic

### Changes to `GitHubClient.get()`

Increase from 1 retry to 2 retries with exponential backoff:

- Attempt 0: immediate
- Attempt 1: sleep 2s
- Attempt 2: sleep 4s

### New: 429 Too Many Requests handling

Currently not handled (falls through to `raise_for_status()` → `HTTPError`). Add explicit handling:

```python
if response.status_code == 429:
    retry_after = int(response.headers.get("Retry-After", "60"))
    logger.warning(f"429 Rate limited, sleeping {retry_after}s: {url}")
    await asyncio.sleep(retry_after)
    continue  # retry the request
```

### Improved: 403 rate-limit-exhausted handling

Currently returns `None` immediately on 403. Change to: if `X-RateLimit-Remaining` is `0`, sleep until reset time and retry. If it's a non-rate-limit 403 (permissions), return `None` as before.

```python
if response.status_code == 403:
    remaining = response.headers.get("X-RateLimit-Remaining")
    if remaining == "0":
        reset = float(response.headers.get("X-RateLimit-Reset", "0"))
        wait = max(0, reset - time.time()) + 1
        logger.warning(f"Rate limit exhausted, sleeping {wait:.0f}s")
        await asyncio.sleep(wait)
        continue  # retry
    else:
        logger.warning(f"403 Forbidden (not rate limit): {url}")
        return None
```

### Transient failure retries

Keep existing `TimeoutException` and `ConnectError` handling but extend to 2 retries with exponential backoff (2s, 4s).

---

## Files Changed

| File | Changes |
|------|---------|
| `agent_tool_hub/config.py` | `MAX_CONCURRENT_REQUESTS = 25` |
| `agent_tool_hub/utils.py` | Add `gather_batched()` helper |
| `agent_tool_hub/github_client.py` | Enhanced retry: 2 retries, 429 handling, 403 rate-limit retry |
| `agent_tool_hub/discovery.py` | Parallelize README fetch, repo fetch, tree scan |
| `agent_tool_hub/pipeline.py` | Parallelize enrichment (contributors + authors) |
| `tests/test_config.py` | Update `MAX_CONCURRENT_REQUESTS` assertion to 25 |

---

## Expected Speedup

| Phase | Before (serial) | After (25 concurrent) |
|-------|-----------------|----------------------|
| Awesome README fetch (~15 repos) | ~15s | ~2s |
| Awesome repo metadata (~100 repos) | ~100s | ~10s |
| Container tree scan (~30 repos) | ~30s | ~4s |
| Enrichment: contributors (~300 repos) | ~300s | ~30s |
| Enrichment: authors (~200 owners) | ~200s | ~20s |
| **Total non-search phases** | **~645s** | **~66s** |

Search queries (~120s) remain unchanged. Total pipeline: ~12min → ~3min.
