"""Read-only report of identical files across a repository's checkouts.

Nothing here writes: files are opened read-only, fclones only groups, and the
extent query is a read-only ``fcntl``. See ``docs/dupes.md``.
"""

from __future__ import annotations

import fcntl
import os
import struct
import sys
from collections.abc import Callable
from pathlib import Path
from shutil import which
from subprocess import run

from pydantic import BaseModel, ConfigDict

from worktree_sheriff.dulwich_adapter import linked_worktrees, open_repository
from worktree_sheriff.errors import DupesToolError

# <sys/fcntl.h>: F_LOG2PHYS_EXT maps a file offset to a device offset (Darwin).
F_LOG2PHYS_EXT = 65
LOG2PHYS = struct.Struct("=Iqq")  # l2p_flags, l2p_contigbytes, l2p_devoffset
EXCLUDES = ("**/.git/**",)

ExtentReader = Callable[[str], int | None]


class FclonesGroup(BaseModel):
    """One group of fclones ``--format json`` output."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    file_len: int
    files: tuple[str, ...]


class FclonesReport(BaseModel):
    """The parts of fclones ``--format json`` output Sheriff reads."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    groups: tuple[FclonesGroup, ...]


class ReportModel(BaseModel):
    """Base contract for report output."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class DuplicateGroup(ReportModel):
    """One set of byte-identical files."""

    size: int
    paths: tuple[str, ...]
    canonical: str
    reclaimable: int
    shared: int


class CheckoutShare(ReportModel):
    """Reclaimable bytes held by one checkout's redundant copies."""

    checkout: str
    reclaimable: int


class DupesReport(ReportModel):
    """Duplicate payload of one repository's checkouts."""

    repository: str
    checkouts: tuple[str, ...]
    min_size: str
    sharing_known: bool
    redundant_bytes: int
    shared_bytes: int
    reclaimable_bytes: int
    per_checkout: tuple[CheckoutShare, ...]
    groups: tuple[DuplicateGroup, ...]


def first_extent(path: str) -> int | None:
    """Return the device offset of a file's first byte, where the OS exposes it.

    Copies that are clones of one another share their first extent. Only
    Darwin answers; elsewhere, and for files that cannot be queried, the
    result is ``None``.

    Args:
        path: Regular file to query.

    Returns:
        Device offset, or ``None`` when unknown.
    """
    if sys.platform != "darwin":
        return None
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        reply = fcntl.fcntl(descriptor, F_LOG2PHYS_EXT, LOG2PHYS.pack(0, 1, 0))
    except OSError:
        return None
    finally:
        os.close(descriptor)
    return int(LOG2PHYS.unpack(reply)[2])


def repository_checkouts(repository: Path) -> tuple[Path, ...]:
    """Return the primary checkout followed by existing linked worktrees.

    Args:
        repository: Primary checkout.

    Returns:
        Canonical checkout roots.
    """
    repo = open_repository(repository.resolve())
    try:
        linked = tuple(
            Path(info.path).resolve()
            for info in linked_worktrees(repo)
            if Path(info.path).is_dir()
        )
    finally:
        repo.close()
    return (repository.resolve(), *linked)


def _scan_roots(checkouts: tuple[Path, ...]) -> tuple[Path, ...]:
    """Drop checkouts nested in another; fclones reaches them through it."""
    return tuple(
        checkout
        for checkout in checkouts
        if not any(
            other != checkout and checkout.is_relative_to(other) for other in checkouts
        )
    )


