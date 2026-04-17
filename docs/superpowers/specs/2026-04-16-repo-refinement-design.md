# Repo Refinement — Code Smell & Readability Pass

## Goal

Eliminate code smells, dead code, magic numbers, naming violations, DRY issues, and stale docs without changing runtime behavior. All existing tests must continue to pass.

## Scope

19 items, Tier 1 (code smells) + Tier 2 (readability/DRY). No new test coverage for untested modules (deferred).

## Constraints

- No `*` (keyword-only separator) in function signatures.
- No new modules in production code.
- No changes to pipeline behavior or output.
- All existing tests must pass (test count may decrease if dead-code tests are removed).

---

## 1. Magic numbers → named constants (`config.py`)

Move scattered magic numbers into `config.py` as named constants:

| Current location | Magic value | New constant name |
|-----------------|-------------|-------------------|
| `frontmatter.py:152` | `120` | `MAX_FRONTMATTER_NAME_LENGTH` |
| `scorer.py:48` | `0.5, 0.3, 0.2` (relevance) | `RELEVANCE_TYPE_WEIGHT`, `RELEVANCE_DESC_WEIGHT`, `RELEVANCE_TOPIC_WEIGHT` |
| `scorer.py:57` | `0.5, 0.5` (maintenance) | `MAINTENANCE_LICENSE_WEIGHT`, `MAINTENANCE_CONTRIBUTOR_WEIGHT` |
| `content/repos.py:48` | `86400` | `SECONDS_PER_DAY` |
| `checkpoint.py:19` | `3600` | `SECONDS_PER_HOUR` |

Note: `POPULARITY_STAR_WEIGHT` and `POPULARITY_FORK_WEIGHT` already exist in config.py and are already imported by scorer.py — no action needed.

## 2. Dead code deletion

Remove code that is never called from any production path:

| Location | Dead code | Reason |
|----------|-----------|--------|
| `content/frontmatter.py:163` | `frontmatter_cache_path()` | Never imported or called anywhere |
| `content/fetcher.py:36` | `SharedCache.all_target_slugs()` | Never called; `fetch_all()` computes slugs inline |
| `filter.py:27` | `filter_repos()` | Never called from production code; only by tests. Delete function and its tests. |
| `github_client.py` | `search_repos()`, `build_search_url()` | Legacy search code; config comment line 58 says "new pipeline does NOT call search" |
| `config.py` | `MAX_PAGES_PER_QUERY`, `SEARCH_DELAY_SECONDS`, `SEARCH_PER_PAGE` | Only used by deleted `search_repos()` |
| `config.py:58-59` | Legacy comment | No longer relevant after search code deletion |
| `content/__init__.py` | Stale `__all__` re-exports | Only `ContentFetcher` and `SharedCache` are imported externally; trim `__all__` |

Also remove `test_github_client.py` tests that exercise the deleted search methods, and `test_filter.py::test_filter_repos_*` tests.

## 3. Import fix (`github_client.py`)

Move `from urllib.parse import quote` from inside `fetch_raw_file()` to the top-level import block.

## 4. Blocklist typo comment (`config.py`)

Add a comment above `BLOCKLISTED_KEYWORDS` explaining the typo variants (`dictatroship`, `dictattorshrip`) are deliberate fuzzy matches for common misspellings.

## 5. `EXCLUDED_PATH_FRAGMENTS` type (`config.py`)

Change from `tuple[str, ...]` to `frozenset[str]` for O(1) membership testing.

## 6. `setup_logging()` duplicate handler guard (`utils.py`)

If the `agent_tool_hub` logger already has handlers, skip adding new ones.

## 7. Naming violations

Rename variables that violate CLAUDE.md's ban on `data`, `result`, `info`:

| File | Current name | New name |
|------|-------------|----------|
| `checkpoint.py` save() param | `data` | `payload` |
| `checkpoint.py` load_partial() local | `data` | `cached` |
| `content/frontmatter.py:65` | `data` | `parsed_yaml` |
| `content/frontmatter.py:76` | `data` | `parsed_json` |
| `identifiers/plugin.py:70` | `data` | `manifest` |
| `cli.py:199` | `data` | `catalog_raw` |
| `content/repos.py:50` | `info` | `quarantine_record` |
| `seeds.py:82` | `result` | `ordered_slugs` |
| `pipeline.py:380` loop var | `result` | `outcome` |
| `pipeline.py:373` accumulator | `results` | `catalogs` |

Skip `item` — it's the domain term (`AgentExtensionItem`), not a vague name.

## 8. Keyword arg consistency

Convert positional calls to keyword calls where CLAUDE.md requires it:

- `pipeline.py:176`: `identifier(tree, repo, subpath)` → `identifier(tree=tree, repo=repo, subpath=subpath)`
- `scorer.py` callers: `_popularity(item, ...)` → `_popularity(item=item, ...)`
- Other internal calls where the first arg is passed positionally but could be keyword

