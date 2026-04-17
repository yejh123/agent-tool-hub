from pathlib import Path

import pytest

from agent_tool_hub.models import AgentExtensionType
from agent_tool_hub.seeds import collect_awesome_repo_slugs, load_seeds


def _write(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "seeds.yaml"
    p.write_text(content, encoding="utf-8")
    return p


def test_load_seeds_basic(tmp_path):
    path = _write(
        tmp_path,
        """
skill:
  - anthropics/skills
  - resend/resend-skills
subagent:
  - VoltAgent/awesome-claude-code-subagents
""",
    )
    seeds = load_seeds(path)
    assert seeds[AgentExtensionType.SKILL] == ["anthropics/skills", "resend/resend-skills"]
    assert seeds[AgentExtensionType.SUBAGENT] == ["VoltAgent/awesome-claude-code-subagents"]


def test_load_seeds_dedup_within_type(tmp_path):
    path = _write(
        tmp_path,
        """
skill:
  - anthropics/skills
  - anthropics/skills
  - resend/resend-skills
""",
    )
    seeds = load_seeds(path)
    assert seeds[AgentExtensionType.SKILL] == ["anthropics/skills", "resend/resend-skills"]


def test_load_seeds_ignores_unknown_types(tmp_path):
    path = _write(
        tmp_path,
        """
skill:
  - a/b
fictional-type:
  - x/y
""",
    )
    seeds = load_seeds(path)
    assert AgentExtensionType.SKILL in seeds
    # Only skill survived; fictional-type silently dropped
    assert len(seeds) == 1


def test_load_seeds_filters_malformed_slugs(tmp_path):
    path = _write(
        tmp_path,
        """
skill:
  - anthropics/skills
  - not-a-valid-slug
  - "/leading-slash"
  - "trailing-slash/"
  - ""
""",
    )
    seeds = load_seeds(path)
    assert seeds[AgentExtensionType.SKILL] == ["anthropics/skills"]


def test_load_seeds_raises_on_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_seeds(tmp_path / "does-not-exist.yaml")


def test_collect_awesome_repo_slugs_dedups_across_types(tmp_path):
    path = _write(
        tmp_path,
        """
skill:
  - a/awesome
  - b/skills
subagent:
  - a/awesome
  - c/agents
""",
    )
    seeds = load_seeds(path)
    union = collect_awesome_repo_slugs(
        seeds=seeds,
        types=[AgentExtensionType.SKILL, AgentExtensionType.SUBAGENT],
    )
    # a/awesome appears only once; order preserved by first encounter
    assert union == ["a/awesome", "b/skills", "c/agents"]


def test_collect_awesome_repo_slugs_respects_type_subset(tmp_path):
    path = _write(
        tmp_path,
        """
skill:
  - a/b
subagent:
  - c/d
""",
    )
    seeds = load_seeds(path)
    union = collect_awesome_repo_slugs(seeds=seeds, types=[AgentExtensionType.SKILL])
    assert union == ["a/b"]


def test_load_real_seeds_file():
    path = Path("seeds/awesome-seeds.yaml")
    seeds = load_seeds(path)
    assert AgentExtensionType.SKILL in seeds
    assert AgentExtensionType.MCP_SERVER in seeds
    assert "anthropics/skills" in seeds[AgentExtensionType.SKILL]
