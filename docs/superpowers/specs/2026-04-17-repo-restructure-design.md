# Repo Structure Refactor — Design

**Date:** 2026-04-17
**Scope:** Structural restructure of `agent_tool_hub/` package with light cleanup and targeted renames. No behavior changes.

## Motivation

The current layout has three problems:

1. **Pipeline narrative is invisible.** A newcomer browsing `agent_tool_hub/` sees a flat list (`cli.py`, `config.py`, `content/`, `dedup.py`, `errors.py`, `filter.py`, `github_client.py`, `identifiers/`, `identify.py`, `models.py`, `pipeline.py`, `score.py`, `seeds.py`, `utils.py`, `validate.py`) that doesn't reveal the fetch → identify → enrich → score flow.
2. **Files mix responsibilities.**
   - `pipeline.py` (296 lines) is orchestration plus inline implementations of `enrich_repo_metadata`, `enrich_readme_descriptions`, `_fetch_marketplaces`, and `_write_catalog`.
   - `content/enrich.py` lives under `content/` (the fetch layer) but is a post-identify per-item enrichment stage.
   - `content/enrich.py` also bundles two unrelated concerns: frontmatter parsing and README-first-paragraph extraction.
3. **Boundaries unclear.** `SharedCache` — the handoff object between fetch and identify — is hidden inside `content/orchestrate.py`. Unclear where generic utilities end and domain logic begins (`utils.py` is misleadingly named; it contains only logging).

## Goals

- Make the pipeline phase order visible in the directory layout.
- Each file has one responsibility. `pipeline.py` is orchestration only.
- Generic utilities live in a `utils/` package with a clear rule: **zero imports from `agent_tool_hub.*`**.
- Preserve behavior. Tests update only for import paths, field renames, function renames, and file renames — all mechanical find-and-replace. See "Impact on Tests."

### Public API definition

"Public API" in this spec means the **stable module-qualified import paths** consumers depend on (e.g., `from agent_tool_hub.pipeline import build_catalogs`, `from agent_tool_hub.models import AgentExtensionItem`). The top-level `agent_tool_hub/__init__.py` is intentionally thin and does not re-export; consumers import from leaf modules directly. Preserving behavior means preserving these import paths (after the documented renames).

## Non-goals

- No `Pipeline` class. The orchestrator stays as two plain functions (`build_catalogs`, `_build_catalog_for_type`). See "Orchestration shape" below.
- No `Stage` interface / registry abstraction. Stages are heterogeneous (some return values, some mutate in place, some have side effects only); forcing a uniform shape requires a bag-of-state context object that becomes a god-object.
- No `batch_gather` utility extraction for the repeated async-batching pattern. Deferred as a focused follow-up.
- No loop-variable rename sweep (`data`, `result`, `item`, etc.). Only two field-level renames on models.
- No public-API redesign beyond what the restructure forces. `__init__.py` exports the same surface.
- No preemptive folder-conversion of `filter.py`, `score.py`, `dedup.py`. See "Future per-type extensions" below.

## Final Layout

```
agent_tool_hub/
├── __init__.py                   # public re-exports
├── __main__.py
├── cli.py
├── pipeline.py                   # thin orchestrator (~80–100 lines)
│
│   # Shared primitives (flat — these are leaves, not phases)
├── models.py
├── config.py
├── seeds.py
├── errors.py
├── github_client.py
├── checkpoint.py
│
├── utils/                        # zero domain knowledge, zero agent_tool_hub imports
│   ├── __init__.py
│   ├── logging.py                # was utils.py
│   └── atomic_write.py           # extracted from checkpoint + writer
│
│   # Post-enrich stages
├── filter.py                     # flat — one shared rule today; expected to grow into filter/ later
├── dedup.py                      # flat — one shared algorithm today
├── score.py                      # flat — one shared algorithm today; expected to grow into score/ later
├── catalog_writer.py             # was pipeline._write_catalog — name is specific to avoid collision with the output/ directory (generated JSON target)
│
├── validate/                     # per-type pattern already exists — surface it as a folder
│   ├── __init__.py               # exports validate_items, holds _VALIDATORS registry
│   ├── base.py                   # ItemValidator type, validate_items() dispatcher
│   ├── skill.py
│   ├── subagent.py
│   ├── command.py
│   ├── plugin.py
│   ├── hook.py
│   └── mcp_server.py
│
│   # Phase folders — grouped where cohesion justifies it
├── fetch/                        # was content/
│   ├── __init__.py
│   ├── shared_cache.py           # SharedCache dataclass
│   ├── fetcher.py                # fetch_shared_content (was ContentFetcher class)
│   ├── awesome_readmes.py        # was content/fetch_readmes.py
│   ├── repo_metadata.py          # was content/fetch_repos.py
│   ├── repo_trees.py             # was content/fetch_trees.py
│   └── marketplaces.py           # was pipeline._fetch_marketplaces
│
├── identify/                     # was identifiers/ + identify.py
│   ├── __init__.py               # IDENTIFIERS registry
│   ├── runner.py                 # identify_repo_items, identify_all_items, validate_seed_coverage
│   ├── base.py
│   ├── skill.py
│   ├── subagent.py
│   ├── command.py
│   ├── plugin.py
│   ├── hook.py
│   └── mcp_server.py
│
└── enrich/
    ├── __init__.py
    ├── frontmatter.py            # was content/enrich.py minus README extractor
    ├── readme.py                 # extract_readme_description + enrich_readme_descriptions
    └── github_counts.py          # was pipeline.enrich_repo_metadata
```

