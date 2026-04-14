"""Pipeline checkpointing for crash recovery and incremental runs."""

import json
import shutil
import time
from pathlib import Path
from typing import Any

from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


class PipelineCheckpoint:
    """Save and restore pipeline phase results to disk."""

    def __init__(self, cache_dir: Path, ttl_hours: int = 24):
        self._cache_dir = cache_dir
        self._ttl_seconds = ttl_hours * 3600

    def is_fresh(self, phase: str) -> bool:
        """Check if a checkpoint exists and is within TTL.

        Freshness is TTL-based only. Config/query changes are not tracked;
        use --no-cache to force a full re-run after modifying queries or
        extra-repos.txt.
        """
        phase_path = self._cache_dir / f"{phase}.json"
        if not phase_path.exists():
            return False
        metadata = self._load_metadata()
        phase_meta = metadata.get(phase)
        if phase_meta is None:
            return False
        age = time.time() - phase_meta["timestamp"]
        return age < self._ttl_seconds

    def load(self, phase: str) -> Any:
        """Load cached data for a phase."""
        phase_path = self._cache_dir / f"{phase}.json"
        logger.info(f"Loading checkpoint: {phase}")
        return json.loads(phase_path.read_text())

    def save(self, phase: str, data: Any) -> None:
        """Save data for a phase with timestamp."""
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        phase_path = self._cache_dir / f"{phase}.json"
        phase_path.write_text(json.dumps(data, ensure_ascii=False, default=str))
        self._update_metadata(phase=phase)
        logger.info(f"Saved checkpoint: {phase} ({phase_path.stat().st_size} bytes)")

    def clear(self) -> None:
        """Remove all cached data."""
        if self._cache_dir.exists():
            shutil.rmtree(self._cache_dir)
            logger.info("Cleared all checkpoints")

    def _load_metadata(self) -> dict:
        """Load metadata.json or return empty dict."""
        metadata_path = self._cache_dir / "metadata.json"
        if not metadata_path.exists():
            return {}
        return json.loads(metadata_path.read_text())

    def _update_metadata(self, phase: str) -> None:
        """Update metadata.json with timestamp for a phase."""
        metadata = self._load_metadata()
        metadata[phase] = {"timestamp": time.time()}
        metadata_path = self._cache_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2))