## 9. Missing `encoding="utf-8"` in test I/O

Add `encoding="utf-8"` to:
- `tests/test_checkpoint.py:63` — `read_text()`
- `tests/test_checkpoint.py:77` — `read_text()`
- `tests/test_checkpoint.py:85` — `write_text()`

## 10. Test helper consolidation (`tests/conftest.py`)

Create `tests/conftest.py` with three factory functions:

- `make_repo(**overrides) -> RepoMetadata` — sensible defaults, keyword-override pattern
- `make_tree(paths: list[str]) -> list[dict]` — convert path strings to tree entries
- `make_item(**overrides) -> AgentExtensionItem` — calls `make_repo()` internally

Update all test files that define their own `_repo()`, `_tree()`, or `_make_item()`:
- `test_identifiers_skill.py` — remove `_repo()`, `_tree()`
- `test_identifiers_subagent.py` — remove `_repo()`, `_tree()`
- `test_identifiers_command.py` — remove `_repo()`, `_tree()`
- `test_identifiers_hook.py` — remove `_repo()`
- `test_identifiers_plugin.py` — remove `_repo()`, `_tree()`
- `test_identifiers_mcp_server.py` — remove `_repo()`
- `test_filter.py` — remove `_repo()`, `_item()`
- `test_dedup.py` — remove `_make_item()`
- `test_scorer.py` — remove `_make_item()`

## 11. README rewrite (`README.md`)

Rewrite to match the current CLI:

- `build <type>` / `build-all` / `stats <type>` subcommands
- `--enrich-descriptions`, `--output-dir`, `--cache-dir`, `--cache-ttl`, `--no-cache`, `--stats`, `-v` options
- Quick-start section with install + auth + first run
- Remove stale references to old monolithic CLI

Keep it short — CLAUDE.md already covers architecture and conventions.

## 12. `QUALITY_TIERS` mutability (`config.py`)

Change `QUALITY_TIERS: list[tuple[str, int]]` to `QUALITY_TIERS: tuple[tuple[str, int], ...]` for immutability, consistent with other config constants.

## 13. `# noqa: BLE001` → enable BLE rule + narrow exception (`pipeline.py:177`)

The `# noqa: BLE001` suppression is dead — `BLE` is not in the ruff `select` list. Enable `BLE` in `pyproject.toml` (see item 18), then enumerate the specific exceptions that can realistically occur (`ValueError`, `KeyError`, `TypeError`, `IndexError`) and remove the `# noqa` suppression.

## 14. Stale comment (`content/repos.py:109-112`)

Comment says `parse_repo_data` does not preserve `default_branch`. It already does — the field is present in `RepoMetadata`. Delete the stale comment.

## 15. Stale docstring cross-reference (`identifiers/base.py:13`)

Docstring references `pipeline.to_agent_item`. The actual function name is `_to_agent_item` (private). Fix the reference.

## 16. Naive `datetime.now()` (`utils.py:28`)

`datetime.now()` without `tz=` returns a naive datetime. The rest of the codebase uses `datetime.now(tz=UTC)`. Add the missing `tz=UTC` argument for consistency.

## 17. Missing `[build-system]` (`pyproject.toml`)

PEP 517 compliance requires a `[build-system]` table. Add:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.backends"
```

## 18. Ruff rule expansion (`pyproject.toml`)

Current `select` is `["E", "F", "I", "UP"]` — too narrow. Expand to:

```toml
select = ["E", "F", "I", "UP", "B", "C4", "SIM", "RUF", "BLE"]
```

- `B` — flake8-bugbear (common gotchas)
- `C4` — unnecessary comprehension/dict/list calls
- `SIM` — simplifiable code
- `RUF` — Ruff-specific rules
- `BLE` — blind exception catching (makes item 13 enforceable)

Fix any new violations that surface.

## 19. Immutable config models (`models.py`)

`RepoMetadata` and `CatalogOutput` are never mutated after construction. Add `model_config = ConfigDict(frozen=True)` to both. `AgentExtensionItem` is mutated in dedup, scorer, and frontmatter — leave it mutable.

---

## Out of scope (intentional)

- **`item` as loop variable**: Domain term, not vague.
- **Functions >30 lines**: Most are async orchestrators; splitting would hurt readability.
- **Click handler >3 args**: Forced by Click decorator pattern.
- **New test files for untested modules**: Separate effort.
- **Bare `dict` types (12 instances)**: Needs `TypedDict`, too invasive for a readability pass.
- **`Any` in checkpoint**: JSON data is genuinely `Any`.
- **Missing test docstrings**: CLAUDE.md only requires docstrings on public functions/classes.
- **Config section reorg**: Moving constants around changes nothing and risks merge conflicts.

---

## Verification

After all changes:

```bash
ruff check agent_tool_hub/ tests/         # all checks passed
python -m pytest -q                        # all tests pass (count may decrease due to dead-code test removal)
agent-tool-hub build-all --enrich-descriptions --stats  # catalogs unchanged
```
