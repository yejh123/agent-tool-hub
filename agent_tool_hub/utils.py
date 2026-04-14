"""Shared utilities for agent tool hub."""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name."""
    return logging.getLogger(name)


async def gather_batched(
    coros: list[Coroutine[Any, Any, Any]],
    batch_size: int = 25,
) -> list[Any]:
    """Run coroutines concurrently in batches, filtering out exceptions.

    Returns only successful results. Failed coroutines are logged and skipped,
    matching the existing behavior where fetch functions return None on failure.
    """
    logger = get_logger(__name__)
    successful_results: list[Any] = []
    for batch_start in range(0, len(coros), batch_size):
        batch = coros[batch_start:batch_start + batch_size]
        results = await asyncio.gather(*batch, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                logger.warning(f"Batch task failed: {result}")
            else:
                successful_results.append(result)
    return successful_results
