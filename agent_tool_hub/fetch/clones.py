"""Local git clones as an alternative file source, avoiding the GitHub API.

Why clone locally: the enrichment phase issues one ``/contents/{path}``
API call per candidate metadata file, and most of them 404. That drains
the 5000/hr rate limit without producing useful data. Cloning the
handful of repos that actually produced items lets the enrichers read
files from disk in O(1), with zero API cost.

Design:
* ``LocalRepoStore`` is a dumb registry of ``slug → clone_dir``.
* ``clone_repos_parallel`` populates it by shelling out to ``git clone
  --depth 1`` in a bounded pool.
* Reads go through ``LocalRepoStore.read_file``. A miss (unregistered
  slug OR file not present) returns ``None`` so callers can fall back
  to the API.
* A stale-clone TTL is enforced at clone time; at read time we trust
  whatever is already on disk.

Nothing in this module touches the GitHub API client. The fallback
wiring lives in the enrich modules.
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from agent_tool_hub.models import RepoMetadata
from agent_tool_hub.utils.logging import get_logger

logger = get_logger(__name__)

_INDEX_FILENAME = "index.json"


@dataclass
class LocalRepoStore:
    """In-memory registry mapping ``owner/repo`` → local clone directory.

    File reads return ``None`` on miss, letting callers fall back to
    API-based fetching.
    """

    base_dir: Path
    _registry: dict[str, Path] = field(default_factory=dict)

    def register(self, slug: str, local_path: Path) -> None:
        """Record that ``slug`` has been cloned to ``local_path``."""
        self._registry[slug] = local_path

    def registered_slugs(self) -> list[str]:
        """Return all slugs currently in the registry (sorted for determinism)."""
        return sorted(self._registry.keys())

    def __contains__(self, slug: str) -> bool:
        """Support ``slug in store`` for fast O(1) membership checks."""
        return slug in self._registry

    def read_file(self, slug: str, path: str) -> str | None:
        """Return the file content under ``{clone_dir}/{path}`` or ``None``.

        Returns ``None`` if:
        * slug is not registered,
        * the resolved path escapes the clone dir,
        * the file doesn't exist,
        * the file can't be decoded as UTF-8.
        """
        clone_dir = self._registry.get(slug)
        if clone_dir is None:
            return None
        target = (clone_dir / path).resolve()
        try:
            target.relative_to(clone_dir.resolve())
        except ValueError:
            # Path tried to escape the clone dir.
            logger.warning(f"refusing path escape: {slug} {path}")
            return None
        if not target.is_file():
            return None
        try:
            return target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            logger.debug(f"read_file failed for {slug}:{path}: {exc}")
            return None

    def scan_tree(self, slug: str) -> list[dict] | None:
        """Enumerate blob entries under the clone, in GitHub-API-compatible shape.

        Returns a list of ``{"path": str, "type": "blob"}`` dicts or
        ``None`` if the slug isn't registered. Skips the ``.git``
        metadata directory.
        """
        clone_dir = self._registry.get(slug)
        if clone_dir is None:
            return None
        entries: list[dict] = []
        for sub in clone_dir.rglob("*"):
            if not sub.is_file():
                continue
            try:
                rel = sub.relative_to(clone_dir)
            except ValueError:
                continue
            rel_str = rel.as_posix()
            if rel_str.startswith(".git/") or rel_str == ".git":
                continue
            entries.append({"path": rel_str, "type": "blob"})
        return entries


def scan_existing_clones(
    base_dir: Path,
    ttl_hours: int = 24,
) -> LocalRepoStore:
    """Walk ``base_dir/{owner}/{repo}`` and register clones still in TTL.

    Used at pipeline startup to reuse clones from a previous run before
    tree-fetch or enrich phases start — so those phases can read locally
    instead of calling the API.
    """
    store = LocalRepoStore(base_dir=base_dir)
    if not base_dir.is_dir():
        return store

    ttl_seconds = ttl_hours * 3600
    now = time.time()
    fresh = 0
    stale = 0
    for owner_dir in base_dir.iterdir():
        if not owner_dir.is_dir():
            continue
        for repo_dir in owner_dir.iterdir():
            if not repo_dir.is_dir():
                continue
            index_path = repo_dir / _INDEX_FILENAME
            if not index_path.is_file():
                continue
            try:
                meta = json.loads(index_path.read_text(encoding="utf-8"))
                age = now - float(meta.get("cloned_at", 0))
            except (json.JSONDecodeError, ValueError, OSError) as exc:
                logger.debug(f"skipping unreadable clone index {index_path}: {exc}")
                continue
            if age >= ttl_seconds:
                stale += 1
                continue
            slug = f"{owner_dir.name}/{repo_dir.name}"
            store.register(slug=slug, local_path=repo_dir)
            fresh += 1
    logger.info(f"scanned existing clones in {base_dir}: fresh={fresh}, stale={stale}")
    return store


async def _run_git(args: list[str], cwd: Path | None = None) -> tuple[int, str]:
    """Run a git subprocess, returning (returncode, combined_output)."""
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out.decode("utf-8", errors="replace")


async def _clone_one(
    slug: str,
    branch: str,
    base_dir: Path,
    ttl_seconds: int,
    now: float,
) -> tuple[str, Path | None, str]:
    """Clone (or refresh) a single repo. Returns (slug, local_path, status).

    status is one of: "cloned", "refreshed", "cached", "failed".
    """
    target_dir = base_dir / slug
    index_path = target_dir / _INDEX_FILENAME

    # Already cloned and within TTL → cached
    if target_dir.is_dir() and index_path.is_file():
        try:
            meta = json.loads(index_path.read_text(encoding="utf-8"))
            age = now - float(meta.get("cloned_at", 0))
            if age < ttl_seconds:
                return slug, target_dir, "cached"
        except (json.JSONDecodeError, ValueError, OSError):
            # Corrupt index; fall through to re-clone
            pass

    url = f"https://github.com/{slug}.git"

    if target_dir.is_dir():
        # Refresh existing clone
        rc1, out1 = await _run_git(
            ["fetch", "--depth", "1", "origin", branch], cwd=target_dir
        )
        rc2, out2 = await _run_git(
            ["reset", "--hard", f"origin/{branch}"], cwd=target_dir
        )
        if rc1 != 0 or rc2 != 0:
            logger.warning(
                f"clone refresh failed for {slug}: fetch={rc1} reset={rc2} "
                f"| {out1[-200:]} {out2[-200:]}"
            )
            return slug, None, "failed"
        status = "refreshed"
    else:
        # Fresh clone
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        rc, out = await _run_git(
            [
                "clone",
                "--depth",
                "1",
                "--single-branch",
                "--branch",
                branch,
                url,
                str(target_dir),
            ]
        )
        if rc != 0:
            logger.warning(f"clone failed for {slug}: rc={rc} | {out[-200:]}")
            return slug, None, "failed"
        status = "cloned"

    try:
        index_path.write_text(
            json.dumps({"slug": slug, "branch": branch, "cloned_at": now}, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.debug(f"could not write index for {slug}: {exc}")

    return slug, target_dir, status


async def clone_repos_parallel(
    slugs: list[str],
    repos: dict[str, RepoMetadata],
    base_dir: Path,
    max_parallel: int = 20,
    ttl_hours: int = 24,
) -> LocalRepoStore:
    """Clone ``slugs`` in parallel, returning a populated LocalRepoStore.

    * ``repos`` provides ``default_branch`` per slug.
    * ``max_parallel`` bounds concurrent git subprocesses.
    * Already-cloned repos within ``ttl_hours`` are treated as cached.
    * Failed clones are skipped (not registered); callers should fall
      back to the API for those slugs.
    """
    base_dir.mkdir(parents=True, exist_ok=True)
    store = LocalRepoStore(base_dir=base_dir)
    if not slugs:
        return store

    ttl_seconds = ttl_hours * 3600
    now = time.time()
    sem = asyncio.Semaphore(max_parallel)

    async def _one_with_sem(slug: str) -> tuple[str, Path | None, str]:
        async with sem:
            repo = repos.get(slug)
            branch = repo.default_branch if repo else "main"
            return await _clone_one(
                slug=slug,
                branch=branch,
                base_dir=base_dir,
                ttl_seconds=ttl_seconds,
                now=now,
            )

    logger.info(f"cloning {len(slugs)} repos into {base_dir} (parallel={max_parallel})")
    results = await asyncio.gather(*(_one_with_sem(s) for s in slugs))

    counts: dict[str, int] = {}
    for slug, local_path, status in results:
        counts[status] = counts.get(status, 0) + 1
        if local_path is not None:
            store.register(slug=slug, local_path=local_path)

    logger.info(
        "clone results: "
        + ", ".join(f"{s}={n}" for s, n in sorted(counts.items()))
    )
    return store