## File-by-file Mapping

### New / moved files

| Before | After | Notes |
|--------|-------|-------|
| `utils.py` | `utils/logging.py` | Pure logging helpers. |
| — | `utils/atomic_write.py` | New. `atomic_write_text(path, content)` extracted from `checkpoint._atomic_write` and reused by `catalog_writer.py`. |
| `content/fetch_readmes.py` | `fetch/awesome_readmes.py` | Same code, new import path. |
| `content/fetch_repos.py` | `fetch/repo_metadata.py` | Same. |
| `content/fetch_trees.py` | `fetch/repo_trees.py` | Same. |
| `content/orchestrate.py::SharedCache` | `fetch/shared_cache.py` | Dataclass moves. |
| `content/orchestrate.py::ContentFetcher` | `fetch/fetcher.py::fetch_shared_content` | Class dissolves into a function. The class had one public method and no state worth preserving beyond the call; a function is clearer. |
| `pipeline._fetch_marketplaces` | `fetch/marketplaces.py::fetch_marketplace_files` | Private helper becomes public module function. |
| `content/enrich.py` (frontmatter half) | `enrich/frontmatter.py` | `_metadata_candidates`, `_parse_frontmatter*`, `_parse_metadata`, `_extract_name_desc`, `_extract_hook_desc`, `_HOOK_EVENT_TYPES`, `enrich_item_descriptions`. |
| `content/enrich.py::extract_readme_description` | `enrich/readme.py` | Moves out; joined by the orchestrator from `pipeline.py`. |
| `pipeline.enrich_readme_descriptions` | `enrich/readme.py::enrich_readme_descriptions` | Joins `extract_readme_description`. |
| `pipeline.enrich_repo_metadata` | `enrich/github_counts.py::enrich_github_counts` | Renamed: the old name said "metadata" but only fetched contributors + owner followers. |
| `pipeline._write_catalog` | `catalog_writer.py::write_catalog` | Uses `utils/atomic_write.py`. |
| `identifiers/` | `identify/` | Folder renamed. Contents unchanged except `__init__.py` and addition of `runner.py`. |
| `identify.py` | `identify/runner.py` | Body unchanged. |
| `validate.py` | `validate/` (folder) | Per-type pattern already exists; split `_validate_skill`/`_validate_subagent`/... into one file each. `validate/base.py` holds the `ItemValidator` type and `validate_items()` dispatcher. `validate/__init__.py` holds the `_VALIDATORS` registry and re-exports `validate_items`. |

### Unchanged files (just import-path updates)

- `cli.py`, `__main__.py`, `__init__.py`
- `models.py`, `config.py`, `seeds.py`, `errors.py`
- `github_client.py`, `checkpoint.py`
- `filter.py`, `dedup.py`, `score.py`
- Every `identify/*.py` matcher (`skill.py`, `subagent.py`, etc.)

### Function renames

Names that currently don't reveal intent at a glance:

