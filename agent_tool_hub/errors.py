"""Exception hierarchy for agent-tool-hub."""


class AgentToolHubError(Exception):
    """Base for all project errors."""


class FetchError(AgentToolHubError):
    """Failure during GitHub API fetches."""


class MetadataParseError(AgentToolHubError):
    """Metadata file found but could not be parsed."""

    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"Failed to parse {path}: {reason}")


class ValidationError(AgentToolHubError):
    """Item fails per-type structural validation."""

    def __init__(self, rule: str, detail: str) -> None:
        self.rule = rule
        self.detail = detail
        super().__init__(f"[{rule}] {detail}")
