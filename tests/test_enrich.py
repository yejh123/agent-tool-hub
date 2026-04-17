"""Tests for agent_tool_hub.enrich — metadata path resolution and extraction."""

from agent_tool_hub.enrich.frontmatter import (
    _extract_hook_desc,
    _extract_name_desc,
    _metadata_candidates,
    _parse_frontmatter,
    _parse_frontmatter_lenient,
    _parse_metadata,
)
from agent_tool_hub.enrich.readme import extract_readme_description
from agent_tool_hub.models import AgentExtensionItem, AgentExtensionType


def _make_item(
    item_type: AgentExtensionType,
    path_in_repo: str | None = None,
) -> AgentExtensionItem:
    return AgentExtensionItem(
        item_id=f"test:owner/repo:{path_in_repo or 'root'}",
        item_type=item_type,
        name="test",
        description=None,
        repo_description="A test repo",
        author="owner",
        source_url="https://github.com/owner/repo",
        repo_full_name="owner/repo",
        path_in_repo=path_in_repo,
    )


# ---------- _metadata_candidates ----------


class TestMetadataCandidates:
    def test_skill_with_path(self):
        item = _make_item(AgentExtensionType.SKILL, path_in_repo="skills/my-skill")
        assert _metadata_candidates(item=item) == ["skills/my-skill/SKILL.md"]

    def test_skill_without_path(self):
        item = _make_item(AgentExtensionType.SKILL, path_in_repo=None)
        assert _metadata_candidates(item=item) == []

    def test_subagent_with_md_path(self):
        item = _make_item(AgentExtensionType.SUBAGENT, path_in_repo="agents/helper.md")
        assert _metadata_candidates(item=item) == ["agents/helper.md"]

    def test_subagent_without_md_path(self):
        item = _make_item(AgentExtensionType.SUBAGENT, path_in_repo="agents/helper")
        assert _metadata_candidates(item=item) == []

    def test_command_with_md_path(self):
        item = _make_item(AgentExtensionType.COMMAND, path_in_repo="commands/deploy.md")
        assert _metadata_candidates(item=item) == ["commands/deploy.md"]

    def test_plugin_with_path(self):
        item = _make_item(AgentExtensionType.PLUGIN, path_in_repo="plugins/auth")
        assert _metadata_candidates(item=item) == ["plugins/auth/.claude-plugin/plugin.json"]

    def test_plugin_without_path(self):
        item = _make_item(AgentExtensionType.PLUGIN, path_in_repo=None)
        assert _metadata_candidates(item=item) == [".claude-plugin/plugin.json"]

    def test_hook_with_path(self):
        item = _make_item(AgentExtensionType.HOOK, path_in_repo=".claude")
        assert _metadata_candidates(item=item) == [".claude/hooks.json"]

    def test_hook_without_path(self):
        item = _make_item(AgentExtensionType.HOOK, path_in_repo=None)
        assert _metadata_candidates(item=item) == ["hooks/hooks.json"]

    def test_mcp_server_with_path(self):
        item = _make_item(AgentExtensionType.MCP_SERVER, path_in_repo="packages/server")
        assert _metadata_candidates(item=item) == [
            "packages/server/package.json",
            "packages/server/pyproject.toml",
        ]

    def test_mcp_server_without_path(self):
        item = _make_item(AgentExtensionType.MCP_SERVER, path_in_repo=None)
        assert _metadata_candidates(item=item) == ["package.json", "pyproject.toml"]


# ---------- _extract_hook_desc ----------


