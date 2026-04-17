from agent_tool_hub.content.fetch_readmes import extract_github_links, extract_links_from_readmes


def test_extract_plain_repo_link():
    links = extract_github_links("See https://github.com/anthropics/skills.")
    assert links == [{"full_name": "anthropics/skills", "subpath": None}]


def test_extract_deep_link_preserves_subpath():
    links = extract_github_links(
        "Try https://github.com/resend/resend-skills/tree/main/skills/resend"
    )
    assert links == [{"full_name": "resend/resend-skills", "subpath": "skills/resend"}]


def test_extract_multiple_segments_in_subpath():
    links = extract_github_links(
        "https://github.com/punkpeye/awesome-mcp-servers/tree/main/src/filesystem"
    )
    assert links == [
        {"full_name": "punkpeye/awesome-mcp-servers", "subpath": "src/filesystem"}
    ]


def test_extract_dedups_same_full_name_same_subpath():
    text = """
    - https://github.com/a/b
    - https://github.com/a/b
    - [x](https://github.com/a/b)
    """
    links = extract_github_links(text)
    assert links == [{"full_name": "a/b", "subpath": None}]


def test_extract_keeps_same_repo_different_subpaths():
    text = """
    https://github.com/a/b
    https://github.com/a/b/tree/main/x
    https://github.com/a/b/tree/main/y
    """
    links = extract_github_links(text)
    keys = sorted((link["full_name"], link["subpath"] or "") for link in links)
    assert keys == [("a/b", ""), ("a/b", "x"), ("a/b", "y")]


def test_extract_rejects_non_owner_segments():
    text = "https://github.com/orgs/anthropics/repositories"
    assert extract_github_links(text) == []


def test_extract_rejects_non_repo_segments():
    text = "https://github.com/anthropics/claude-code/issues/123"
    # Regex matches owner+repo, then /issues/ is dropped (doesn't match /tree/).
    # So we still get the repo as a plain link.
    links = extract_github_links(text)
    assert links == [{"full_name": "anthropics/claude-code", "subpath": None}]


def test_extract_strips_trailing_period():
    links = extract_github_links("see https://github.com/foo/bar.")
    assert links == [{"full_name": "foo/bar", "subpath": None}]


def test_extract_from_empty_text():
    assert extract_github_links("") == []


def test_extract_links_from_readmes_handles_none():
    mapping = {"a/awesome": None, "b/awesome": "https://github.com/x/y"}
    result = extract_links_from_readmes(readmes=mapping)
    assert result["a/awesome"] == []
    assert result["b/awesome"] == [{"full_name": "x/y", "subpath": None}]
