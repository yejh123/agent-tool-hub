from agent_tool_hub.classifier import is_container_repo, should_scan_tree


def test_is_container_repo_by_name():
    assert is_container_repo("anthropics/skills") is True
    assert is_container_repo("someone/awesome-mcp-servers") is True
    assert is_container_repo("someone/my-plugins") is True


def test_is_container_repo_known():
    assert is_container_repo("modelcontextprotocol/servers") is True


def test_not_container_repo():
    assert is_container_repo("someone/my-mcp-server") is False


def test_should_scan_tree_container():
    assert should_scan_tree(
        full_name="anthropics/skills",
        name="skills",
        description="Skills repo",
        topics=[],
    ) is True


def test_should_scan_tree_keyword_in_name():
    assert should_scan_tree(
        full_name="someone/claude-code-hooks",
        name="claude-code-hooks",
        description="Some hooks",
        topics=[],
    ) is True


def test_should_scan_tree_keyword_in_topics():
    assert should_scan_tree(
        full_name="someone/my-tools",
        name="my-tools",
        description="Tools",
        topics=["claude-skill"],
    ) is True


def test_should_scan_tree_no_signals():
    assert should_scan_tree(
        full_name="someone/my-mcp-server",
        name="my-mcp-server",
        description="An MCP server",
        topics=["mcp"],
    ) is False
