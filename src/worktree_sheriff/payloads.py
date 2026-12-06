"""Regenerable-cache policy for ignored payload."""

from __future__ import annotations

from pathlib import PurePath, PurePosixPath

ROOT_CACHE_NAMES = frozenset(
    {
        ".hypothesis",
        ".mypy_cache",
        ".pixi",
        ".pytest_cache",
        ".ruff_cache",
        ".testmondata",
    }
)
CACHE_SUFFIXES = frozenset({".pyc", ".pyo"})


def is_allowlisted_cache(relative: PurePath | str) -> bool:
    """Classify a worktree-relative path using the deliberately narrow cache policy.

    Args:
        relative: POSIX path relative to the worktree root; a trailing ``/``
            marks a directory and is ignored.

    Returns:
        Whether the path is a regenerable cache. Every path below an
        allowlisted directory is itself allowlisted.
    """
    text = relative.as_posix() if isinstance(relative, PurePath) else relative
    parts = [part for part in text.split("/") if part]
    return bool(
        parts
        and (
            parts[0] in ROOT_CACHE_NAMES
            or "__pycache__" in parts
            or PurePosixPath(parts[-1]).suffix in CACHE_SUFFIXES
        )
    )
