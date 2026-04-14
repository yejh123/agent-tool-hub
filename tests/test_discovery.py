from agent_tool_hub.discovery import (
    extract_github_repos_from_readme,
    extract_items_from_tree,
    is_awesome_repo,
)
from agent_tool_hub.models import ItemType


def test_is_awesome_repo():
    assert is_awesome_repo("awesome-mcp-servers") is True
    assert is_awesome_repo("awesome-agent-skills") is True
    assert is_awesome_repo("my-mcp-server") is False
    assert is_awesome_repo("not-awesome") is False


def test_extract_github_repos_from_readme():
    readme = """
    # Awesome MCP Servers
    - [Postgres](https://github.com/owner/postgres-mcp) - A postgres MCP server
    - [Redis](https://github.com/other/redis-mcp) - Redis support
    - Not a link: https://example.com
    - [Duplicate](https://github.com/owner/postgres-mcp)
    """
    repos = extract_github_repos_from_readme(readme)
    assert "owner/postgres-mcp" in repos
    assert "other/redis-mcp" in repos
    assert len(repos) == 2  # deduped


def test_extract_github_repos_filters_non_repo_urls():
    readme = """
    https://github.com/owner/repo
    https://github.com/owner/repo/issues
    https://github.com/owner/repo/blob/main/file.py
    https://github.com/orgs/anthropics
    """
    repos = extract_github_repos_from_readme(readme)
    assert "owner/repo" in repos
    assert len(repos) == 1


def test_extract_items_from_tree_skills():
    tree = [
        {"path": "skills/my-skill/SKILL.md", "type": "blob"},
        {"path": "skills/my-skill/helper.py", "type": "blob"},
        {"path": "skills/other-skill/SKILL.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 2
    assert all(i.item_type == ItemType.SKILL for i in items)
    assert items[0].path_in_repo == "skills/my-skill"
    assert "tree/main/skills/my-skill" in items[0].source_url


def test_extract_items_from_tree_hooks():
    tree = [
        {"path": "hooks/pre-commit.json", "type": "blob"},
        {"path": "hooks/lint.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 2
    assert all(i.item_type == ItemType.HOOK for i in items)


def test_extract_items_from_tree_commands():
    tree = [
        {"path": "commands/deploy.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 1
    assert items[0].item_type == ItemType.COMMAND


def test_extract_items_from_tree_agents():
    tree = [
        {"path": "agents/researcher.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 1
    assert items[0].item_type == ItemType.SUBAGENT


def test_extract_items_from_tree_empty():
    tree = [
        {"path": "src/main.py", "type": "blob"},
        {"path": "README.md", "type": "blob"},
    ]
    items = extract_items_from_tree(
        tree=tree,
        repo_full_name="owner/repo",
        repo_html_url="https://github.com/owner/repo",
        default_branch="main",
    )
    assert len(items) == 0
