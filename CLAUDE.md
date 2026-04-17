# CLAUDE.md

## What this repo does

agent-tool-hub is an automated pipeline that discovers Claude Code extensions (skills, subagents, commands, plugins, hooks, MCP servers) from GitHub awesome lists and seed repos, then scores and catalogs them into per-type JSON files.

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
