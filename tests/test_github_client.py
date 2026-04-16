import pytest

from agent_tool_hub.github_client import GitHubClient


@pytest.fixture
def client():
    return GitHubClient(token="fake-token")


def test_client_headers(client: GitHubClient):
    assert client.headers["Authorization"] == "Bearer fake-token"
    assert "Accept" in client.headers


def test_build_search_url(client: GitHubClient):
    url = client.build_search_url(query="mcp in:topics", page=2)
    assert "q=mcp+in%3Atopics" in url or "q=mcp" in url
    assert "page=2" in url
    assert "per_page=100" in url


def test_parse_repo_data(client: GitHubClient):
    raw = {
        "full_name": "owner/repo",
        "name": "repo",
        "description": "A test repo",
        "html_url": "https://github.com/owner/repo",
        "stargazers_count": 100,
        "forks_count": 10,
        "license": {"spdx_id": "MIT"},
        "language": "Python",
        "topics": ["mcp", "agent"],
        "updated_at": "2026-04-01T00:00:00Z",
        "created_at": "2025-01-15T00:00:00Z",
        "owner": {"login": "owner", "type": "Organization"},
    }
    repo = client.parse_repo_data(raw)
    assert repo["full_name"] == "owner/repo"
    assert repo["stars"] == 100
    assert repo["license"] == "MIT"
    assert repo["topics"] == ["mcp", "agent"]
    assert repo["created_at"] == "2025-01-15T00:00:00Z"


def test_parse_repo_data_no_license(client: GitHubClient):
    raw = {
        "full_name": "owner/repo",
        "name": "repo",
        "description": None,
        "html_url": "https://github.com/owner/repo",
        "stargazers_count": 0,
        "forks_count": 0,
        "license": None,
        "language": None,
        "topics": [],
        "updated_at": None,
        "created_at": None,
        "owner": {"login": "owner", "type": "User"},
    }
    repo = client.parse_repo_data(raw)
    assert repo["license"] is None
    assert repo["description"] == ""
    assert repo["created_at"] is None
