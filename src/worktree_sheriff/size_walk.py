"""Allocated bytes per directory, rolled up to a fixed depth. Read-only.

Bytes are what the file system allocated (``st_blocks``), as ``du`` counts
them: an APFS clone counts at every path, a hard link once. The walk stays on
the root's device and never follows symbolic links. See ``docs/sizes.md``.
"""

from __future__ import annotations

import stat
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict

from worktree_sheriff.identities import ByteCount

# POSIX ``st_blocks`` counts 512-byte units on every platform Sheriff supports.
STAT_BLOCK_BYTES = 512


class SizeSnapshot(BaseModel):
    """One scan of a root: allocated bytes of every directory down to ``depth``.

    ``nodes`` keys are POSIX paths relative to ``root``; ``""`` is the root.
    A directory's bytes include everything below it, deeper than ``depth`` too.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    tool_version: str
    root: str
    depth: int
    started: datetime
    finished: datetime
    nodes: dict[str, ByteCount]
    unreadable: tuple[str, ...]

    @classmethod
    def build(  # noqa: PLR0913 - one field per argument
        cls,
        *,
        root: Path,
        depth: int,
        started: datetime,
        finished: datetime,
        nodes: dict[str, ByteCount],
        unreadable: tuple[str, ...],
    ) -> Self:
        """Validate a scan's invariants and stamp the tool version.

        Raises:
            ValueError: ``depth`` is not positive, the root has no node, or the
                scan finished before it started.
        """
        if depth < 1:
            raise ValueError(f"depth must be at least 1, got {depth}")
        if "" not in nodes:
            raise ValueError("a scan must measure its root")
        if finished < started:
            raise ValueError("a scan cannot finish before it starts")
        return cls(
            tool_version=version("worktree-sheriff"),
            root=str(root),
            depth=depth,
            started=started,
            finished=finished,
            nodes=nodes,
            unreadable=unreadable,
        )


def _ancestors(relative: tuple[str, ...], depth: int) -> list[str]:
    """Return the measured directories a path at ``relative`` rolls up into."""
    return ["/".join(relative[:end]) for end in range(min(len(relative), depth) + 1)]


def measure_tree(root: Path, *, depth: int) -> SizeSnapshot:
    """Measure allocated bytes below ``root`` per directory down to ``depth``.

    Args:
        root: Directory to measure.
        depth: Deepest directory level recorded; deeper bytes roll up.

    Returns:
        A snapshot; directories that could not be listed are in ``unreadable``.
    """
    if depth < 1:
        raise ValueError(f"depth must be at least 1, got {depth}")
    started = datetime.now(UTC)
    walker = _SizeWalker(root.resolve(), depth)
    for directory, dirnames, filenames in walker.root.walk(on_error=walker.error):
        rollup = _ancestors(directory.relative_to(walker.root).parts, depth)
        for name in rollup:
            walker.totals[name] += 0  # An empty directory still has a node.
        dirnames[:] = [name for name in dirnames if walker.descend(directory / name)]
        for name in filenames:
            size = walker.file_bytes(directory / name)
            for ancestor in rollup:
                walker.totals[ancestor] += size
    return SizeSnapshot.build(
        root=walker.root,
        depth=depth,
        started=started,
        finished=datetime.now(UTC),
        nodes={name: ByteCount(size) for name, size in sorted(walker.totals.items())},
        unreadable=tuple(sorted(walker.unreadable)),
    )


class _SizeWalker:
    """One scan's device boundary, hard-link memory and findings."""

    def __init__(self, root: Path, depth: int) -> None:
        self.root = root
        self.depth = depth
        self.device = root.lstat().st_dev
        self.totals: defaultdict[str, int] = defaultdict(int)
        self.totals[""] = 0
        self.seen_links: set[tuple[int, int]] = set()
        self.unreadable: list[str] = []

    def error(self, error: OSError) -> None:
        """Record a directory that could not be listed."""
        if isinstance(error, FileNotFoundError):
            return  # Removed while the scan ran: nothing left to measure.
        path = Path(str(error.filename))
        self.unreadable.append(path.relative_to(self.root).as_posix())

    def descend(self, path: Path) -> bool:
        """Whether to walk into ``path``: a real directory on the root's device."""
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        return stat.S_ISDIR(info.st_mode) and info.st_dev == self.device

    def file_bytes(self, path: Path) -> int:
        """Allocated bytes of ``path``; zero for a hard link already counted."""
        try:
            info = path.lstat()
        except FileNotFoundError:
            return 0
        if info.st_nlink > 1:
            key = (info.st_dev, info.st_ino)
            if key in self.seen_links:
                return 0
            self.seen_links.add(key)
        return info.st_blocks * STAT_BLOCK_BYTES
