# Agent Tool Hub — Refinement Spec

## Goal

Improve code quality, observability, and resilience of the existing agent-tool-hub pipeline without changing its external behavior (same JSON output, same CLI interface).

## Scope

8 areas of improvement applied to the existing `agent_tool_hub/` package.

---

## 1. Centralized Logger (`utils.py`)

Create `agent_tool_hub/utils.py` with a `get_logger(name: str)` factory function.

```python
def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
```

All modules switch from `logging.getLogger(__name__)` to `from agent_tool_hub.utils import get_logger`. Modules that currently lack logging (`dedup.py`, `scorer.py`) get a logger added.

Purpose: single import pattern, easy to extend later (e.g., structured logging) without touching every module.

---

## 2. Dead Code Removal

| What | Where | Action |
|------|-------|--------|
| `owner_type` field | `github_client.py:parse_repo_data()` | Remove from return dict |
| `has_wiki`, `open_issues_count` | `tests/test_github_client.py` | Remove from test raw dicts |
| In-function `resolve_token` import | `pipeline.py:run_pipeline()` | Move to module-level import |

---

## 3. Vague Name Renames

| Current | Renamed To | File |
|---------|-----------|------|
| `result` (dedup accumulator) | `deduplicated_items` | `dedup.py` |
| `result` (readme parsing) | `repo_full_names` | `discovery.py` |
| `result` (extra repos loader) | `repo_names` | `discovery.py` |
| `lambda x:` | `lambda item:` | `dedup.py`, `pipeline.py` |
| `data` in `search_repos` | `search_json` | `github_client.py` |
| `data` in `fetch_user` | `user_json` | `github_client.py` |

---

## 4. Fix `**overrides` in Tests

Replace `_make_item(**overrides)` in `tests/test_scorer.py` with explicit keyword parameters matching the pattern already used in `tests/test_dedup.py`:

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
```

---

## 5. Comments on Complex Code

Add `# WHY` comments to these sections:

- **`_check_rate_limit()`**: Explain search API pool (30/min) vs core API pool (5000/hr), and the `+ 1` second guard buffer.
- **`fetch_contributors_count()`**: Explain the `per_page=1` + Link header pagination trick (GitHub returns total count in the `last` page link).
- **`extract_items_from_tree()`**: Explain why skills dedup at directory level — `SKILL.md` is a marker file; the directory (which may contain many files) is the atomic item.
- **`_repo_to_item()` type detection**: Explain priority order — MCP_SERVER checked first because "agent" substring would otherwise match MCP repos.
- **`scorer.py` magic numbers**: Inline comments for `200` (full description), `5` (rich topic count), `20` (contributor saturation), `10000` (follower saturation), `RECENCY_DECAY` (50% score at ~139 days).

---

## 6. Error Handling

### 6a. Consistency fixes

- `fetch_readme()`: Add `logger.warning` on `httpx.HTTPError` (currently silent, all other handlers log).
- `load_extra_repos()`: Catch `OSError` instead of just `FileNotFoundError`.
- `_write_catalog()`: Wrap `write_text()` in `try/except OSError` with clear message.
- `_recency()`: Add `logger.debug` when `ValueError`/`TypeError` is caught on timestamp parsing.

### 6b. Retry on transient failures

Add a single retry with 2-second delay to `GitHubClient.get()` on `httpx.TimeoutException` and `httpx.ConnectError`. Only these two exception types — they are transient network issues. All other errors remain fail-fast.

---

## 7. Pipeline Checkpointing (Full Per-Phase)

### New file: `agent_tool_hub/checkpoint.py`

Cache directory: `.cache/` (relative to working directory).

Checkpoint files:

```
.cache/
├── 01_search_repos.json       # raw repo dicts after search
├── 02_awesome_repos.json      # repos discovered from awesome READMEs
├── 03_all_repos.json          # all repos including extra-repos.txt
├── 04_tree_items.json         # in-repo ToolItems from tree scanning
├── 05_deduped_items.json      # after dedup
├── 06_enriched_items.json     # after enrichment (contributors + followers)
└── metadata.json              # timestamp, config hash for freshness
```

### API

