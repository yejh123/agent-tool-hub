"""Shared utilities for agent tool hub."""

import logging


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name."""
    return logging.getLogger(name)
