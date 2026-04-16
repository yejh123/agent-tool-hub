# Agent Tool Hub

Discover and catalog high-quality agent tools (MCP servers, skills, hooks, subagents) from GitHub.

## Installation

```bash
pip install -e ".[dev]"
```

## Usage

```bash
# Run the full pipeline
agent-tool-hub

# Or via python -m
python -m agent_tool_hub

# With options
agent-tool-hub --stats --verbose --output catalog.json

# Skip cache
agent-tool-hub --no-cache --cache-ttl 12
```

### Options

| Flag | Description |
|------|-------------|
| `--output PATH` | Output JSON file (default: `agent-tools.json`) |
| `--stats` | Print type/tier distribution after building |
| `--extra-repos PATH` | Path to `extra-repos.txt` (default: `extra-repos.txt`) |
| `-v, --verbose` | Enable debug logging |
| `--no-cache` | Ignore all checkpoints, force full re-run |
| `--cache-ttl HOURS` | Cache TTL in hours (default: 24) |

### Logs

Each run writes a timestamped log file to `logs/agent_tool_hub_YYYYMMDDHHMMSS.log`.

## Development

```bash
# Run tests
python -m pytest -v

# Lint
ruff check agent_tool_hub/ tests/
```

## Pipeline

1. **Search** — query GitHub for repos matching agent-tool keywords
2. **Filter** — remove irrelevant repos (blocklisted keywords, low stars)
3. **Awesome parsing** — extract linked repos from awesome lists
4. **Extra repos** — load community-contributed repos from `extra-repos.txt`
5. **Tree scanning** — scan container repos for skills, hooks, commands, agents
6. **Deduplication** — merge duplicate items, keep highest-starred
7. **Enrichment** — fetch contributor counts and author profiles
8. **Scoring** — compute quality scores across five dimensions
9. **Output** — write ranked catalog to JSON