def group_identical(roots: tuple[Path, ...], min_size: str) -> tuple[FclonesGroup, ...]:
    """Group byte-identical files below ``roots`` with fclones.

    Args:
        roots: Directories to scan.
        min_size: Smallest file size considered, in fclones units.

    Returns:
        Groups of identical files.
    """
    executable = which("fclones")
    if executable is None:
        raise DupesToolError("dupes needs fclones on PATH: brew install fclones")
    excludes = [argument for pattern in EXCLUDES for argument in ("--exclude", pattern)]
    result = run(  # noqa: S603 - resolved executable, fixed arguments
        [
            executable,
            "group",
            *map(str, roots),
            "--hidden",
            "--no-ignore",
            "--one-fs",
            *excludes,
            "--min",
            min_size,
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise DupesToolError(f"fclones failed: {result.stderr.strip()}")
    return FclonesReport.model_validate_json(result.stdout).groups


def _owner(path: str, checkouts: tuple[Path, ...]) -> Path:
    """Return the innermost checkout containing ``path``."""
    candidate = Path(path)
    return max(
        (checkout for checkout in checkouts if candidate.is_relative_to(checkout)),
        key=lambda checkout: len(checkout.parts),
    )


def classify_group(
    size: int,
    paths: tuple[str, ...],
    checkouts: tuple[Path, ...],
    extent_of: ExtentReader,
) -> tuple[DuplicateGroup, dict[Path, int], bool]:
    """Split a group into reclaimable and already-shared copies.

    The canonical copy is the primary checkout's, else the first sorted path.
    A copy is reclaimable unless its first extent equals one already counted.

    Args:
        size: Size of every file in the group.
        paths: Identical files.
        checkouts: Primary checkout first, then linked worktrees.
        extent_of: First-extent reader.

    Returns:
        The group, reclaimable bytes per checkout, and whether every extent
        was known.
    """
    ordered = tuple(sorted(paths))
    primary = checkouts[0]
    canonical = next(
        (path for path in ordered if _owner(path, checkouts) == primary),
        ordered[0],
    )
    extents = {path: extent_of(path) for path in ordered}
    known = all(extent is not None for extent in extents.values())
    canonical_extent = extents[canonical]
    seen: set[int] = set() if canonical_extent is None else {canonical_extent}
    per_checkout: dict[Path, int] = {}
    reclaimable = 0
    for path in ordered:
        if path == canonical:
            continue
        extent = extents[path]
        if extent is not None and extent in seen:
            continue
        if extent is not None:
            seen.add(extent)
        reclaimable += size
        owner = _owner(path, checkouts)
        per_checkout[owner] = per_checkout.get(owner, 0) + size
    redundant = size * (len(ordered) - 1)
    group = DuplicateGroup(
        size=size,
        paths=ordered,
        canonical=canonical,
        reclaimable=reclaimable,
        shared=redundant - reclaimable,
    )
    return group, per_checkout, known


def report_duplicates(
    repository: Path,
    *,
    min_size: str = "64KiB",
    extent_of: ExtentReader = first_extent,
) -> DupesReport:
    """Report identical files across a repository's checkouts without changing any.

    Args:
        repository: Primary checkout.
        min_size: Smallest file size considered, in fclones units.
        extent_of: First-extent reader.

    Returns:
        Duplicate payload, largest reclaimable groups first.
    """
    checkouts = repository_checkouts(repository)
    groups: list[DuplicateGroup] = []
    totals: dict[Path, int] = {}
    sharing_known = True
    for raw in group_identical(_scan_roots(checkouts), min_size):
        group, per_checkout, known = classify_group(
            raw.file_len,
            raw.files,
            checkouts,
            extent_of,
        )
        groups.append(group)
        sharing_known &= known
        for checkout, size in per_checkout.items():
            totals[checkout] = totals.get(checkout, 0) + size
    groups.sort(key=lambda group: (-group.reclaimable, group.canonical))
    redundant = sum(group.size * (len(group.paths) - 1) for group in groups)
    reclaimable = sum(group.reclaimable for group in groups)
    return DupesReport(
        repository=str(checkouts[0]),
        checkouts=tuple(map(str, checkouts)),
        min_size=min_size,
        sharing_known=sharing_known,
        redundant_bytes=redundant,
        shared_bytes=redundant - reclaimable,
        reclaimable_bytes=reclaimable,
        per_checkout=tuple(
            CheckoutShare(checkout=str(checkout), reclaimable=size)
            for checkout, size in sorted(totals.items(), key=lambda item: -item[1])
        ),
        groups=tuple(groups),
    )
