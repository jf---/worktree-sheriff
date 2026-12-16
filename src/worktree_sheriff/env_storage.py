"""What deleting detached pixi environments would really free.

Pixi clones package files from its cache into each environment, so the sizes
``du`` reports count the same blocks many times.
"""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from stat import S_ISREG
from typing import TYPE_CHECKING

from worktree_sheriff.dupes import first_extent
from worktree_sheriff.envs import env_directories

if TYPE_CHECKING:
    from collections.abc import Iterable

    from worktree_sheriff.envs import PixiStore

# st_blocks is in 512-byte units on every supported system (POSIX stat).
BLOCK = 512
# Bytes. Smaller files are most of the inodes but about 5 % of the space.
MIN_SIZE = 16 * 1024


@dataclass(frozen=True)
class StorageUsage:
    """Storage held by each environment, with shared blocks identified."""

    apparent: dict[str, int]
    block_size: dict[int, int]
    blocks: dict[str, frozenset[int]]
    cached: frozenset[int]

    def freed_by(self, names: Iterable[str]) -> int:
        """Bytes freed by deleting exactly these environments together."""
        selected = set(names)
        kept = self.cached.union(
            *(held for name, held in self.blocks.items() if name not in selected)
        )
        gone = frozenset[int]().union(*(self.blocks[name] for name in selected))
        return sum(self.block_size[block] for block in gone - kept)


def _scan(root: str) -> tuple[int, dict[int, int]]:
    """Return apparent bytes and allocated bytes per distinct storage block.

    A block is named by its first device offset, or by the negated inode where
    the system does not reveal one; hard links are then still recognised.
    """
    apparent = 0
    blocks: dict[int, int] = {}
    for directory, _, names in os.walk(root):
        for name in names:
            path = f"{directory}/{name}"
            status = os.lstat(path)
            size = status.st_blocks * BLOCK
            if size < MIN_SIZE or not S_ISREG(status.st_mode):
                continue
            apparent += size
            extent = first_extent(path)
            block = -status.st_ino if extent is None else extent
            blocks[block] = max(size, blocks.get(block, 0))
    return apparent, blocks


def measure(store: PixiStore) -> StorageUsage:
    """Scan every environment and the package caches they share storage with.

    Args:
        store: Pixi's storage locations.

    Returns:
        Usage that answers what any selection would free. Files below 16 KiB
        are not counted.
    """
    envs = env_directories(store)
    caches = tuple(
        path
        for path in store.cache_dir.iterdir()
        if path.is_dir() and path != store.env_root
    )
    with ProcessPoolExecutor() as pool:
        scans = list(pool.map(_scan, map(str, (*envs, *caches))))
    env_scans = {
        env.name: scan for env, scan in zip(envs, scans[: len(envs)], strict=True)
    }
    block_size: dict[int, int] = {}
    for _, blocks in scans:
        block_size.update(blocks)
    return StorageUsage(
        apparent={name: apparent for name, (apparent, _) in env_scans.items()},
        block_size=block_size,
        blocks={name: frozenset(blocks) for name, (_, blocks) in env_scans.items()},
        cached=frozenset[int]().union(*(blocks for _, blocks in scans[len(envs) :])),
    )
