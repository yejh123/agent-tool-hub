"""Logging setup for agent tool hub.

Zero imports from ``agent_tool_hub.*``. Callers pass the log directory
or explicit log file path.
"""

import logging
from datetime import datetime
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name."""
    return logging.getLogger(name)


def setup_logging(
    verbose: bool = False,
    log_dir: Path | None = None,
    log_file: Path | None = None,
) -> None:
    """Configure root logger with console and file handlers.

    If ``log_file`` is given, log to that exact path. Otherwise, if
    ``log_dir`` is given, write to ``{log_dir}/agent_tool_hub_{ts}.log``.
    If neither is given, only the console handler is attached.
    """
    log_level = logging.DEBUG if verbose else logging.INFO

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root_logger.addHandler(console_handler)

    resolved_log_file: Path | None = None
    if log_file is not None:
        resolved_log_file = log_file
    elif log_dir is not None:
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        resolved_log_file = log_dir / f"agent_tool_hub_{timestamp}.log"

    if resolved_log_file is not None:
        resolved_log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(resolved_log_file, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root_logger.addHandler(file_handler)
