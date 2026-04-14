from agent_tool_hub.classifier import is_container_repo


def test_is_container_repo_by_name():
    assert is_container_repo("anthropics/skills") is True
    assert is_container_repo("someone/awesome-mcp-servers") is True
    assert is_container_repo("someone/my-plugins") is True


def test_is_container_repo_known():
    assert is_container_repo("modelcontextprotocol/servers") is True


def test_not_container_repo():
    assert is_container_repo("someone/my-mcp-server") is False
