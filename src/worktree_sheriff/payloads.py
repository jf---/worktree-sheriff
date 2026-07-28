"""Single-pass worktree payload classification."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple


class PayloadScan(NamedTuple):
    """Disk usage and ignored-payload classification."""

    disk_bytes: int
    allowlisted: tuple[str, ...]
    unknown_ignored: tuple[str, ...]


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


def is_allowlisted_cache(relative: Path) -> bool:
    """Classify a path using the deliberately narrow cache policy."""
    parts = relative.parts
    return bool(
        parts
        and (
            parts[0] in ROOT_CACHE_NAMES
            or "__pycache__" in parts
            or relative.suffix in {".pyc", ".pyo"}
        )
    )


def scan_payload(root: Path, ignored: frozenset[str]) -> PayloadScan:
    """Measure payload and classify ignored paths without following symlinks."""
    total = 0
    allowlisted: set[str] = set()
    unknown: set[str] = set()
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        relative_text = relative.as_posix()
        if path.is_symlink():
            size = path.lstat().st_size
        elif path.is_file():
            size = path.stat().st_size
        else:
            size = 0
        total += size
        if any(
            relative_text == item.rstrip("/")
            or relative_text.startswith(f"{item.rstrip('/')}/")
            for item in ignored
        ):
            target = allowlisted if is_allowlisted_cache(relative) else unknown
            target.add(relative_text)
    return PayloadScan(total, tuple(sorted(allowlisted)), tuple(sorted(unknown)))
