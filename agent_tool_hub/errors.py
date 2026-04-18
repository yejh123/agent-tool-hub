"""Exception hierarchy for agent-tool-hub.

Catch-specific, not catch-all. Each exception pinpoints one failure mode
so calling code can decide whether to retry, fall back, warn, or abort.

```
AgentToolHubError
├── SeedsError             # bad seeds/awesome-seeds.yaml
├── FetchError             # GitHub API call failed
│   └── RateLimitExhausted # hard 403/429 after retry budget
├── CheckpointError
│   └── CheckpointCorruption   # cache JSON unreadable/schema-mismatched
├── MetadataParseError     # per-item metadata file (SKILL.md, plugin.json, ...)
└── ValidationError        # per-type validation rule failed
```
"""

from pathlib import Path


class AgentToolHubError(Exception):
    """Base for all project errors."""


class SeedsError(AgentToolHubError):
    """seeds/awesome-seeds.yaml is malformed, unreadable, or missing required keys."""

    def __init__(self, path: Path | str, reason: str) -> None:
        self.path = str(path)
        self.reason = reason
        super().__init__(f"seeds file {self.path}: {reason}")


class FetchError(AgentToolHubError):
    """Failure during a GitHub API fetch."""

    def __init__(self, url: str, reason: str) -> None:
        self.url = url
        self.reason = reason
        super().__init__(f"fetch {url}: {reason}")


class RateLimitExhausted(FetchError):
    """GitHub rate limit hit and retry budget is spent.

    Raised only when the client gives up waiting (e.g. reset is > retry budget
    away). Callers typically abort the current phase and leave partial
    checkpoints for the next run to resume.
    """


class CheckpointError(AgentToolHubError):
    """Base for checkpoint read/write failures."""


class CheckpointCorruption(CheckpointError):
    """A checkpoint JSON exists but is unreadable or schema-mismatched.

    The caller should warn, treat the phase as empty, and proceed as if no
    checkpoint existed — rather than crashing the whole run.
    """

    def __init__(self, path: Path | str, reason: str) -> None:
        self.path = str(path)
        self.reason = reason
        super().__init__(f"checkpoint {self.path}: {reason}")


class MetadataParseError(AgentToolHubError):
    """A per-item metadata file (SKILL.md, plugin.json, package.json, ...) is
    unparseable."""

    def __init__(self, path: str, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"metadata {path}: {reason}")


class ValidationError(AgentToolHubError):
    """Item fails a per-type structural validation rule."""

    def __init__(self, rule: str, detail: str) -> None:
        self.rule = rule
        self.detail = detail
        super().__init__(f"[{rule}] {detail}")
