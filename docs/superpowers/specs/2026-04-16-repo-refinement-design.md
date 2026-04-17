# Repo Refinement — Code Smell & Readability Pass

## Goal

Eliminate code smells, magic numbers, DRY violations, and stale docs across the codebase without changing any runtime behavior. All existing tests must continue to pass with zero changes to assertions.

## Scope

7 items, Tier 1 (code smells) + Tier 2 (readability/DRY). No new test coverage for untested modules (deferred).

## Constraints

- No `*` (keyword-only separator) in function signatures.
- No new modules in production code.
- No changes to pipeline behavior or output.
- All 97 existing tests must pass unchanged.

---

## 1. Magic numbers → named constants (`config.py`)

Move scattered magic numbers into `config.py` as named constants:

| Current location | Magic value | New constant name |
|-----------------|-------------|-------------------|
| `frontmatter.py:152` | `120` | `MAX_FRONTMATTER_NAME_LENGTH` |
| `scorer.py` | `0.6, 0.4` (popularity) | `POPULARITY_STAR_WEIGHT`, `POPULARITY_FORK_WEIGHT` (already exist — verify usage) |
| `scorer.py` | `0.5, 0.3, 0.2` (relevance sub-weights) | `RELEVANCE_TYPE_WEIGHT`, `RELEVANCE_DESC_WEIGHT`, `RELEVANCE_TOPIC_WEIGHT` |
| `scorer.py` | `0.5, 0.5` (maintenance sub-weights) | `MAINTENANCE_LICENSE_WEIGHT`, `MAINTENANCE_CONTRIBUTOR_WEIGHT` |
| `content/repos.py:48` | `86400` | `SECONDS_PER_DAY` |

Note: `POPULARITY_STAR_WEIGHT` (0.6) and `POPULARITY_FORK_WEIGHT` (0.4) already exist in config.py — just confirm scorer.py imports them instead of hardcoding.

## 2. Import fix (`github_client.py`)

Move `from urllib.parse import quote` from inside `fetch_raw_file()` to the top-level import block.

## 3. Blocklist typo comment (`config.py`)

Add a comment above `BLOCKLISTED_KEYWORDS` explaining the intentional typo variants (`dictatroship`, `dictattorshrip`) are deliberate fuzzy matches for common misspellings.

## 4. `EXCLUDED_PATH_FRAGMENTS` type (`config.py`)

Change from `tuple[str, ...]` to `frozenset[str]` for O(1) membership testing. Update the type annotation in filter.py's `_is_test_fixture_path` accordingly (the `any(...in...)` pattern works the same with frozenset, no logic change needed).

## 5. `setup_logging()` duplicate handler guard (`utils.py`)

Add a check at the top of `setup_logging()`: if the root logger already has handlers, skip adding new ones. This prevents handler duplication when the function is called multiple times (e.g. in tests or re-entry scenarios).

## 6. Test helper consolidation (`tests/conftest.py`)

Create `tests/conftest.py` with three factory functions:

- `make_repo(**overrides) -> RepoMetadata` — sensible defaults, keyword-override pattern
- `make_tree(paths: list[str]) -> list[dict]` — convert path strings to `{"path": p, "type": "blob"}` dicts
- `make_item(**overrides) -> AgentExtensionItem` — calls `make_repo()` internally for defaults

Then update every test file that defines its own `_repo()`, `_tree()`, or `_make_item()` to import from conftest instead:
- `test_identifiers_skill.py` — remove `_repo()`, `_tree()`
- `test_identifiers_subagent.py` — remove `_repo()`, `_tree()`
- `test_identifiers_command.py` — remove `_repo()`, `_tree()`
- `test_identifiers_hook.py` — remove `_repo()`
- `test_identifiers_plugin.py` — remove `_repo()`, `_tree()`
- `test_filter.py` — remove `_repo()`, `_item()`
- `test_dedup.py` — remove `_make_item()`
- `test_scorer.py` — remove `_make_item()`

Factory functions are plain functions (not pytest fixtures) so callers can pass overrides. They live in conftest.py for auto-discovery.

## 7. README rewrite (`README.md`)

Rewrite to match the current CLI:

- `build <type>` / `build-all` / `stats <type>` subcommands
- `--enrich-descriptions`, `--output-dir`, `--cache-dir`, `--cache-ttl`, `--no-cache`, `--stats`, `-v` options
- Quick-start section with install + auth + first run
- Remove stale references to old monolithic `agent-tool-hub` invocation and `--output` flag

Keep it short — CLAUDE.md already covers architecture and conventions.

---

## Verification

After all changes:

```bash
python -m pytest -q          # 97 tests pass
ruff check agent_tool_hub/ tests/  # all checks passed
agent-tool-hub build-all --enrich-descriptions --stats  # catalogs unchanged
```
