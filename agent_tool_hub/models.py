"""Data models for agent tool catalog items."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, computed_field


class AgentExtensionType(StrEnum):
    """Structural form of an agent tool."""

    SKILL = "skill"
    PLUGIN = "plugin"
    SUBAGENT = "subagent"
    COMMAND = "command"
    HOOK = "hook"
    MCP_SERVER = "mcp_server"


DiscoverySource = Literal["seed", "awesome_list"]


class RepoMetadata(BaseModel):
    """Snapshot of GitHub repo metadata used during pipeline runs."""

    full_name: str = Field(description="owner/repo slug")
    name: str = Field(description="Repo name (without owner)")
    owner: str = Field(description="Owner/org login")
    description: str = Field(description="Repo description; empty string if upstream is null")
    stars: int = Field(description="Star count at fetch time")
    forks: int = Field(description="Fork count at fetch time")
    license: str | None = Field(description="SPDX id of the repo's license, if declared")
    language: str | None = Field(description="Primary language as reported by GitHub")
    topics: list[str] = Field(default_factory=list, description="GitHub topic tags")
    updated_at: str | None = Field(description="ISO8601 last push time")
    created_at: str | None = Field(description="ISO8601 creation time")
    html_url: str = Field(description="Canonical GitHub URL")
    default_branch: str = Field(default="main", description="Branch used to build source URLs")


class AgentExtensionItem(BaseModel):
    """A single agent tool discovered from GitHub."""

    item_id: str = Field(description="Unique identifier: {source}:{owner/repo}:{path_or_name}")
    item_type: AgentExtensionType = Field(description="Structural form of the tool")
    name: str = Field(description="Display name of the tool")

    # --- Description sources (3 raw + 1 derived) ---
    description: str | None = Field(
        description="Per-item description from metadata enrichment, null if unavailable"
    )
    repo_description: str = Field(description="Repository-level description from GitHub")
    readme_description: str | None = Field(
        default=None,
        description="First non-title paragraph from the repo README, null if unavailable",
    )

    author: str = Field(description="GitHub owner/org login")
    source_url: str = Field(description="Exact GitHub URL (repo or tree path)")
    repo_full_name: str = Field(description="GitHub owner/repo")
    path_in_repo: str | None = Field(default=None, description="Path within repo for in-repo items")

    # --- Discovery provenance (split from the old "identified_from" field) ---
    discovery_source: DiscoverySource = Field(
        default="seed",
        description='"seed" when the repo is listed directly in awesome-seeds.yaml; '
        '"awesome_list" when discovered via a linked awesome README',
    )
    discovery_origin: str = Field(
        default="",
        description="The slug that discovered this item: the repo_full_name itself for "
        "direct seeds, or the awesome repo's full_name for awesome-list discoveries",
    )

    # GitHub metadata inherited from containing repo
    stars: int = Field(default=0, description="Star count of containing repo")
    forks: int = Field(default=0, description="Fork count of containing repo")
    license: str | None = Field(default=None, description="SPDX id of containing repo")
    language: str | None = Field(default=None, description="Primary language of containing repo")
    updated_at: str | None = Field(default=None, description="Repo last push time (ISO8601)")
    created_at: str | None = Field(default=None, description="Repo creation time (ISO8601)")
    topics: list[str] = Field(default_factory=list, description="Repo topics")
    author_followers: int = Field(default=0, description="Owner follower count")
    contributors_count: int = Field(default=0, description="Repo contributor count")

    # Scoring output
    scores: dict[str, float] = Field(
        default_factory=dict, description="Per-dimension score breakdown"
    )
    quality_score: float = Field(default=0.0, description="Weighted composite score 0-100")

    # Metadata and validation
    item_metadata: dict[str, str] = Field(
        default_factory=dict,
        description="All key-value pairs parsed from the item's primary metadata file "
        "(YAML frontmatter for markdown-based types; JSON/TOML for plugin/mcp_server)",
    )
    validation_errors: list[str] = Field(
        default_factory=list,
        description="Human-readable errors from per-type validation rules; "
        "empty list means the item passed all rules",
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_valid(self) -> bool:
        """True iff no per-type validation rule failed."""
        return not self.validation_errors

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_description(self) -> str | None:
        """First available description across all three source fields.

        Priority: ``description`` (per-item enriched) → ``readme_description``
        (path-level README fallback) → ``repo_description`` (coarsest fallback).
        Consumers should prefer this over raw fields; the raw fields are kept
        for auditability.
        """
        if self.description:
            return self.description
        if self.readme_description:
            return self.readme_description
        if self.repo_description:
            return self.repo_description
        return None


class CatalogOutput(BaseModel):
    """Top-level JSON output structure — one file per type."""

    generated_on: str = Field(description="Date stamp YYYY-MM-DD")
    item_type: AgentExtensionType = Field(description="The type this catalog holds")
    total: int = Field(description="Number of items")
    items: list[AgentExtensionItem] = Field(description="All catalog items of this type")
