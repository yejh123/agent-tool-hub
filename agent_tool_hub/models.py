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
    REPO = "repo"


class AgentExtensionItem(BaseModel):
    """A single agent tool discovered from GitHub."""

    item_id: str = Field(description="Unique identifier: {source}:{owner/repo}:{path_or_name}")
    item_type: AgentExtensionType = Field(description="Structural form of the tool")
    name: str = Field(description="Display name of the tool")
    description: str = Field(description="Short description of what it does")
    author: str = Field(description="GitHub owner/org login")
    source_url: str = Field(description="Exact GitHub URL (repo or tree path)")
    repo_full_name: str = Field(description="GitHub owner/repo")
    path_in_repo: str | None = Field(default=None, description="Path within repo for in-repo items")

    # GitHub metadata
    stars: int = 0
    forks: int = 0
    license: str | None = None
    language: str | None = None
    updated_at: str | None = None
    created_at: str | None = None
    topics: list[str] = Field(default_factory=list)
    author_followers: int = 0
    contributors_count: int = 0

    # Scoring
    scores: dict[str, float] = Field(
        default_factory=dict, description="Per-dimension score breakdown"
    )
    quality_score: float = Field(default=0.0, description="Weighted composite score 0-100")


class CatalogOutput(BaseModel):
    """Top-level JSON output structure."""

    version: str = Field(description="Date stamp YYYY-MM-DD")
    total: int = Field(description="Number of items")
    item_types: list[str] = Field(description="Distinct item types present")
    items: list[AgentExtensionItem] = Field(description="All catalog items")
