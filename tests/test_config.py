from agent_tool_hub.config import (
    CONTAINER_NAME_PATTERNS,
    CORE_QUERIES,
    EXTENDED_QUERIES,
    KNOWN_CONTAINER_REPOS,
    MAX_CONCURRENT_REQUESTS,
    MAX_PAGES_PER_QUERY,
    SEARCH_DELAY_SECONDS,
)


def test_core_queries_not_empty():
    assert len(CORE_QUERIES) == 10


def test_extended_queries_not_empty():
    assert len(EXTENDED_QUERIES) == 10


def test_constants_are_reasonable():
    assert MAX_PAGES_PER_QUERY == 3
    assert SEARCH_DELAY_SECONDS == 2
    assert MAX_CONCURRENT_REQUESTS == 25
    assert len(CONTAINER_NAME_PATTERNS) > 0
    assert len(KNOWN_CONTAINER_REPOS) > 0
