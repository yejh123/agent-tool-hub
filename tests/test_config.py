from agent_tool_hub.config import (
    COMMAND_PATH_RE,
    DEFAULT_CACHE_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEEDS_PATH,
    IDENTIFIER_EXCLUDED_NAMES,
    MARKETPLACE_PATH_RE,
    MAX_CONCURRENT_REQUESTS,
    MIN_STARS,
    NON_OWNER_SEGMENTS,
    NON_REPO_SEGMENTS,
    PLUGIN_MANIFEST_PATH_RE,
    SCORING_WEIGHTS,
    SKILL_PATH_RE,
    SUBAGENT_PATH_RE,
    TYPE_RELEVANCE_BONUS,
)
from agent_tool_hub.models import AgentExtensionType


def test_scoring_weights_sum_to_one():
    assert abs(sum(SCORING_WEIGHTS.values()) - 1.0) < 1e-9


def test_type_relevance_bonus_has_all_types():
    for member in AgentExtensionType:
        assert member in TYPE_RELEVANCE_BONUS
        assert 0.0 <= TYPE_RELEVANCE_BONUS[member] <= 1.0


def test_runtime_constants():
    assert MAX_CONCURRENT_REQUESTS == 25
    assert MIN_STARS == 3


def test_identifier_regexes_are_strings():
    for pattern in (
        SKILL_PATH_RE,
        SUBAGENT_PATH_RE,
        COMMAND_PATH_RE,
        PLUGIN_MANIFEST_PATH_RE,
        MARKETPLACE_PATH_RE,
    ):
        assert isinstance(pattern, str)
        assert pattern.startswith("^")
        assert pattern.endswith("$")


def test_url_segment_blocklists_populated():
    assert "issues" in NON_REPO_SEGMENTS
    assert "pulls" in NON_REPO_SEGMENTS
    assert "orgs" in NON_OWNER_SEGMENTS
    assert "sponsors" in NON_OWNER_SEGMENTS


def test_identifier_excluded_names_populated():
    assert "readme" in IDENTIFIER_EXCLUDED_NAMES
    assert "agents" in IDENTIFIER_EXCLUDED_NAMES


def test_default_paths():
    assert DEFAULT_SEEDS_PATH.name == "awesome-seeds.yaml"
    assert str(DEFAULT_OUTPUT_DIR) == "output"
    assert str(DEFAULT_CACHE_DIR) == ".cache"
