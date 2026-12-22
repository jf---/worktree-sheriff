"""Persist size scans so growth between two of them needs no new walk.

Each scan is one JSON file: ``<store>/<root key>/<finished, UTC>.json``. The
root key is a digest of the canonical root path, so scans of different roots
never mix.
"""

from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from worktree_sheriff.errors import NoPreviousScanError, ScanStoreError
from worktree_sheriff.size_walk import SizeSnapshot

# Hex digits of SHA-256 in a root key: 64 bits, collision-free for any
# realistic number of scanned roots on one machine.
ROOT_KEY_HEX = 16
SCAN_SUFFIX = ".json"


def default_store() -> Path:
    """Return ``$XDG_STATE_HOME/worktree-sheriff/scans``, or the XDG default."""
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state) if state else Path.home() / ".local" / "state"
    return base / "worktree-sheriff" / "scans"


class ScanStore:
    """Size scans on disk, grouped by root and ordered by finish time."""

    def __init__(self, directory: Path) -> None:
        """Use ``directory`` as the store; it is created on the first save."""
        self.directory = directory

    def _root_dir(self, root: Path) -> Path:
        key = sha256(str(root.resolve()).encode()).hexdigest()[:ROOT_KEY_HEX]
        return self.directory / key

    def save(self, snapshot: SizeSnapshot) -> Path:
        """Write a scan; a scan is never overwritten.

        Returns:
            The file written.
        """
        folder = self._root_dir(Path(snapshot.root))
        folder.mkdir(parents=True, exist_ok=True)
        stamp = snapshot.finished.strftime("%Y%m%dT%H%M%S%fZ")
        path = folder / f"{stamp}{SCAN_SUFFIX}"
        with path.open("x") as handle:
            handle.write(snapshot.model_dump_json() + "\n")
        return path

    def _load(self, path: Path) -> SizeSnapshot:
        try:
            return SizeSnapshot.model_validate_json(path.read_text(), strict=False)
        except ValidationError as error:
            raise ScanStoreError(f"invalid scan {path}: {error}") from error

    def scans(self, root: Path) -> tuple[Path, ...]:
        """Return the scan files of ``root``, oldest first."""
        folder = self._root_dir(root)
        if not folder.is_dir():
            return ()
        return tuple(sorted(folder.glob(f"*{SCAN_SUFFIX}")))

    def latest(self, root: Path) -> SizeSnapshot | None:
        """Return the newest scan of ``root``, or ``None`` if there is none."""
        paths = self.scans(root)
        return self._load(paths[-1]) if paths else None

    def latest_two(self, root: Path) -> tuple[SizeSnapshot, SizeSnapshot]:
        """Return the previous and the newest scan of ``root``.

        Raises:
            NoPreviousScanError: Fewer than two scans of ``root`` are stored.
        """
        paths = self.scans(root)
        if len(paths) < 2:  # noqa: PLR2004 - a comparison needs two scans
            raise NoPreviousScanError(
                f"{len(paths)} scan(s) of {root.resolve()} in {self.directory}; "
                "growth needs two: run `sizes` again"
            )
        return self._load(paths[-2]), self._load(paths[-1])
