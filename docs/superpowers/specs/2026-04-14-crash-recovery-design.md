# Pipeline Crash Recovery Spec

## Goal

Prevent data loss on pipeline crashes by saving partial results incrementally after each batch, and resume from the last successful batch on restart.

## Problem

Currently, each pipeline phase (search, awesome, extra, tree, enrich) checkpoints only after the entire phase completes. If the process is killed mid-phase — by rate limit sleep interruption, Ctrl+C, OOM, or any unhandled exception — all fetched data in that phase is lost and must be re-fetched from scratch.

With 724 awesome repos and aggressive concurrency, a rate-limit-triggered crash after fetching 700 repos loses all 700.

## Design

### 1. Incremental Checkpoint Methods

Add two methods to `PipelineCheckpoint`:

- `save_partial(phase, results)` — Overwrites the partial checkpoint file with the current accumulated results. Called after each batch.
- `load_partial(phase)` — Loads partial results saved from a previous interrupted run. Returns empty list if no partial data exists.

Partial checkpoints use the same `{phase}.json` file as complete checkpoints but are distinguished in metadata: partial phases have `"complete": false`, finished phases have `"complete": true`.

`is_fresh()` only returns `True` for complete phases. Partial phases return `False`, triggering re-entry into the phase — but with partial data available for resumption.

### 2. `gather_batched()` Becomes Resumable

New signature:

```python
async def gather_batched(
    coros: list[Coroutine[Any, Any, Any]],
    batch_size: int = 25,
    checkpoint: PipelineCheckpoint | None = None,
    phase: str = "",
) -> list[Any]:
```

Behavior:
1. If `checkpoint` and `phase` provided, load any partial results via `checkpoint.load_partial(phase)`.
2. Skip the first `len(partial_results)` coroutines (they're already done).
3. Cancel skipped coroutines to avoid resource warnings.
4. Process remaining coroutines in batches of `batch_size`.
5. After each batch, append successful results to the accumulated list and call `checkpoint.save_partial(phase, accumulated)`.
6. When all batches complete, call `checkpoint.save(phase, accumulated)` to mark the phase as complete.
7. Return the full accumulated results.

Without checkpoint params, behavior is unchanged (no persistence).

### 3. Pipeline Sub-Phases

Split coarse phases into sub-phases so each independently checkpoints:

| Current Phase | New Sub-Phases |
|---|---|
| `02_awesome_repos` | `02a_awesome_readmes` (README fetch) + `02b_awesome_repos` (repo metadata fetch) |
| `06_enriched_items` | `06a_contributor_counts` + `06b_author_profiles` + final `06_enriched_items` assembly |

The parent phase (`02_awesome_repos`, `06_enriched_items`) is marked complete only after all sub-phases finish. `is_fresh()` on the parent skips the entire block.

### 4. Ordered Gather with Incremental Save

For `scan_container_repos` and `_enrich_items`, which use `asyncio.gather` directly (need ordered results for `zip`), add a helper:

```python
async def gather_ordered_batched(
    coros: list[Coroutine[Any, Any, Any]],
    batch_size: int = 25,
    checkpoint: PipelineCheckpoint | None = None,
    phase: str = "",
) -> list[Any]:
```

Same as `gather_batched` but preserves order and keeps exceptions/None in the result list (doesn't filter). This allows `zip(inputs, results, strict=True)` to work correctly after recovery.

### 5. Discovery Function Changes

`discover_from_awesome`, `discover_extra_repos`, and `scan_container_repos` gain a `checkpoint` parameter. They pass it through to `gather_batched` / `gather_ordered_batched` with appropriate sub-phase names.

`_enrich_items` gains a `checkpoint` parameter and uses `gather_ordered_batched` for both contributor counts and author profiles.

### 6. Pipeline Orchestrator Changes

`run_pipeline` passes `checkpoint` to all discovery and enrichment functions. The checkpoint block structure changes from:

```python
if checkpoint.is_fresh("02_awesome_repos"):
    awesome_repos = checkpoint.load("02_awesome_repos")
else:
    awesome_repos = await discover_from_awesome(gh, repos, client=client)
    checkpoint.save("02_awesome_repos", awesome_repos)
```

To:

```python
if checkpoint.is_fresh("02_awesome_repos"):
    awesome_repos = checkpoint.load("02_awesome_repos")
else:
    awesome_repos = await discover_from_awesome(
        gh, repos, client=client, checkpoint=checkpoint
    )
    # discover_from_awesome saves sub-phases internally;
    # mark parent phase complete
    checkpoint.save("02_awesome_repos", awesome_repos)
```

## Files Changed

| File | Changes |
|------|---------|
| `agent_tool_hub/checkpoint.py` | Add `save_partial()`, `load_partial()`, update `_update_metadata` for `complete` flag |
| `agent_tool_hub/utils.py` | Make `gather_batched()` resumable, add `gather_ordered_batched()` |
| `agent_tool_hub/discovery.py` | Add `checkpoint` param to `discover_from_awesome`, `discover_extra_repos`, `scan_container_repos` |
| `agent_tool_hub/pipeline.py` | Add `checkpoint` param to `_enrich_items`, pass checkpoint to all discovery/enrichment calls |
| `tests/test_checkpoint.py` | Tests for `save_partial`, `load_partial`, complete vs partial distinction |

## What Does Not Change

- `discover_repos()` — search queries are serial with 2s delays; checkpointing is already per-phase and the phase is short enough that loss is acceptable.
- `PipelineCheckpoint.save()` and `load()` — existing behavior unchanged. `save()` now additionally sets `"complete": true` in metadata.
- CLI interface — no new flags needed.