| Before | After | Reason |
|--------|-------|--------|
| `pipeline.build_types` | `pipeline.build_catalogs` | The output is catalog JSON files, not "types." Name should reveal output. |
| `pipeline._build_catalog_for_type` (new helper) | `pipeline._build_catalog_for_type` | Parallels `build_catalogs` (top-level builds many; helper builds one). "Type catalog" alone is jargon. |
| `cli.build_cmd` | `cli.build_catalog_cmd` | Matches `build_catalogs`. CLI subcommand string stays as `build` (user-visible, no breakage). |
| `cli.build_all_cmd` | `cli.build_all_catalogs_cmd` | Same. CLI subcommand stays as `build-all`. |
| `identify.identify_all` | `identify.identify_all_items` | What's identified across all types is items; "all" alone is vague. |
| `identify.identify_repo` | `identify.identify_repo_items` | Returns items found in a repo, not the repo itself. |
| `seeds.union_awesome_repos` | `seeds.collect_awesome_repo_slugs` | Returns a deduplicated slug list; "collect" + return type makes the shape explicit. |
| `pipeline.enrich_repo_metadata` | `enrich.github_counts.enrich_github_counts` | Says "metadata" but only fetches contributor + follower counts. |
| `fetch.awesome_readmes.save_links` | `fetch.awesome_readmes.save_links_checkpoint` | Clarifies the destination is the pipeline checkpoint, not arbitrary disk. |
| `github_client.GitHubClient.parse_repo_data` | `github_client.GitHubClient.parse_repo_response` | `data` is a CLAUDE.md-flagged vague noun; this parses a GitHub API response. |
| `fetch.repo_metadata._parsed_to_metadata` | `fetch.repo_metadata._api_response_to_metadata` | Says what's being converted, not just that it was "parsed." |
| `identify.runner._to_agent_item` | `identify.runner._identified_to_agent_item` | Names the source type (`IdentifiedItem`), not just the target. |
| `cli._print_stats` | `cli._print_type_stats` | Clarifies stats are per-type. |

Names explicitly kept because they're clear in context:

- `filter_items`, `score_items`, `validate_items`, `deduplicate` — verb + domain noun.
- `identify` (per-type matcher) — qualified by module (`skill.identify`).
- `fetch_*` family — all say what they fetch.
- `main()` — click convention.
- Private helpers like `_popularity`, `_recency`, `_normalize_name` — local scope, clear from module context.

### Field renames on Pydantic models

| Model | Before | After | Reason |
|-------|--------|-------|--------|
| `AgentExtensionItem` | `extra: dict` | `validation_errors: dict` | The field is only used for validation error details; current name says nothing. |
| `CatalogOutput` | `version: str` | `generated_on: str` | It's a date stamp (`YYYY-MM-DD`), not a semver. |

## Orchestration Shape

`pipeline.py` stays as plain function composition — no `Pipeline` class, no `Stage` interface. Two functions:

```python
async def build_catalogs(
    types: list[AgentExtensionType],
    config: PipelineConfig | None = None,
    gh: GitHubClient | None = None,
) -> dict[AgentExtensionType, list[AgentExtensionItem]]:
    """Top-level controller. Runs shared fetch + identify once across all
    types, then fans out to per-type postprocessing.
    """
    config = config or PipelineConfig()
    gh = gh or GitHubClient(token=resolve_token())
    seeds = load_seeds(path=config.seeds_path)

    async with httpx.AsyncClient() as client:
        shared = await fetch_shared_content(
            gh=gh, client=client, config=config, seeds=seeds, types=types
        )
        marketplace_cache = (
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

    items = filter_items(items)
    items = deduplicate(items)
    if config.enrich_descriptions:
        items = await enrich_item_descriptions(
            items=items, repos=shared.repos, gh=gh, client=client, checkpoint=checkpoint
        )
    items = await enrich_github_counts(
        items=items, gh=gh, client=client, checkpoint=checkpoint
    )
    items = await enrich_readme_descriptions(
        items=items, repos=shared.repos, gh=gh, client=client, checkpoint=checkpoint
    )
    items = validate_items(items=items)
    items = score_items(items)
    items.sort(key=lambda i: i.quality_score, reverse=True)
    write_catalog(item_type=item_type, items=items, output_dir=config.output_dir)
    return items
```

### Why this shape

1. **Stages are heterogeneous.** `fetch_shared_content` returns a `SharedCache`. `identify_all_items` returns a list. Enrichers mutate in place. `write_catalog` has side effects only. Forcing them into a uniform `Stage.run(context) -> context` interface requires a bag-of-state context object that accumulates responsibility.
2. **Two differently-shaped loops.** Shared fetch runs once; per-type postprocessing runs six times with its own checkpoint. A flat stage list doesn't express this.
3. **Conditional stages.** `fetch_marketplace_files` only runs when `PLUGIN` is in scope. A declarative registry makes this awkward.
4. **Test seam via default parameters.** `gh: GitHubClient | None = None` lets tests inject a mock without constructing one; production defaults to `resolve_token()`. Same pattern can extend to `httpx.AsyncClient` if tests need it.
5. **Orchestration reads top-to-bottom.** Anyone opening `pipeline.py` sees the phase order as straight-line code.

