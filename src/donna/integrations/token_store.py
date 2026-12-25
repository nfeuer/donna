"""Owner-only storage for OAuth token files."""

from __future__ import annotations

import os
from pathlib import Path

import structlog

logger = structlog.get_logger()


def write_token(path: Path, payload: str) -> None:
    """Write an OAuth token so that only its owner can read it.

    Writes in place rather than via rename because the file may itself be a
    bind mount.

    Args:
        path: Destination token file.
        payload: Serialized credentials JSON.
    """
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        try:
            # The mode above only applies to new files; tighten existing ones.
            os.chmod(path, 0o600)
        except OSError as exc:
            logger.warning("oauth_token_chmod_failed", path=str(path), error=str(exc))
        handle.write(payload)
