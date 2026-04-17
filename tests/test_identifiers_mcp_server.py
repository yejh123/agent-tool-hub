"""Tests for the MCP server identifier (rejection gate + 3-path detection)."""

from agent_tool_hub.identifiers.mcp_server import identify
from agent_tool_hub.models import RepoMetadata


def _repo(
    full_name: str = "org/mcp-server-example",
    name: str = "mcp-server-example",
    owner: str = "org",
    description: str = "An MCP server for example tasks",
    topics: list[str] | None = None,
    **kwargs,
) -> RepoMetadata:
    return RepoMetadata(
        full_name=full_name,
        name=name,
        owner=owner,
        description=description,
        stars=kwargs.get("stars", 10),
        forks=kwargs.get("forks", 1),
        license=kwargs.get("license", "MIT"),
        language=kwargs.get("language", "TypeScript"),
        topics=topics if topics is not None else ["mcp"],
        updated_at=None,
        created_at=None,
        html_url=f"https://github.com/{full_name}",
    )


def _tree(paths: list[str]) -> list[dict]:
    return [{"path": p, "type": "blob"} for p in paths]


# ── Rejection gate ────────────────────────────────────────────────────


class TestRejectionGate:
    """Step 0: repos that are clearly NOT MCP servers are rejected."""

    def test_rejects_sdk_suffix(self):
        repo = _repo(name="python-sdk", full_name="modelcontextprotocol/python-sdk")
        assert identify([], repo, None) == []

    def test_rejects_awesome_list_without_server(self):
        repo = _repo(
            name="awesome-mcp",
            full_name="org/awesome-mcp",
            description="A curated list of MCP resources",
        )
        assert identify([], repo, None) == []

    def test_passes_awesome_list_with_server_in_name(self):
        repo = _repo(
            name="awesome-mcp-servers",
            full_name="org/awesome-mcp-servers",
            description="Curated MCP servers list",
        )
        # passes rejection but no tree/keyword match → keyword fallback fires
        items = identify([], repo, None)
        assert len(items) == 1

    def test_rejects_client_repo(self):
        repo = _repo(name="mcp-client", full_name="org/mcp-client")
        assert identify([], repo, None) == []

    def test_rejects_cli_repo(self):
        repo = _repo(name="mcp-cli", full_name="org/mcp-cli")
        assert identify([], repo, None) == []

    def test_rejects_inspector(self):
        repo = _repo(name="mcp-inspector", full_name="org/mcp-inspector")
        assert identify([], repo, None) == []

    def test_passes_client_server_combo(self):
        """Name contains '-client' but also 'server' → not rejected."""
        repo = _repo(
            name="mcp-client-server",
            full_name="org/mcp-client-server",
            description="MCP server with built-in client",
        )
        items = identify([], repo, None)
        assert len(items) == 1

    def test_rejects_no_mcp_signal(self):
        """Repo with no MCP mention anywhere → rejected."""
        repo = _repo(
            name="skills",
            full_name="anthropics/skills",
            description="Claude Code skills collection",
            topics=["claude-code"],
        )
        assert identify([], repo, None) == []

    def test_passes_mcp_in_topics(self):
        """MCP signal found in topics → passes rejection."""
        repo = _repo(
            name="my-server",
            full_name="org/my-server",
            description="A server for file operations",
            topics=["mcp", "mcp-server"],
        )
        items = identify([], repo, None)
        assert len(items) == 1

    def test_rejects_proxy(self):
        repo = _repo(name="mcp-proxy", full_name="org/mcp-proxy")
        assert identify([], repo, None) == []

    def test_rejects_gateway(self):
        repo = _repo(name="mcp-gateway", full_name="org/mcp-gateway")
        assert identify([], repo, None) == []


# ── Path A: Monorepo tree scanning ───────────────────────────────────