class TestExtractHookDesc:
    def test_explicit_description_preferred(self):
        parsed = {"description": "My custom hooks", "hooks": {"PreToolUse": []}}
        name, desc = _extract_hook_desc(parsed=parsed)
        assert desc == "My custom hooks"

    def test_synthesised_from_event_types(self):
        parsed = {"hooks": {"PreToolUse": [{}], "PostToolUse": [{}]}}
        name, desc = _extract_hook_desc(parsed=parsed)
        assert desc == "Hooks for PreToolUse, PostToolUse events"

    def test_session_start_recognised(self):
        parsed = {"hooks": {"SessionStart": [{}]}}
        _, desc = _extract_hook_desc(parsed=parsed)
        assert desc == "Hooks for SessionStart events"

    def test_single_event_type(self):
        parsed = {"hooks": {"Stop": [{}]}}
        _, desc = _extract_hook_desc(parsed=parsed)
        assert desc == "Hooks for Stop events"

    def test_unknown_event_types_ignored(self):
        parsed = {"hooks": {"CustomEvent": [{}]}}
        _, desc = _extract_hook_desc(parsed=parsed)
        assert desc is None

    def test_empty_hooks_object(self):
        parsed = {"hooks": {}}
        _, desc = _extract_hook_desc(parsed=parsed)
        assert desc is None

    def test_no_hooks_key(self):
        parsed = {"something": "else"}
        _, desc = _extract_hook_desc(parsed=parsed)
        assert desc is None

    def test_hooks_not_dict(self):
        parsed = {"hooks": "invalid"}
        _, desc = _extract_hook_desc(parsed=parsed)
        assert desc is None

    def test_name_extracted(self):
        parsed = {"name": "my-hooks", "hooks": {"PreToolUse": [{}]}}
        name, _ = _extract_hook_desc(parsed=parsed)
        assert name == "my-hooks"


# ---------- _parse_metadata ----------


class TestParseMetadata:
    def test_valid_package_json(self):
        text = '{"name": "mcp-server-foo", "description": "A foo server"}'
        result = _parse_metadata(text=text, path="package.json")
        assert result == {"name": "mcp-server-foo", "description": "A foo server"}

    def test_invalid_json(self):
        result = _parse_metadata(text="{bad json", path="plugin.json")
        assert result is None

    def test_json_array_returns_none(self):
        result = _parse_metadata(text="[1, 2, 3]", path="data.json")
        assert result is None

    def test_yaml_frontmatter_in_md(self):
        text = "---\nname: test\ndescription: hello\n---\n# Body"
        result = _parse_metadata(text=text, path="SKILL.md")
        assert result == {"name": "test", "description": "hello"}

    def test_pyproject_toml(self):
        text = '[project]\nname = "mcp-server-sentry"\ndescription = "Sentry MCP server"\n'
        result = _parse_metadata(text=text, path="pyproject.toml")
        assert result == {"name": "mcp-server-sentry", "description": "Sentry MCP server"}

    def test_pyproject_toml_no_project_table(self):
        text = '[tool.ruff]\nline-length = 100\n'
        result = _parse_metadata(text=text, path="pyproject.toml")
        assert result is None

    def test_invalid_toml(self):
        result = _parse_metadata(text="[invalid\nbroken", path="pyproject.toml")
        assert result is None


# ---------- _extract_name_desc ----------


class TestExtractNameDesc:
    def test_both_present(self):
        name, desc = _extract_name_desc(fm={"name": "foo", "description": "bar"})
        assert name == "foo"
        assert desc == "bar"

    def test_strips_whitespace(self):
        name, desc = _extract_name_desc(fm={"name": "  foo  ", "description": "  bar  "})
        assert name == "foo"
        assert desc == "bar"

    def test_non_string_name(self):
        name, desc = _extract_name_desc(fm={"name": 123, "description": "bar"})
        assert name is None
        assert desc == "bar"

    def test_missing_fields(self):
        name, desc = _extract_name_desc(fm={})
        assert name is None
        assert desc is None


# ---------- _parse_frontmatter_lenient ----------


