# Repo-First Pipeline Redesign

## Goal

Restructure the pipeline from type-first to repo-first scanning. Each repo's tree is walked once with all identifiers, eliminating redundant traversals. Improve readability by renaming modules, simplifying the orchestration layer, and removing dead code.

## Problems Solved

1. **Redundant traversal**: A repo like `hesreallyhim/awesome-claude-code` appears under 5 types. Its tree is walked 5 times, each running only one identifier. Should walk once, run all 6 identifiers.
2. **Seed accuracy dependency**: The type under which a seed is listed limits which identifier runs. If a seed is miscategorized, extensions go undiscovered.
3. **Missing nested extensions**: A plugin directory may contain skills, agents, hooks, commands inside it. Current per-type scanning discovers them only if the repo is listed under each type.
4. **Hook identifier blind spot**: Only checks repo name/description/topics for "hook" keyword. Misses repos with `hooks/hooks.json` files that don't mention "hooks" in metadata.
5. **pipeline.py is 387 lines** mixing orchestration, identification dispatch, marketplace fetching, enrichment, and output. Hard to follow.
6. **Module names are unclear**: `content/`, `scorer.py`, `content/frontmatter.py` don't communicate intent.

## Constraints

- Seeds YAML keeps its per-type structure (no format change).
- All 6 existing identifiers (skill, subagent, command, plugin, hook, mcp_server) remain pure functions operating on in-memory trees — zero additional API calls.
- Existing tests must pass (updated for renamed modules).
- `build <type>` single-type CLI still works.

---

## 1. New Pipeline Flow

### Before (Type-first)

```
for each type:
    for each seed slug of this type:
        for each repo linked by this slug:
            run THIS TYPE's identifier only
    filter → dedup → score → output
```

### After (Repo-first)

```
1. Load seeds (per-type YAML, unchanged)
2. Shared fetch (README → links → metadata → trees)  [unchanged]
3. Full scan: for each (repo, tree, subpath) combo:
       run ALL 6 identifiers → produce items tagged by type
4. Validate: warn if any seed slug yielded 0 items for its declared type
5. Partition by type
6. Per-type postprocess: filter → dedup → enrich → score → output
```

**Key change**: Step 3 replaces the per-type identification loop. Every repo gets all identifiers regardless of which seed type it came from.

### Why full scan is efficient

Identifiers are pure in-memory functions — regex matching and keyword search on the already-fetched tree (a list of file path strings). Running 6 identifiers vs 1 adds microseconds per repo. All API calls happen in step 2 (shared fetch) which is already deduplicated. Zero additional API cost.

### Single-type build (`build skill`)

When `build <type>` is invoked, the shared fetch only fetches repos for that type's seeds. The full scan still runs all 6 identifiers on each fetched repo, but only the requested type's items proceed to postprocessing. Items for other types are discovered but discarded. This costs nothing (identifiers are microsecond operations) and keeps the code path simple.

---

## 2. Seed Type Propagation

Seeds remain per-type, but their role changes: **a seed declares "this repo/awesome-list is a good source for discovering extensions" — it does NOT limit which identifiers run.**

### How repos get their identifier set

Every repo fetched by the shared layer gets ALL 6 identifiers. The seeds determine which repos get fetched, not which identifiers run.

### Link subpath handling

Awesome README links can include subpaths: `github.com/owner/repo/tree/main/packages/server-a`. The `subpath` is passed to each identifier, which restricts its search to that subdirectory. This is already implemented in the existing `within_subpath()` helper.

### `identified_from` field

Each item records which seed slug led to its discovery. For direct seeds: `"direct"`. For awesome links: the awesome slug that contained the link. When a repo is linked by multiple seeds, the first-seen slug wins.

---

## 3. Module Restructuring

### Renames

| Before | After | Rationale |
|--------|-------|-----------|
| `content/awesome.py` | `content/fetch_readmes.py` | Describes what it does |
| `content/repos.py` | `content/fetch_repos.py` | Consistent naming |
| `content/trees.py` | `content/fetch_trees.py` | Consistent naming |
| `content/fetcher.py` | `content/orchestrate.py` | It orchestrates the fetch sub-steps |
| `content/frontmatter.py` | `content/enrich.py` | "Frontmatter" is an implementation detail; "enrich" describes intent |
| `scorer.py` | `score.py` | Simpler |

### New module: `identify.py`

Extracted from `pipeline.py`. Single responsibility: given a repo's tree, run all identifiers and return items.

```python
# identify.py

def identify_repo(
    repo: RepoMetadata,
    tree: list[dict],
    subpath: str | None,
    identified_from: str,
    marketplace_contents: dict[str, str] | None,
) -> list[AgentExtensionItem]:
    """Run all 6 identifiers on one repo, return all discovered items."""

def identify_all(
    shared: SharedCache,
    marketplace_cache: dict[str, dict[str, str]],
) -> list[AgentExtensionItem]:
    """Build deduplicated (repo, subpath) pairs, run identify_repo on each.

    A repo may be linked by multiple seeds with different subpaths.
    Each unique (repo, subpath) combo gets one identify_repo call.
    The identified_from field records the first seed that linked to it.
    """
```

### `pipeline.py` slimmed to ~80 lines

Only orchestration logic:

