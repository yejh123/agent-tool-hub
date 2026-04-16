from agent_tool_hub.identifiers.mcp_server import identify
from agent_tool_hub.models import RepoMetadata


def _repo():
    return RepoMetadata(
        full_name="modelcontextprotocol/servers",
        name="servers",
        owner="modelcontextprotocol",
        description="MCP reference servers",
        stars=1000,
        forks=100,
        license="MIT",
        language="Python",
        topics=["mcp"],
        updated_at=None,
        created_at=None,
        html_url="https://github.com/modelcontextprotocol/servers",
    )


def test_repo_level_when_no_subpath():
    items = identify([], _repo(), None)
    assert len(items) == 1
    assert items[0]["path_in_repo"] is None
    assert items[0]["name"] == "servers"


def test_subpath_level_when_subpath_given():
    items = identify([], _repo(), "src/filesystem")
    assert len(items) == 1
    assert items[0]["path_in_repo"] == "src/filesystem"
    assert items[0]["name"] == "filesystem"