A `Pipeline` class would be appropriate if the orchestrator grew multi-run state (e.g., incremental mode with diffs between runs), mutable shared caches across invocations, or enough methods to justify a namespace. None of those exist today.

### Note on `_build_catalog_for_type` argument count

This helper takes 6 parameters: `item_type, items, shared, gh, client, config`. The CLAUDE.md guideline is "max 3 function arguments." This is an intentional exception because:

- The params split cleanly into two groups: domain (`item_type, items, shared`) and infra (`gh, client, config`).
- Bundling the infra group into a `PipelineContext` dataclass reduces the signature to 4 params, still over the limit, while obscuring which specific objects the helper uses.
- The helper is private (`_` prefix) and called from exactly one place inside the same module — the normal harm of a wide signature (public API surface, unclear grouping) does not apply here.

The 3-arg rule is a heuristic to prevent unclear API surfaces; it does not apply to tightly-scoped private helpers with already-grouped concerns.

## Future Per-Type Extensions

The next planned round introduces per-type rules for filter/score/dedup. This spec intentionally does **not** preemptively convert `filter.py`, `score.py`, and `dedup.py` into folders, because:

- Today each is a single small module with one shared rule. Creating a folder-for-one-file is speculative abstraction.
- The right folder shape depends on what the per-type rules look like (do types override the full rule, compose additional predicates, supply different weights, or something else). That shape is best decided with concrete per-type rules in hand.

**Reference shape for per-type extension:** `identify/` and `validate/`.

Both use the same pattern:
- One module per type (`identify/skill.py`, `validate/skill.py`, …)
- A registry dict keyed by `AgentExtensionType` (`IDENTIFIERS`, `_VALIDATORS`)
- A base module holding shared types and the dispatcher
- `__init__.py` exports the public entrypoint

When per-type filtering is designed, `filter.py` should be converted to `filter/` following this shape. Same for scoring and dedup if they evolve per-type.

**What this spec guarantees** for the future conversion: when `filter.py` or `score.py` becomes a folder, no other module will need its imports updated. This works because every public stage entrypoint is imported by its module name (`from agent_tool_hub.filter import filter_items`), and Python treats `filter.py` and `filter/__init__.py` identically at the import path level. The folder's `__init__.py` must re-export the same name (`filter_items`, `score_items`, etc.). This is already the pattern used by `validate/` in this spec and by `fetch/`, `identify/`, `enrich/`, and `utils/`.

## Design Decisions

### Why flat for primitives, folders for phases

`core/` and `infra/` were considered and rejected as junk-drawer names. `models`, `config`, `seeds`, `errors`, `github_client`, `checkpoint` are unrelated primitives; grouping them under `core/` or `infra/` adds a directory level without telling the reader anything useful. They stay at package root.

By contrast, `fetch/`, `identify/`, and `enrich/` each hold 3+ cohesive files that implement one pipeline phase. The folder boundary conveys meaning.

Post-enrich stages (`filter`, `dedup`, `validate`, `score`, `catalog_writer`) are grouped in `pipeline.py`'s call order — but each is a small independent module. A `postprocess/` folder would group them by "when they run," not by shared code, so they stay flat.

### Why `ContentFetcher` becomes a function

`ContentFetcher` has one public method (`fetch_all`), no state that survives across calls, and is instantiated in exactly one place. Replacing the class with `async def fetch_shared_content(gh, client, config, seeds, types)` removes a level of indirection.

### Why `utils/` has an import rule

The old `utils.py` contained logging helpers, but the name invites drift — anything project-wide tends to land there. The rule **"zero imports from `agent_tool_hub.*`"** is mechanical and enforceable: if a would-be util needs `config` or `models`, it isn't generic and belongs with its caller.

### Why `batch_gather` is deferred

The async-batching pattern repeats in 4 call sites with slightly different post-processing (each writes to a different checkpoint partial). A callback-based `batch_gather(coros, size, on_result)` would work, but introducing a 5-line utility with a callback under the pressure of a restructure risks creating an abstraction the call sites don't quite fit. Better to land the restructure first, then revisit as a focused pass when the shape of the duplication is clearer.

