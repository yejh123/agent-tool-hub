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
        """Check if a checkpoint exists, is within TTL, and is complete.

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
        if not phase_meta.get("complete", True):
            return False
        age = time.time() - phase_meta["timestamp"]
        return age < self._ttl_seconds

    def load(self, phase: str) -> Any:
        """Load cached data for a phase."""
        phase_path = self._cache_dir / f"{phase}.json"
        logger.info(f"Loading checkpoint: {phase}")
        return json.loads(phase_path.read_text(encoding="utf-8"))

    def save(self, phase: str, data: Any) -> None:
        """Save data for a phase with timestamp."""
        phase_path = self._cache_dir / f"{phase}.json"
        self._atomic_write(
            phase_path,
            json.dumps(data, indent=2, ensure_ascii=False, default=str),
        )
        self._update_metadata(phase=phase, complete=True)
        logger.info(f"Saved checkpoint: {phase} ({phase_path.stat().st_size} bytes)")

    def save_partial(self, phase: str, partial_data: dict) -> None:
        """Save partial results for a phase (key-value dict).

        Marks the phase as incomplete in metadata. On pipeline restart,
        load_partial() retrieves these results so the phase can resume
        from where it left off.
        """
        phase_path = self._cache_dir / f"{phase}.json"
        self._atomic_write(
            phase_path,
            json.dumps(partial_data, indent=2, ensure_ascii=False, default=str),
        )
        self._update_metadata(phase=phase, complete=False)

    def load_partial(self, phase: str) -> dict:
        """Load partial results for a phase. Returns empty dict if none exist."""
        phase_path = self._cache_dir / f"{phase}.json"
        if not phase_path.exists():
            return {}
        try:
            data = json.loads(phase_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logger.warning(f"Corrupt partial checkpoint for {phase}, starting fresh")
            return {}
        if not isinstance(data, dict):
            return {}
        logger.info(f"Loaded partial checkpoint: {phase} ({len(data)} items)")
        return data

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
        return json.loads(metadata_path.read_text(encoding="utf-8"))

    def _atomic_write(self, path: Path, content: str) -> None:
        """Write content atomically via tmp file + rename."""
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(content, encoding="utf-8")
        tmp_path.rename(path)

    def _update_metadata(self, phase: str, complete: bool = True) -> None:
        """Update metadata.json with timestamp for a phase."""
        metadata = self._load_metadata()
        metadata[phase] = {"timestamp": time.time(), "complete": complete}
        metadata_path = self._cache_dir / "metadata.json"
        self._atomic_write(metadata_path, json.dumps(metadata, indent=2))

    def cleanup_stale_tmp_files(self) -> None:
        """Remove stale .tmp files left by interrupted atomic writes."""
        if not self._cache_dir.exists():
            return
        for tmp_path in self._cache_dir.glob("*.tmp"):
            logger.warning(f"Removing stale tmp file: {tmp_path}")
            tmp_path.unlink()
