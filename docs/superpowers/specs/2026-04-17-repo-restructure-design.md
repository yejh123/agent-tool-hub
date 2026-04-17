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
- Preserve behavior. Tests update only for import paths and two field renames.

## Non-goals

- No `Stage` class / interface abstraction. Stages remain plain functions — there are six of them and they compose fine.
- No `batch_gather` utility extraction for the repeated async-batching pattern. Deferred as a focused follow-up.
- No loop-variable rename sweep (`data`, `result`, `item`, etc.). Only two field-level renames on models.
- No public-API redesign beyond what the restructure forces. `__init__.py` exports the same surface.

## Final Layout

```
agent_tool_hub/
├── __init__.py                   # public re-exports
├── __main__.py
├── cli.py
├── pipeline.py                   # thin orchestrator (~80 lines)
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
│   # Post-enrich stages (flat — each is small and independent)
├── filter.py
├── dedup.py
├── validate.py
├── score.py
├── writer.py                     # was pipeline._write_catalog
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
│   ├── runner.py                 # identify_repo, identify_all, validate_seed_coverage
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
| — | `utils/atomic_write.py` | New. `atomic_write_text(path, content)` extracted from `checkpoint._atomic_write` and reused by `writer.py`. |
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
| `pipeline._write_catalog` | `writer.py::write_catalog` | Uses `utils/atomic_write.py`. |
| `identifiers/` | `identify/` | Folder renamed. Contents unchanged except `__init__.py` and addition of `runner.py`. |
| `identify.py` | `identify/runner.py` | Body unchanged. |

### Unchanged files (just import-path updates)

- `cli.py`, `__main__.py`, `__init__.py`
- `models.py`, `config.py`, `seeds.py`, `errors.py`
- `github_client.py`, `checkpoint.py`
- `filter.py`, `dedup.py`, `validate.py`, `score.py`
- Every `identify/*.py` matcher (`skill.py`, `subagent.py`, etc.)

### Field renames on Pydantic models

| Model | Before | After | Reason |
|-------|--------|-------|--------|
| `AgentExtensionItem` | `extra: dict` | `validation_errors: dict` | The field is only used for validation error details; current name says nothing. |
| `CatalogOutput` | `version: str` | `generated_on: str` | It's a date stamp (`YYYY-MM-DD`), not a semver. |

## Design Decisions

### Why flat for primitives, folders for phases

`core/` and `infra/` were considered and rejected as junk-drawer names. `models`, `config`, `seeds`, `errors`, `github_client`, `checkpoint` are unrelated primitives; grouping them under `core/` or `infra/` adds a directory level without telling the reader anything useful. They stay at package root.

By contrast, `fetch/`, `identify/`, and `enrich/` each hold 3+ cohesive files that implement one pipeline phase. The folder boundary conveys meaning.

Post-enrich stages (`filter`, `dedup`, `validate`, `score`, `writer`) are grouped in `pipeline.py`'s call order — but each is a small independent module. A `postprocess/` folder would group them by "when they run," not by shared code, so they stay flat.

### Why `ContentFetcher` becomes a function

`ContentFetcher` has one public method (`fetch_all`), no state that survives across calls, and is instantiated in exactly one place. Replacing the class with `async def fetch_shared_content(gh, client, config, seeds, types)` removes a level of indirection.

### Why `utils/` has an import rule

The old `utils.py` contained logging helpers, but the name invites drift — anything project-wide tends to land there. The rule **"zero imports from `agent_tool_hub.*`"** is mechanical and enforceable: if a would-be util needs `config` or `models`, it isn't generic and belongs with its caller.

### Why `batch_gather` is deferred

The async-batching pattern repeats in 4 call sites with slightly different post-processing (each writes to a different checkpoint partial). A callback-based `batch_gather(coros, size, on_result)` would work, but introducing a 5-line utility with a callback under the pressure of a restructure risks creating an abstraction the call sites don't quite fit. Better to land the restructure first, then revisit as a focused pass when the shape of the duplication is clearer.

## Impact on Tests

Test files update in three ways only:

1. **Import paths.** e.g., `from agent_tool_hub.identifiers.skill import ...` → `from agent_tool_hub.identify.skill import ...`. `from agent_tool_hub.utils import get_logger` → `from agent_tool_hub.utils.logging import get_logger`. Mechanical.
2. **Field access.** `item.extra` → `item.validation_errors`, `catalog.version` → `catalog.generated_on`. Mechanical.
3. **Test file renames.** `tests/test_content_awesome.py` → `tests/test_fetch_awesome.py` (tracking its module's move). No logic changes.

No test logic changes. If a test fails for any reason beyond import/attribute renames, the restructure has introduced a regression and must be fixed before landing.

## Execution Order

This design is intentionally amenable to a step-by-step implementation plan:

1. Create `utils/` with `logging.py` (move `utils.py`) and `atomic_write.py` (new).
2. Create `fetch/` by moving `content/*.py` (minus `enrich.py`), splitting `orchestrate.py` into `shared_cache.py` + `fetcher.py`, and extracting `_fetch_marketplaces` from `pipeline.py`.
3. Create `identify/` by renaming `identifiers/` and moving `identify.py` to `identify/runner.py`.
4. Create `enrich/` by splitting `content/enrich.py` into `frontmatter.py` + `readme.py`, and moving the two enrich functions out of `pipeline.py`.
5. Create `writer.py` by moving `pipeline._write_catalog`.
6. Rename model fields (`extra` → `validation_errors`, `version` → `generated_on`).
7. Update `pipeline.py` to import from the new locations; verify it reads as pure orchestration.
8. Update all tests' imports and field references.
9. Delete now-empty `content/`.
10. Run full test suite; run the pipeline end-to-end against a small seed subset to confirm no behavior drift.

Each step is independently testable and revertable.
