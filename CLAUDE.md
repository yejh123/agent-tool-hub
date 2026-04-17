# CLAUDE.md

## What this repo does

agent-tool-hub is an automated pipeline that discovers Claude Code extensions (skills, subagents, commands, plugins, hooks, MCP servers) from GitHub awesome lists and seed repos, then scores and catalogs them into per-type JSON files.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export GITHUB_TOKEN="ghp_..."   # or: gh auth login

agent-tool-hub build-all --enrich-descriptions --stats
```

## Key commands

```bash
# Build one type
agent-tool-hub build skill --stats

# Build all six types (shared fetch, ~3s warm / ~16min cold)
agent-tool-hub build-all --enrich-descriptions --stats

# Show quality histogram for an existing catalog
agent-tool-hub stats plugin

# Tests + lint
python -m pytest -q
ruff check agent_tool_hub/ tests/
```

## Architecture

```
seeds/awesome-seeds.yaml        ← per-type seed repos (awesome lists + direct repos)
    ↓
content/ (shared fetch layer)   ← awesome READMEs → link extraction → repo metadata → Git trees
    ↓
identifiers/ (per-type)         ← path-regex matching on Git tree entries
    ↓
filter → dedup → frontmatter(opt) → enrich → score → output/agent-{type}.json
```

Six output catalogs: `agent-skill.json`, `agent-subagent.json`, `agent-command.json`, `agent-plugin.json`, `agent-hook.json`, `agent-mcp_server.json`.

## Project layout

| Directory | Purpose |
|-----------|---------|
| `agent_tool_hub/` | Main package |
| `agent_tool_hub/content/` | Shared fetch: awesome parsing, repo metadata, trees, frontmatter |
| `agent_tool_hub/identifiers/` | Per-type rule matchers (skill, subagent, command, plugin, hook, mcp_server) |
| `seeds/` | `awesome-seeds.yaml` — the seed list |
| `output/` | Generated JSON catalogs (gitignored) |
| `.cache/` | Checkpoint data (gitignored) |
| `tests/` | pytest suite |
| `docs/` | Project spec and execution log |

## Conventions

- Python 3.13+. Ruff for linting. pytest + pytest-asyncio for tests.
- All function parameters must be type-annotated.
- Use keyword arguments for function calls.
- f-strings everywhere (code and logger calls).
- Pydantic `BaseModel` fields use `Field(description=...)`.
- No `from __future__ import annotations`.
- Commit messages: `feat:`, `fix:`, `chore:`, `docs:` prefixes.
