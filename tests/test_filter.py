from agent_tool_hub.filter import filter_repos


def _repo(
    name: str = "good-tool",
    stars: int = 10,
    description: str | None = "A useful tool",
) -> dict:
    return {
        "full_name": f"owner/{name}",
        "name": name,
        "description": description,
        "stars": stars,
        "owner_login": "owner",
        "html_url": f"https://github.com/owner/{name}",
        "topics": [],
        "forks": 0,
        "license": None,
        "language": "Python",
        "updated_at": "2025-01-01T00:00:00Z",
    }


def test_keeps_clean_repos():
    repos = [_repo("mcp-server-git", stars=500)]
    assert len(filter_repos(repos)) == 1


def test_removes_blocklisted_keyword_in_name():
    repos = [_repo("china-dictatorship", stars=2932)]
    assert len(filter_repos(repos)) == 0


def test_removes_blocklisted_keyword_in_description():
    repos = [_repo("some-repo", description="Contains propaganda material")]
    assert len(filter_repos(repos)) == 0


def test_blocklist_is_case_insensitive():
    repos = [_repo("China-Dictatorship", stars=100)]
    assert len(filter_repos(repos)) == 0


def test_removes_below_min_stars():
    repos = [_repo(stars=2)]
    assert len(filter_repos(repos)) == 0


def test_keeps_at_min_stars():
    repos = [_repo(stars=3)]
    assert len(filter_repos(repos)) == 1


def test_handles_none_description():
    repos = [_repo(description=None, stars=10)]
    assert len(filter_repos(repos)) == 1


def test_never_filters_awesome_repos():
    repos = [_repo(name="awesome-mcp-servers", stars=0)]
    assert len(filter_repos(repos)) == 1


def test_mixed_batch():
    repos = [
        _repo("good-tool", stars=100),
        _repo("china-dictatorship", stars=5000),
        _repo("low-star-fork", stars=1),
        _repo("awesome-agent-skills", stars=0),
        _repo("dictatroship-fork", stars=50),
    ]
    result = filter_repos(repos)
    names = {r["name"] for r in result}
    assert names == {"good-tool", "awesome-agent-skills"}