```python
class PipelineCheckpoint:
    def __init__(self, cache_dir: Path, ttl_hours: int = 24):
        ...

    def is_fresh(self, phase: str) -> bool:
        """Check if a checkpoint exists and is within TTL."""

    def load(self, phase: str) -> Any:
        """Load cached data for a phase."""

    def save(self, phase: str, data: Any) -> None:
        """Save data for a phase with timestamp."""

    def clear(self) -> None:
        """Remove all cached data."""
```

### Pipeline integration

Each phase in `run_pipeline()` follows this pattern:

```python
if checkpoint.is_fresh("01_search_repos"):
    repos = checkpoint.load("01_search_repos")
else:
    repos = await discover_repos(gh, client=client)
    checkpoint.save("01_search_repos", repos)
```

### Freshness

`metadata.json` stores:
- Timestamp per phase
- Hash of `CORE_QUERIES + EXTENDED_QUERIES` — if queries change, search cache is invalidated
- Hash of `extra-repos.txt` content — if community repos change, that cache is invalidated

### CLI flags

- `--no-cache`: Force full re-run, ignore all checkpoints
- `--cache-ttl HOURS`: Override default 24h TTL (default: 24)

### Crash recovery

If the pipeline crashes mid-enrichment, phases 01-05 are already cached. Re-running resumes from the enrichment phase automatically.

### `.gitignore`

Add `.cache/` to `.gitignore`.

---

## 8. tqdm Progress Bars

### New dependency

Add `tqdm>=4.66` to `pyproject.toml` dependencies.

### Progress bars by phase

| Phase | Bar Label | Total | Location |
|-------|-----------|-------|----------|
| Search queries | `Searching GitHub` | number of queries | `discovery.py:discover_repos()` |
| Awesome repo parsing | `Parsing awesome repos` | count of awesome repos | `discovery.py:discover_from_awesome()` |
| Fetching extra repos | `Fetching extra repos` | count of extra names | `discovery.py:discover_extra_repos()` |
| Tree scanning | `Scanning containers` | count of container repos | `discovery.py:scan_container_repos()` |
| Enriching repos | `Enriching repos` | count of unique repos | `pipeline.py:_enrich_items()` |
| Enriching authors | `Enriching authors` | count of unique owners | `pipeline.py:_enrich_items()` |

### Verbose mode interaction

When `--verbose` is active (`logging.DEBUG`), disable tqdm (`disable=True`) so log lines don't collide with progress bars. Pass a `verbose: bool` parameter down to discovery and pipeline functions (or use a module-level flag).

---

## 9. Additional Debug Logging

Add `logger.debug()` calls for `--verbose` mode:
- Search: log each query and result count per page
- Awesome: log each awesome repo being parsed and link count
- Tree scan: log each container repo and item count found
- Enrichment: log each repo/author being enriched
- Dedup: log within-repo and cross-repo dedup counts separately
- Scorer: log min/max/mean quality scores after scoring

These are all `DEBUG` level — invisible in normal mode, visible with `-v`.

---

## Files Changed

| File | Changes |
|------|---------|
| `agent_tool_hub/utils.py` | **New** — `get_logger()` |
| `agent_tool_hub/checkpoint.py` | **New** — `PipelineCheckpoint` |
| `agent_tool_hub/github_client.py` | Dead code removal, renames, retry logic, comments, logger consistency |
| `agent_tool_hub/discovery.py` | Renames, comments, tqdm bars, debug logging |
| `agent_tool_hub/dedup.py` | Renames, add logger, debug logging |
| `agent_tool_hub/scorer.py` | Comments on magic numbers, add logger, debug logging |
| `agent_tool_hub/pipeline.py` | Move import, error handling, tqdm bars, checkpoint integration, debug logging |
| `agent_tool_hub/__main__.py` | Add `--no-cache`, `--cache-ttl` flags, pass verbose/disable_tqdm |
| `pyproject.toml` | Add `tqdm>=4.66` dependency |
| `.gitignore` | Add `.cache/` |
| `tests/test_scorer.py` | Replace `**overrides` with explicit params |
| `tests/test_github_client.py` | Remove dead test data |
| `tests/test_checkpoint.py` | **New** — tests for checkpoint |
