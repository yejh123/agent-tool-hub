# Pipeline Crash Recovery Spec

## Goal

Prevent data loss on pipeline crashes by saving partial results incrementally after each batch, and resume from the last successful batch on restart.

## Problem

Currently, each pipeline phase (search, awesome, extra, tree, enrich) checkpoints only after the entire phase completes. If the process is killed mid-phase — by rate limit sleep interruption, Ctrl+C, OOM, or any unhandled exception — all fetched data in that phase is lost and must be re-fetched from scratch.

With 724 awesome repos and aggressive concurrency, a rate-limit-triggered crash after fetching 700 repos loses all 700.

## Design

### 1. Key-Based Resume (Not Index-Based)

The naive approach — "skip the first N coroutines" — breaks when input ordering is non-deterministic. `extra_full_names` in `discover_from_awesome` is a `set[str]`; iteration order changes across Python restarts due to hash randomization. Skipping by index would skip wrong items.

**Fix:** Use key-based resume. Each call site provides a list of keys alongside its coroutines. Partial checkpoints store `{key: result}` dicts. On resume, only coroutines whose key is not in the partial checkpoint are created.

The caller is responsible for creating only the needed coroutines. `gather_batched` / `gather_ordered_batched` never skip coroutines — they process everything given to them, and the caller filters based on what's already been fetched.

**Example:**

```python
# In discover_from_awesome, stage 2:
already_fetched = checkpoint.load_partial("02b_awesome_repos")  # {full_name: repo_dict}
names_to_fetch = [n for n in sorted(extra_full_names) if n not in already_fetched]
repo_coros = [gh.fetch_repo(name, client=client) for name in names_to_fetch]
new_results = await gather_batched(repo_coros)

# Merge: previously fetched + newly fetched
all_results = list(already_fetched.values()) + [r for r in new_results if r is not None]
```

**Ordering stabilization:** All sets must be converted to `sorted()` lists before creating coroutines. This ensures deterministic key-to-coroutine mapping.

### 2. Atomic Checkpoint Writes

`Path.write_text()` truncates then writes. A crash between truncation and write completion corrupts the file — defeating crash recovery.

**Fix:** Write-then-rename pattern:

```python
def _atomic_write(self, path: Path, data: str) -> None:
    """Write data atomically via tmp file + rename."""
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(data)
    tmp_path.rename(path)  # atomic on POSIX
```

All checkpoint writes (`save`, `save_partial`, `_update_metadata`) use this method. On startup, if a `.tmp` file exists without its corresponding `.json`, the `.tmp` file is stale (incomplete write) and is deleted.

### 3. Incremental Checkpoint Methods

Add to `PipelineCheckpoint`:

- `save_partial(phase, key, result)` — Loads existing partial data, adds `{key: result}`, atomically writes back. Called after each individual fetch completes (via a callback).
- `load_partial(phase)` — Returns the `{key: result}` dict from a previous interrupted run. Returns empty dict if no partial data exists.

Partial vs. complete distinction in metadata: partial phases have `"complete": false`, finished phases have `"complete": true`.

`is_fresh()` only returns `True` for complete phases.

### 4. `gather_batched()` with Checkpoint Callback

Rather than making `gather_batched` checkpoint-aware (which creates a circular import concern), use a callback approach:

```python
async def gather_batched(
    coros: list[Coroutine[Any, Any, Any]],
    batch_size: int = 25,
    on_result: Callable[[int, Any], None] | None = None,
) -> list[Any]:
```

After each successful result, `on_result(index, result)` is called. The caller provides a callback that saves to the checkpoint. This keeps `gather_batched` decoupled from `PipelineCheckpoint`.

For batch-level efficiency, call `on_result` once per batch with all results rather than per-item.

Actually, since the caller already filters which coroutines to create (key-based resume), `gather_batched` doesn't need to change at all. The caller handles persistence:

