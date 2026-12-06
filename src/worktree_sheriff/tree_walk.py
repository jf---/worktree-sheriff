"""One traversal of a worktree: untracked paths, ignored payload, and bytes.

The walk is pure: repository semantics arrive as callbacks, so the module
neither imports nor interprets Dulwich.
"""

from __future__ import annotations

import os
import stat
import unicodedata
from collections.abc import Callable
from typing import NamedTuple

from worktree_sheriff.payloads import is_allowlisted_cache


class TreeRules(NamedTuple):
    """Repository semantics a traversal needs, as plain callbacks.

    ``is_ignored`` receives directories with a trailing ``/``, as Dulwich
    expects. ``holds_tracked`` says whether a directory holds a tracked path
    at any depth; an excluded directory that does is descended, as Git does.
    """

    is_tracked: Callable[[str], bool]
    is_ignored: Callable[[str], bool]
    gitlinks: frozenset[str]
    holds_tracked: Callable[[str], bool]


class TreeWalk(NamedTuple):
    """Everything one traversal learns about a worktree."""

    untracked: tuple[str, ...]
    allowlisted: tuple[str, ...]
    unknown_ignored: tuple[str, ...]
    disk_bytes: int


def _entry_bytes(entry: os.DirEntry[str]) -> int:
    """Bytes of a regular file or symbolic link; zero for anything else."""
    try:
        info = entry.stat(follow_symlinks=False)
    except FileNotFoundError:
        return 0
    if stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
        return info.st_size
    return 0


def tree_bytes(path: str) -> int:
    """Measure a directory without following symbolic links.

    Args:
        path: Directory to measure.

    Returns:
        Bytes of all regular files and links below ``path``.
    """
    total = 0
    pending = [path]
    while pending:
        try:
            entries = os.scandir(pending.pop())
        except FileNotFoundError:
            continue
        with entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
                else:
                    total += _entry_bytes(entry)
    return total


def _is_nested_repository(path: str) -> bool:
    return os.path.lexists(f"{path}/.git")


def tracked_directories(paths: frozenset[str]) -> frozenset[str]:
    """Return every directory that holds a tracked path at any depth.

    Args:
        paths: Tracked POSIX paths relative to the worktree root.

    Returns:
        Relative directory paths without a trailing ``/``.
    """
    directories: set[str] = set()
    for path in paths:
        parts = path.split("/")
        directories.update("/".join(parts[:end]) for end in range(1, len(parts)))
    return frozenset(directories)


class _Walker:
    """One traversal's callbacks and accumulated findings."""

    def __init__(self, rules: TreeRules) -> None:
        self.is_tracked = rules.is_tracked
        self.is_ignored = rules.is_ignored
        self.gitlinks = rules.gitlinks
        self.holds_tracked = rules.holds_tracked
        self.pending: list[tuple[str, str, bool]] = []
        self.untracked: list[str] = []
        self.allowlisted: list[str] = []
        self.unknown: list[str] = []
        self.total = 0

    def _ignored(self, relative: str) -> None:
        target = self.allowlisted if is_allowlisted_cache(relative) else self.unknown
        target.append(relative)

    def directory(self, relative: str, path: str, *, excluded: bool) -> None:
        if relative in self.gitlinks:
            self.total += tree_bytes(path)
        elif excluded or self.is_ignored(f"{relative}/"):
            # Git still descends to reach tracked files; every untracked path
            # below an excluded directory is itself excluded.
            if self.holds_tracked(relative):
                self.pending.append((relative, path, True))
            else:
                self.total += tree_bytes(path)
                self._ignored(f"{relative}/")
        elif _is_nested_repository(path):
            self.total += tree_bytes(path)
            self.untracked.append(f"{relative}/")
        else:
            self.pending.append((relative, path, False))

    def file(self, relative: str, entry: os.DirEntry[str], *, excluded: bool) -> None:
        self.total += _entry_bytes(entry)
        if self.is_tracked(relative):
            return
        if excluded or self.is_ignored(relative):
            self._ignored(relative)
        else:
            self.untracked.append(relative)

    def result(self) -> TreeWalk:
        return TreeWalk(
            tuple(sorted(self.untracked)),
            tuple(sorted(self.allowlisted)),
            tuple(sorted(self.unknown)),
            self.total,
        )


def walk_tree(
    root: str,
    rules: TreeRules,
    *,
    precompose_unicode: bool = False,
) -> TreeWalk:
    """Classify every path below a worktree root in a single pass.

    Ignored directories are recorded as one entry ending in ``/`` and walked
    only to count bytes, matching Git, which never re-includes a path below an
    excluded directory. Submodule checkouts are counted but not classified.
    An untracked nested repository is one untracked entry. Symbolic links are
    entries in their own right and are never followed or resolved.

    Args:
        root: Worktree root.
        rules: Index membership, ignore rules, and submodule paths.
        precompose_unicode: Normalise names to NFC, as ``core.precomposeunicode``
            asks.

    Returns:
        Untracked paths, ignored payload split by cache policy, and bytes.
    """
    walker = _Walker(rules)
    walker.pending.append(("", root, False))
    while walker.pending:
        parent, directory, excluded = walker.pending.pop()
        try:
            entries = os.scandir(directory)
        except FileNotFoundError:
            continue
        with entries:
            for entry in entries:
                if not parent and entry.name == ".git":
                    if not entry.is_dir(follow_symlinks=False):
                        walker.total += _entry_bytes(entry)
                    continue
                name = (
                    unicodedata.normalize("NFC", entry.name)
                    if precompose_unicode
                    else entry.name
                )
                relative = f"{parent}/{name}" if parent else name
                if entry.is_dir(follow_symlinks=False):
                    walker.directory(relative, entry.path, excluded=excluded)
                else:
                    walker.file(relative, entry, excluded=excluded)
    return walker.result()
