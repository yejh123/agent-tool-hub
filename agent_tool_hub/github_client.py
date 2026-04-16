"""Async GitHub API client with rate limiting."""

import asyncio
import os
import re
import subprocess
import time
from urllib.parse import quote_plus

import httpx

from agent_tool_hub.config import (
    API_BASE,
    CORE_RATE_LIMIT_BUFFER,
    DEFAULT_RETRY_AFTER_SECONDS,
    GITHUB_API_VERSION,
    MAX_CONCURRENT_REQUESTS,
    MAX_PAGES_PER_QUERY,
    MAX_RETRIES,
    REQUEST_TIMEOUT_SECONDS,
    SEARCH_DELAY_SECONDS,
    SEARCH_PER_PAGE,
    SEARCH_RATE_LIMIT_BUFFER,
)
from agent_tool_hub.utils import get_logger

logger = get_logger(__name__)


def resolve_token() -> str:
    """Resolve GitHub token from env or gh CLI."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    try:
        result = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True)
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise RuntimeError(
            "GITHUB_TOKEN env var not set and 'gh auth token' failed. "
            "Set GITHUB_TOKEN or install/authenticate the GitHub CLI."
        ) from exc


class GitHubClient:
    """Async GitHub API client with rate limit tracking."""

    def __init__(self, token: str):
        self.token = token
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        }
        self._core_remaining: int | None = None
        self._core_reset: float | None = None
        self._search_remaining: int | None = None
        self._search_reset: float | None = None
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    def build_search_url(self, query: str, page: int = 1) -> str:
        """Build a GitHub search/repositories URL."""
        encoded = quote_plus(query)
        return (
            f"{API_BASE}/search/repositories"
            f"?q={encoded}&per_page={SEARCH_PER_PAGE}&page={page}&sort=stars&order=desc"
        )

    def parse_repo_data(self, raw: dict) -> dict:
        """Extract relevant fields from a raw GitHub repo API response."""
        license_info = raw.get("license")
        return {
            "full_name": raw["full_name"],
            "name": raw["name"],
            "description": raw.get("description") or "",
            "html_url": raw["html_url"],
            "stars": raw.get("stargazers_count", 0),
            "forks": raw.get("forks_count", 0),
            "license": license_info.get("spdx_id") if license_info else None,
            "language": raw.get("language"),
            "topics": raw.get("topics", []),
            "updated_at": raw.get("updated_at") or raw.get("pushed_at"),
            "created_at": raw.get("created_at"),
            "owner_login": raw["owner"]["login"],
            "default_branch": raw.get("default_branch") or "main",
        }

    async def _check_rate_limit(self, is_search: bool = False) -> None:
        """Sleep if we're close to the rate limit."""
        # WHY separate pools: GitHub has two independent rate limit pools.
        # Search API: 30 requests/min. Core API: 5000 requests/hr.
        # We track each separately via the X-RateLimit-Resource header.
        # Buffer of 2 for search (tight pool), 50 for core (large pool).
        # The `+ 1` second on sleep adds a guard buffer so we don't
        # fire a request at the exact reset second and get 403'd.
        if is_search:
            remaining = self._search_remaining
            reset = self._search_reset
            buffer = SEARCH_RATE_LIMIT_BUFFER
        else:
            remaining = self._core_remaining
            reset = self._core_reset
            buffer = CORE_RATE_LIMIT_BUFFER
        if remaining is not None and remaining < buffer:
            wait = max(0, (reset or 0) - time.time()) + 1
            logger.warning(f"Rate limit low ({remaining}), sleeping {wait:.0f}s")
            await asyncio.sleep(wait)

    def _update_rate_limit(self, response: httpx.Response) -> None:
        """Update rate limit tracking from response headers."""
        remaining = response.headers.get("X-RateLimit-Remaining")
        reset = response.headers.get("X-RateLimit-Reset")
        resource = response.headers.get("X-RateLimit-Resource", "core")
        if remaining is not None:
            if resource == "search":
                self._search_remaining = int(remaining)
            else:
                self._core_remaining = int(remaining)
        if reset is not None:
            if resource == "search":
                self._search_reset = float(reset)
            else:
                self._core_reset = float(reset)

    async def get(
        self, url: str, client: httpx.AsyncClient, is_search: bool = False
    ) -> httpx.Response | None:
        """Make a rate-limited GET request. Returns None on 404."""
        async with self._semaphore:
            await self._check_rate_limit(is_search=is_search)
            for attempt in range(MAX_RETRIES):
                try:
                    response = await client.get(
                        url, headers=self.headers, timeout=REQUEST_TIMEOUT_SECONDS
                    )
                    self._update_rate_limit(response)
                    if response.status_code == 404:
                        return None
                    if response.status_code == 429:
                        retry_after = int(
                            response.headers.get("Retry-After", str(DEFAULT_RETRY_AFTER_SECONDS))
                        )
                        logger.warning(f"429 Rate limited, sleeping {retry_after}s: {url}")
                        await asyncio.sleep(retry_after)
                        continue
                    if response.status_code == 403:
                        remaining = response.headers.get("X-RateLimit-Remaining")
                        if remaining == "0":
                            reset = float(response.headers.get("X-RateLimit-Reset", "0"))
                            wait = max(0, reset - time.time()) + 1
                            logger.warning(f"Rate limit exhausted, sleeping {wait:.0f}s: {url}")
                            await asyncio.sleep(wait)
                            continue
                        logger.warning(f"403 Forbidden (not rate limit): {url}")
                        return None
                    response.raise_for_status()
                    return response
                except (httpx.TimeoutException, httpx.ConnectError) as exc:
                    backoff = 2 ** (attempt + 1)
                    if attempt < MAX_RETRIES - 1:
                        logger.warning(
                            f"Transient error for {url}, "
                            f"retrying in {backoff}s (attempt {attempt + 1}/{MAX_RETRIES}): {exc}"
                        )
                        await asyncio.sleep(backoff)
                    else:
                        logger.warning(f"All retries failed for {url}: {exc}")
                        return None
                except httpx.HTTPError as exc:
                    logger.warning(f"HTTP error for {url}: {exc}")
                    return None
            return None

    async def search_repos(self, query: str, client: httpx.AsyncClient) -> list[dict]:
        """Search GitHub repos. Returns parsed repo dicts across all pages."""
        all_repos = []
        for page in range(1, MAX_PAGES_PER_QUERY + 1):
            url = self.build_search_url(query=query, page=page)
            response = await self.get(url, client=client, is_search=True)
            if response is None:
                break
            search_json = response.json()
            items = search_json.get("items", [])
            if not items:
                break
            for raw in items:
                all_repos.append(self.parse_repo_data(raw))
            if len(items) < SEARCH_PER_PAGE:
                break
            await asyncio.sleep(SEARCH_DELAY_SECONDS)
        return all_repos

    async def fetch_repo(self, full_name: str, client: httpx.AsyncClient) -> dict | None:
        """Fetch a single repo's metadata."""
        url = f"{API_BASE}/repos/{full_name}"
        response = await self.get(url, client=client)
        if response is None:
            return None
        return self.parse_repo_data(response.json())

    async def fetch_tree(self, full_name: str, client: httpx.AsyncClient) -> list[dict] | None:
        """Fetch the full Git tree (recursive) for a repo's default branch."""
        url = f"{API_BASE}/repos/{full_name}/git/trees/HEAD?recursive=1"
        response = await self.get(url, client=client)
        if response is None:
            return None
        return response.json().get("tree", [])

    async def fetch_readme(self, full_name: str, client: httpx.AsyncClient) -> str | None:
        """Fetch a repo's README content as text."""
        url = f"{API_BASE}/repos/{full_name}/readme"
        async with self._semaphore:
            await self._check_rate_limit()
            try:
                response = await client.get(
                    url,
                    headers={**self.headers, "Accept": "application/vnd.github.raw+json"},
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
                self._update_rate_limit(response)
                if response.status_code != 200:
                    return None
                return response.text
            except httpx.HTTPError as exc:
                logger.warning(f"HTTP error fetching README for {full_name}: {exc}")
                return None

    async def fetch_raw_file(
        self, full_name: str, path: str, ref: str, client: httpx.AsyncClient
    ) -> str | None:
        """Fetch the raw body of ``path`` at ``ref`` in ``full_name``.

        Used primarily to read ``.claude-plugin/marketplace.json`` so the
        plugin identifier can expand marketplace entries.
        """
        from urllib.parse import quote

        encoded = quote(path, safe="/")
        url = f"{API_BASE}/repos/{full_name}/contents/{encoded}?ref={ref}"
        async with self._semaphore:
            await self._check_rate_limit()
            try:
                response = await client.get(
                    url,
                    headers={**self.headers, "Accept": "application/vnd.github.raw+json"},
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
                self._update_rate_limit(response)
                if response.status_code != 200:
                    return None
                return response.text
            except httpx.HTTPError as exc:
                logger.warning(f"HTTP error fetching {path} in {full_name}: {exc}")
                return None

    async def fetch_user(self, username: str, client: httpx.AsyncClient) -> dict | None:
        """Fetch a GitHub user's profile (for followers count)."""
        url = f"{API_BASE}/users/{username}"
        response = await self.get(url, client=client)
        if response is None:
            return None
        user_json = response.json()
        return {
            "login": user_json.get("login"),
            "followers": user_json.get("followers", 0),
        }

    async def fetch_contributors_count(self, full_name: str, client: httpx.AsyncClient) -> int:
        """Fetch contributor count for a repo (first page, per_page=1, check Link header)."""
        # WHY per_page=1: We don't need the contributor data, just the count.
        # GitHub's Link header includes `page=N` for the last page — that N
        # equals the total contributor count. This avoids fetching all pages.
        url = f"{API_BASE}/repos/{full_name}/contributors?per_page=1&anon=true"
        response = await self.get(url, client=client)
        if response is None:
            return 0
        link = response.headers.get("Link", "")
        if 'rel="last"' in link:
            match = re.search(r'page=(\d+)>; rel="last"', link)
            if match:
                return int(match.group(1))
        return len(response.json())