```python
# Caller pattern:
partial = checkpoint.load_partial("02b_awesome_repos")
names_to_fetch = [n for n in sorted(extra_full_names) if n not in partial]
coros = [gh.fetch_repo(n, client=client) for n in names_to_fetch]

for batch_start in range(0, len(coros), BATCH_SIZE):
    batch = coros[batch_start:batch_start + BATCH_SIZE]
    results = await asyncio.gather(*batch, return_exceptions=True)
    batch_names = names_to_fetch[batch_start:batch_start + BATCH_SIZE]
    for name, result in zip(batch_names, results):
        if not isinstance(result, Exception) and result is not None:
            partial[name] = result
    checkpoint.save_partial("02b_awesome_repos", partial)

checkpoint.save("02b_awesome_repos", list(partial.values()))
```

This means `gather_batched` stays unchanged. The batching-with-checkpointing logic lives in each call site (or in a thin wrapper per function). This avoids all coupling issues.

### 5. Handling Ordered Results (Enrichment, Tree Scan)

For `scan_container_repos` and `_enrich_items`, results must stay ordered for `zip`. Use key-based partial checkpoints:

- **Tree scan:** Key = `repo["full_name"]`. Partial checkpoint = `{full_name: tree_or_null}`. On resume, skip repos whose key is in partial. After processing, merge in order: `[partial.get(r["full_name"]) for r in container_repos]` fills in cached results, remaining are fetched.

- **Enrichment contributors:** Key = `full_name`. Partial checkpoint = `{full_name: count}`.

- **Enrichment authors:** Key = `owner`. Partial checkpoint = `{owner: followers_count}`.

**Exception handling for serialization:** Exceptions cannot be serialized to JSON. When saving partial results for ordered phases, failed fetches are stored as `null` in the checkpoint. On reload, `null` is treated as a failed fetch (same as if the API returned an error). This avoids the bug where `default=str` turns exceptions into strings that later bypass `isinstance(result, Exception)` checks.

### 6. Pipeline Sub-Phases

Split coarse phases into sub-phases so each independently checkpoints:

| Current Phase | New Sub-Phases |
|---|---|
| `02_awesome_repos` | `02a_awesome_readmes` (README fetch) + `02b_awesome_repos` (repo metadata fetch) |
| `06_enriched_items` | `06a_contributor_counts` + `06b_author_profiles` + final `06_enriched_items` assembly |

The parent phase (`02_awesome_repos`, `06_enriched_items`) is marked complete only after all sub-phases finish. `is_fresh()` on the parent skips the entire block.

### 7. Discovery and Pipeline Changes

`discover_from_awesome`, `discover_extra_repos`, `scan_container_repos`, and `_enrich_items` gain a `checkpoint` parameter. Each function:
1. Loads partial results via `checkpoint.load_partial(sub_phase)`.
2. Filters inputs to skip already-fetched keys.
3. Sorts set-derived inputs for deterministic ordering.
4. Fetches remaining items in batches, saving partial results after each batch.
5. Marks the sub-phase complete after all items are fetched.

`run_pipeline` passes `checkpoint` to all discovery and enrichment functions.

## Files Changed

| File | Changes |
|------|---------|
| `agent_tool_hub/checkpoint.py` | Add `save_partial()`, `load_partial()`, `_atomic_write()`, update metadata for `complete` flag |
| `agent_tool_hub/discovery.py` | Add `checkpoint` param; key-based resume + batch-level checkpointing in `discover_from_awesome`, `discover_extra_repos`, `scan_container_repos` |
| `agent_tool_hub/pipeline.py` | Add `checkpoint` param to `_enrich_items`; pass checkpoint to all discovery/enrichment calls |
| `tests/test_checkpoint.py` | Tests for `save_partial`, `load_partial`, `_atomic_write`, complete vs partial distinction |

## What Does Not Change

- `gather_batched()` in `utils.py` — stays as-is. Batching with checkpointing is handled by callers.
- `gather_ordered_batched()` — not needed. Callers handle ordered results directly.
- `discover_repos()` — search queries are serial with 2s delays; per-phase checkpointing is sufficient.
- CLI interface — no new flags needed.