```python
async def build_types(...):
    seeds = load_seeds(path=seeds_path)
    shared = await fetch_all(seeds=seeds, types=types, ...)
    marketplace_cache = await fetch_marketplaces(shared=shared, ...)

    all_items = identify_all(shared=shared, marketplace_cache=marketplace_cache)
    validate_seed_coverage(seeds=seeds, items=all_items, types=types)

    catalogs = {}
    for item_type in types:
        type_items = [i for i in all_items if i.item_type == item_type]
        type_items = filter_items(type_items)
        type_items = deduplicate(type_items)
        if enrich_descriptions:
            type_items = await enrich_item_descriptions(type_items, ...)
        type_items = await enrich_metadata(type_items, ...)
        type_items = score_items(type_items)
        type_items.sort(key=lambda i: i.quality_score, reverse=True)
        write_catalog(item_type=item_type, items=type_items, output_dir=output_dir)
        catalogs[item_type] = type_items
    return catalogs
```

Readable top-to-bottom: load → fetch → identify → validate → per-type postprocess.

---

## 4. Hook Identifier Enhancement

### Current behavior

Repo-level keyword detection only. Checks if "hook" or "hooks" appears in repo `name`, `description`, or `topics`. Emits one repo-level item if matched.

### New behavior

Add tree-based path scanning:

```python
HOOK_MANIFEST_RE = r"^(?:.+/)?hooks?/hooks\.json$"
```

Detection logic:
1. Scan tree for paths matching `hooks/hooks.json` (case-insensitive)
2. Each match produces one item, with `path_in_repo` pointing to the parent `hooks/` directory
3. Keep keyword detection as fallback for repos that have hook-related content but no standard file structure
4. Deduplicate: if both keyword and path detection fire for the same repo, path-based items take precedence (more specific)

This discovers hooks nested inside plugin directories (e.g., `plugins/my-plugin/hooks/hooks.json`).

---

## 5. Validation: Seed Coverage Check

After full scan, check that each seed slug produced items for its declared type:

```python
def validate_seed_coverage(
    seeds: Seeds,
    items: list[AgentExtensionItem],
    types: list[AgentExtensionType],
) -> None:
```

For each `(type, slug)` pair in seeds:
- Count items where `identified_from == slug` and `item_type == type`
- Also count items where the item's `repo_full_name` matches a repo linked by that slug's README
- If count is 0: `logger.warning(f"seed [{type}] {slug} yielded 0 items")`

Build continues regardless — validation is advisory.

---

## 6. Code Smell Fixes (merged from prior spec)

### 6a. Dead code deletion

| Location | Dead code | Reason |
|----------|-----------|--------|
| `content/orchestrate.py` (was `fetcher.py`) | `SharedCache.all_target_slugs()` | Never called; `fetch_all()` computes inline |
| `filter.py` | `filter_repos()` | Never called from production code |
| `github_client.py` | `search_repos()`, `build_search_url()` | Legacy search; pipeline doesn't use |
| `config.py` | `MAX_PAGES_PER_QUERY`, `SEARCH_DELAY_SECONDS`, `SEARCH_PER_PAGE` | Only used by deleted search code |

Also remove tests that exercise deleted code.

### 6b. Magic numbers → constants

| Current location | Value | New constant |
|-----------------|-------|-------------|
| `content/enrich.py` (was `frontmatter.py`) | `120` | `MAX_FRONTMATTER_NAME_LENGTH` |
| `score.py` | `0.5, 0.3, 0.2` | `RELEVANCE_TYPE_WEIGHT`, `RELEVANCE_DESC_WEIGHT`, `RELEVANCE_TOPIC_WEIGHT` |
| `score.py` | `0.5, 0.5` | `MAINTENANCE_LICENSE_WEIGHT`, `MAINTENANCE_CONTRIBUTOR_WEIGHT` |

### 6c. Naming violations

Rename vague names (`data`, `result`, `info`) in all modified files per CLAUDE.md conventions.

### 6d. `EXCLUDED_PATH_FRAGMENTS` type

Change from `tuple[str, ...]` to `frozenset[str]` for O(1) membership testing.

### 6e. Stale references

Fix docstring cross-reference in `identifiers/base.py` (`pipeline.to_agent_item` → correct location).

---

## 7. File Change Summary

### New files
- `agent_tool_hub/identify.py` — repo-level identification orchestration

### Renamed files
- `content/awesome.py` → `content/fetch_readmes.py`
- `content/repos.py` → `content/fetch_repos.py`
- `content/trees.py` → `content/fetch_trees.py`
- `content/fetcher.py` → `content/orchestrate.py`
- `content/frontmatter.py` → `content/enrich.py`
- `scorer.py` → `score.py`

### Major edits
- `pipeline.py` — rewrite orchestration: repo-first scan + type-partitioned postprocess
- `identify.py` — new: `identify_repo()`, `identify_all()`, `validate_seed_coverage()`
- `identifiers/hook.py` — add tree-based path scanning
- `seeds.py` — no functional change (seeds format unchanged)
- `config.py` — add new constants, delete dead constants, add `HOOK_MANIFEST_RE`
- `filter.py` — delete `filter_repos()`
- `github_client.py` — delete `search_repos()`, `build_search_url()`

### Deleted code
- `SharedCache.all_target_slugs()`
- `filter_repos()`
- `search_repos()`, `build_search_url()`
- `MAX_PAGES_PER_QUERY`, `SEARCH_DELAY_SECONDS`, `SEARCH_PER_PAGE`
- Tests for deleted functions

### Unchanged
- `identifiers/skill.py`, `subagent.py`, `command.py`, `plugin.py`, `mcp_server.py` — pure functions, no changes needed
- `dedup.py` — unchanged
- `models.py` — unchanged
- `checkpoint.py` — unchanged
- `cli.py` — update imports for renames

---

## Verification

After all changes:

```bash
ruff check agent_tool_hub/ tests/
python -m pytest -q
agent-tool-hub build-all --enrich-descriptions --stats
```

Expected: same catalog output, fewer redundant tree walks visible in logs.

New log output for validation:
```
WARNING seed [skill] some/dead-repo yielded 0 items
```