class TestParseFrontmatterLenient:
    def test_multiline_description_with_xml_blocks(self):
        raw_body = (
            "name: agent-creator\n"
            "description: |\n"
            "  Creates agents. Example:\n"
            "  <example>\n"
            '  user: "build me a thing"\n'
            "  </example>\n"
        )
        result = _parse_frontmatter_lenient(raw_body=raw_body)
        assert result is not None
        assert result["name"] == "agent-creator"
        assert "<example>" in result["description"]

    def test_unquoted_colons_in_description(self):
        raw_body = (
            "name: my-skill\n"
            "description: This does: many things: at once\n"
        )
        result = _parse_frontmatter_lenient(raw_body=raw_body)
        assert result is not None
        assert result["name"] == "my-skill"
        assert result["description"] == "This does: many things: at once"

    def test_only_name_key(self):
        raw_body = "name: solo-key\n"
        result = _parse_frontmatter_lenient(raw_body=raw_body)
        assert result == {"name": "solo-key"}

    def test_empty_body(self):
        result = _parse_frontmatter_lenient(raw_body="")
        assert result is None

    def test_no_known_keys(self):
        raw_body = "unknown: value\nother: stuff\n"
        result = _parse_frontmatter_lenient(raw_body=raw_body)
        assert result is None

    def test_multiline_value_collected(self):
        raw_body = (
            "name: test\n"
            "description: line one\n"
            "  line two\n"
            "  line three\n"
            "model: claude-sonnet-4-5-20250514\n"
        )
        result = _parse_frontmatter_lenient(raw_body=raw_body)
        assert result is not None
        assert result["name"] == "test"
        assert "line two" in result["description"]
        assert result["model"] == "claude-sonnet-4-5-20250514"


# ---------- _parse_frontmatter (YAML-first + lenient fallback) ----------


class TestParseFrontmatter:
    def test_valid_yaml_uses_yaml_path(self):
        text = "---\nname: test\ndescription: hello\n---\n# Body"
        result = _parse_frontmatter(text=text)
        assert result == {"name": "test", "description": "hello"}

    def test_broken_yaml_falls_back_to_lenient(self):
        text = (
            "---\n"
            "name: agent-creator\n"
            "description: |\n"
            "  Creates agents.\n"
            "  <example>\n"
            '  user: "build"\n'
            "  </example>\n"
            "---\n"
            "# Body\n"
        )
        result = _parse_frontmatter(text=text)
        assert result is not None
        assert result["name"] == "agent-creator"
        assert "Creates agents." in result["description"]

    def test_no_frontmatter_delimiters(self):
        result = _parse_frontmatter(text="# Just a heading\nSome text.")
        assert result is None

    def test_frontmatter_with_non_dict_yaml(self):
        text = "---\n- item1\n- item2\n---\n"
        result = _parse_frontmatter(text=text)
        assert result is None


# ---------- extract_readme_description ----------


class TestExtractReadmeDescription:
    def test_skips_title_returns_first_paragraph(self):
        readme = "# My Project\n\nThis is the description.\n\nMore text."
        assert extract_readme_description(readme_text=readme) == "This is the description."

    def test_skips_badges(self):
        readme = "# Title\n\n[![Build](https://img.shields.io/badge)]\n\nActual description."
        assert extract_readme_description(readme_text=readme) == "Actual description."

    def test_skips_html_tags(self):
        readme = "# Title\n<p align='center'>\n<img src='logo.png'>\n</p>\n\nThe real description."
        assert extract_readme_description(readme_text=readme) == "The real description."

    def test_skips_horizontal_rules(self):
        readme = "# Title\n---\nDescription here."
        assert extract_readme_description(readme_text=readme) == "Description here."

    def test_skips_multiple_heading_levels(self):
        readme = "## Sub Title\n### Another\nFirst real line."
        assert extract_readme_description(readme_text=readme) == "First real line."

    def test_returns_none_for_empty(self):
        assert extract_readme_description(readme_text="") is None

    def test_returns_none_for_title_only(self):
        assert extract_readme_description(readme_text="# Just a Title\n\n") is None

    def test_strips_whitespace(self):
        readme = "# Title\n\n  Indented description.  \n"
        assert extract_readme_description(readme_text=readme) == "Indented description."

    def test_skips_github_alerts(self):
        readme = "# Title\n[!NOTE]\nActual content."
        assert extract_readme_description(readme_text=readme) == "Actual content."

    def test_setext_heading_underline_skipped(self):
        readme = "Title\n===\nDescription after setext heading."
        assert extract_readme_description(readme_text=readme) == "Description after setext heading."