class TestPathATreeScan:
    """Path A: detect multiple servers from monorepo tree structure."""

    def test_finds_multiple_servers(self):
        repo = _repo(
            name="servers",
            full_name="modelcontextprotocol/servers",
            description="MCP reference servers",
        )
        tree = _tree([
            "src/fetch/package.json",
            "src/filesystem/package.json",
            "src/git/package.json",
            "README.md",
        ])
        items = identify(tree, repo, None)
        assert len(items) == 3
        names = {i["name"] for i in items}
        assert names == {"fetch", "filesystem", "git"}

    def test_deduplicates_same_directory(self):
        """Both package.json and pyproject.toml in same dir → one item."""
        repo = _repo(
            name="servers",
            full_name="modelcontextprotocol/servers",
            description="MCP reference servers",
        )
        tree = _tree([
            "src/myserver/package.json",
            "src/myserver/pyproject.toml",
        ])
        items = identify(tree, repo, None)
        assert len(items) == 1
        assert items[0]["name"] == "myserver"

    def test_skips_root_level_manifest(self):
        """Root package.json is not a monorepo server entry."""
        repo = _repo(
            name="mcp-server-github",
            full_name="org/mcp-server-github",
            description="GitHub MCP server",
        )
        tree = _tree(["package.json", "src/index.ts"])
        items = identify(tree, repo, None)
        # Falls through to keyword fallback (Path C)
        assert len(items) == 1
        assert items[0]["path_in_repo"] is None

    def test_skips_examples_directory(self):
        repo = _repo(
            name="mcp-servers",
            full_name="org/mcp-servers",
            description="MCP servers collection",
        )
        tree = _tree([
            "servers/main/package.json",
            "examples/demo/package.json",
        ])
        items = identify(tree, repo, None)
        assert len(items) == 1
        assert items[0]["path_in_repo"] == "servers/main"

    def test_skips_tests_directory(self):
        repo = _repo(
            name="mcp-servers",
            full_name="org/mcp-servers",
            description="MCP servers collection",
        )
        tree = _tree([
            "servers/real/package.json",
            "tests/fixture/package.json",
        ])
        items = identify(tree, repo, None)
        assert len(items) == 1
        assert items[0]["path_in_repo"] == "servers/real"

    def test_enforces_depth_limit(self):
        """Directories deeper than MCP_MONOREPO_MAX_DEPTH are skipped."""
        repo = _repo(
            name="servers",
            full_name="modelcontextprotocol/servers",
            description="MCP reference servers",
        )
        tree = _tree([
            "src/fetch/package.json",  # depth 2 → ok
            "a/b/c/deep/package.json",  # depth 4 → too deep
        ])
        items = identify(tree, repo, None)
        assert len(items) == 1
        assert items[0]["name"] == "fetch"

    def test_requires_mcp_or_server_in_dir_without_strong_signal(self):
        """Without strong server signal, dir must contain 'mcp' or 'server'."""
        repo = _repo(
            name="my-tools",
            full_name="org/my-tools",
            description="Various MCP tools",
            topics=["mcp"],
        )
        tree = _tree([
            "packages/random/package.json",
            "packages/mcp-fetch/package.json",
        ])
        items = identify(tree, repo, None)
        assert len(items) == 1
        assert items[0]["name"] == "mcp-fetch"

    def test_strong_signal_relaxes_dir_name_filter(self):
        """With strong signal (MCP_SERVER_KEYWORDS match), all subdirs accepted."""
        repo = _repo(
            name="servers",
            full_name="modelcontextprotocol/servers",
            description="MCP reference servers",
        )
        tree = _tree([
            "src/fetch/package.json",
            "src/puppeteer/package.json",
        ])
        items = identify(tree, repo, None)
        # Both accepted because "mcp servers" in description
        assert len(items) == 2

    def test_pyproject_toml_detected(self):
        repo = _repo(
            name="mcp-servers-py",
            full_name="org/mcp-servers-py",
            description="Python MCP servers",
        )
        tree = _tree(["servers/weather/pyproject.toml"])
        items = identify(tree, repo, None)
        assert len(items) == 1
        assert items[0]["name"] == "weather"

    def test_tree_scan_suppresses_keyword_fallback(self):
        """When tree scan finds items, keyword fallback does not fire."""
        repo = _repo(
            name="mcp-server-collection",
            full_name="org/mcp-server-collection",
            description="Multiple MCP servers",
        )
        tree = _tree(["servers/one/package.json"])
        items = identify(tree, repo, None)
        # Only the tree item, no repo-level keyword item
        assert len(items) == 1
        assert items[0]["path_in_repo"] == "servers/one"


