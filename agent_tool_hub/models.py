"""Data models for agent tool catalog items."""

from enum import StrEnum

from pydantic import BaseModel, Field


class AgentExtensionType(StrEnum):
    """Structural form of an agent tool."""

    SKILL = "skill"
    SUBAGENT = "subagent"
    COMMAND = "command"
    PLUGIN = "plugin"
    HOOK = "hook"
    MCP_SERVER = "mcp_server"
    REPO = "repo"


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
    description: str = Field(description="Short description of what it does")
    author: str = Field(description="GitHub owner/org login")
    source_url: str = Field(description="Exact GitHub URL (repo or tree path)")
    repo_full_name: str = Field(description="GitHub owner/repo")
    path_in_repo: str | None = Field(
        default=None, description="Path within repo for in-repo items"
    )
    identified_from: str = Field(
        default="direct",
        description="Source awesome repo full_name, or 'direct' for seed-listed repos",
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


class CatalogOutput(BaseModel):
    """Top-level JSON output structure — one file per type."""

    version: str = Field(description="Date stamp YYYY-MM-DD")
    item_type: AgentExtensionType = Field(description="The type this catalog holds")
    total: int = Field(description="Number of items")
    items: list[AgentExtensionItem] = Field(description="All catalog items of this type")