## Impact on Tests

Test files update in four ways only:

1. **Import paths.** e.g., `from agent_tool_hub.identifiers.skill import ...` → `from agent_tool_hub.identify.skill import ...`. `from agent_tool_hub.utils import get_logger` → `from agent_tool_hub.utils.logging import get_logger`. Mechanical.
2. **Field access.** `item.extra` → `item.validation_errors`, `catalog.version` → `catalog.generated_on`. Mechanical.
3. **Function name references.** e.g., `build_types` → `build_catalogs`, `identify_all` → `identify_all_items`. See "Function renames." Mechanical find-and-replace.
4. **Test file renames.** `tests/test_content_awesome.py` → `tests/test_fetch_awesome.py` (tracking its module's move). No logic changes.

No test logic changes. If a test fails for any reason beyond import/attribute renames, the restructure has introduced a regression and must be fixed before landing.

### Checkpoint cache compatibility

The restructure preserves checkpoint compatibility. Phase name literals (`"contributors"`, `"followers"`, `"readme_desc"`, `"frontmatter"`, `"01_identified"`, `"05_scored"`, `"repo_metadata"`, `"dead_links"`) are string constants inside function bodies, not tied to module or function names. Moving `enrich_repo_metadata` to `enrich/github_counts.py::enrich_github_counts` does not change the `"contributors"` / `"followers"` phase keys it writes under. Existing `.cache/` directories from prior runs remain valid after the restructure.

## Execution Order

This design is intentionally amenable to a step-by-step implementation plan. **After every step, the test suite must pass.** Each step updates `pipeline.py`'s imports incrementally, so `pipeline.py` is never in a broken state between steps.

1. Create `utils/` with `logging.py` (move `utils.py`) and `atomic_write.py` (new). Update `pipeline.py` and all other importers of `agent_tool_hub.utils` to import from `agent_tool_hub.utils.logging`. Run tests.
2. Create `fetch/` by moving `content/*.py` (minus `enrich.py`), splitting `orchestrate.py` into `shared_cache.py` + `fetcher.py`, and extracting `_fetch_marketplaces` from `pipeline.py`. Update `pipeline.py` imports. Run tests.
3. Create `identify/` by renaming `identifiers/` and moving `identify.py` to `identify/runner.py`. Apply function renames (`identify_all` → `identify_all_items`, `identify_repo` → `identify_repo_items`, `_to_agent_item` → `_identified_to_agent_item`). Update `pipeline.py` imports. Run tests.
4. Create `enrich/` by splitting `content/enrich.py` into `frontmatter.py` + `readme.py`, and moving the two enrich functions out of `pipeline.py`. Apply function rename (`enrich_repo_metadata` → `enrich_github_counts`). Update `pipeline.py` imports. Run tests.
5. Create `catalog_writer.py` by moving `pipeline._write_catalog`. Run tests.
6. Split `validate.py` into `validate/` folder (one file per type, registry in `__init__.py`, dispatcher in `base.py`). Run tests.
7. Rename model fields (`extra` → `validation_errors`, `version` → `generated_on`). Update all field-access sites including tests. Run tests.
8. Refactor `pipeline.py` into `build_catalogs` + `_build_catalog_for_type` (see "Orchestration shape"); apply remaining function renames (`build_types` → `build_catalogs`, `cli.build_cmd` → `cli.build_catalog_cmd`, `cli.build_all_cmd` → `cli.build_all_catalogs_cmd`, `cli._print_stats` → `cli._print_type_stats`, `seeds.union_awesome_repos` → `seeds.collect_awesome_repo_slugs`, `github_client.parse_repo_data` → `parse_repo_response`, `fetch.repo_metadata._parsed_to_metadata` → `_api_response_to_metadata`, `fetch.awesome_readmes.save_links` → `save_links_checkpoint`); add `gh: GitHubClient | None = None` test seam. Run tests.
9. Update remaining test imports and references; rename `tests/test_content_awesome.py` → `tests/test_fetch_awesome.py`. Run tests.
10. Delete now-empty `content/`. Run tests.
11. Run the pipeline end-to-end against a small seed subset to confirm no behavior drift (catalog output hashes match pre-restructure baseline, modulo the `validation_errors` and `generated_on` field renames in JSON).

Each step is independently testable and revertable.