# ── Path B: Subpath detection ────────────────────────────────────────


class TestPathBSubpath:
    """Path B: awesome link subpath bypasses rejection gate."""

    def test_returns_single_item(self):
        repo = _repo(
            name="servers",
            full_name="modelcontextprotocol/servers",
            description="MCP reference servers",
        )
        items = identify([], repo, "src/filesystem")
        assert len(items) == 1
        assert items[0]["path_in_repo"] == "src/filesystem"
        assert items[0]["name"] == "filesystem"

    def test_bypasses_rejection_for_sdk(self):
        """Even SDK repos pass through when subpath is given (trusted awesome link)."""
        repo = _repo(name="python-sdk", full_name="modelcontextprotocol/python-sdk")
        items = identify([], repo, "examples/server")
        assert len(items) == 1
        assert items[0]["name"] == "server"

    def test_bypasses_rejection_for_no_signal(self):
        """Repos with zero MCP signal pass through with subpath."""
        repo = _repo(
            name="tools",
            full_name="org/tools",
            description="Generic tools",
            topics=[],
        )
        items = identify([], repo, "mcp/server")
        assert len(items) == 1
        assert items[0]["name"] == "server"

    def test_uses_repo_description(self):
        repo = _repo(description="Great MCP server collection")
        items = identify([], repo, "src/fetch")
        assert items[0]["description"] == "Great MCP server collection"

    def test_fallback_description_when_empty(self):
        repo = _repo(description="")
        items = identify([], repo, "src/fetch")
        assert "fetch" in items[0]["description"]


# ── Path C: Keyword fallback ─────────────────────────────────────────


class TestPathCKeywordFallback:
    """Path C: standalone repos matched by MCP server keywords."""

    def test_matches_mcp_server_in_name(self):
        repo = _repo(name="mcp-server-github", full_name="org/mcp-server-github")
        items = identify([], repo, None)
        assert len(items) == 1
        assert items[0]["path_in_repo"] is None
        assert items[0]["name"] == "mcp-server-github"

    def test_matches_mcp_server_in_description(self):
        repo = _repo(
            name="github-tools",
            full_name="org/github-tools",
            description="An MCP server for GitHub integration",
        )
        items = identify([], repo, None)
        assert len(items) == 1

    def test_matches_mcp_server_in_topics(self):
        repo = _repo(
            name="file-manager",
            full_name="org/file-manager",
            description="File management via MCP",
            topics=["mcp-server"],
        )
        items = identify([], repo, None)
        assert len(items) == 1

    def test_rejects_mcp_without_server_keyword(self):
        """Has MCP signal (passes rejection) but no server keyword → no match."""
        repo = _repo(
            name="mcp-toolkit",
            full_name="org/mcp-toolkit",
            description="MCP development toolkit",
            topics=["mcp"],
        )
        items = identify([], repo, None)
        assert items == []

    def test_keyword_fallback_only_when_no_subpath(self):
        """Keyword fallback doesn't fire when subpath is present (Path B wins)."""
        repo = _repo(name="mcp-server-github", full_name="org/mcp-server-github")
        items = identify([], repo, "src/main")
        # Path B returns the subpath item, not a keyword item
        assert len(items) == 1
        assert items[0]["path_in_repo"] == "src/main"
