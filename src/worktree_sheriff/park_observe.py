"""Read-only observation of linked worktrees for parking."""

from __future__ import annotations

import re
from fnmatch import fnmatch
from hashlib import sha256
from pathlib import Path, PurePosixPath
from time import time
from typing import NamedTuple

from worktree_sheriff.errors import GitCommandError
from worktree_sheriff.git_cli import git, split_z
from worktree_sheriff.park_evidence import ParkEvidence, ParkOptions
from worktree_sheriff.park_policy import GITHUB_FILE_LIMIT_BYTES, park_blockers

# Ignored top-level paths rebuilt by tooling (envs, caches, build output).
REGENERABLE_ROOTS = frozenset(
    {
        ".cache",
        ".hypothesis",
        ".pytest-tmp",
        ".testmondata",
        ".testmondata-shm",
        ".testmondata-wal",
        "dist",
        "node_modules",
        "site",
        "target",
        "wheelhouse",
    }
)
# Ignored names rebuilt by tooling wherever they appear.
REGENERABLE_ANY_DEPTH = frozenset(
    {
        ".DS_Store",
        ".mypy_cache",
        ".pixi",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        "build",
    }
)
REGENERABLE_SUFFIXES = frozenset({".egg-info", ".pyc", ".pyo"})
SECRET_PATTERNS = (
    ".env",
    ".env.*",
    ".netrc",
    "*.key",
    "*.p12",
    "*.pem",
    "credentials*.json",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "id_rsa*",
)
SECRET_EXCEPTIONS = frozenset({".env.example"})
UNMERGED_CODES = frozenset({"DD", "AU", "UD", "UA", "DU", "AA", "UU"})
RENAME_OR_COPY = frozenset({"R", "C"})


class WorktreeEntry(NamedTuple):
    """One record of ``git worktree list --porcelain``."""

    path: Path
    head: str | None
    branch: str | None
    locked: bool
    prunable: bool


class StatusEntry(NamedTuple):
    """One porcelain v1 status entry."""

    code: str
    path: str


def list_worktrees(repository: Path) -> tuple[WorktreeEntry, ...]:
    """Parse every registered worktree, primary first."""
    entries: list[WorktreeEntry] = []
    for record in git(repository, "worktree", "list", "--porcelain", "-z").split(
        "\0\0"
    ):
        fields = [field for field in record.split("\0") if field]
        if not fields:
            continue
        values = dict([*field.split(" ", 1), ""][:2] for field in fields)
        entries.append(
            WorktreeEntry(
                path=Path(values["worktree"]),
                head=values.get("HEAD") or None,
                branch=values.get("branch") or None,
                locked="locked" in values,
                prunable="prunable" in values,
            )
        )
    return tuple(entries)


def parse_status(output: str) -> tuple[StatusEntry, ...]:
    """Parse ``git status --porcelain=v1 -z`` output."""
    items = list(split_z(output))
    entries: list[StatusEntry] = []
    while items:
        item = items.pop(0)
        code, path = item[:2], item[3:]
        entries.append(StatusEntry(code, path))
        if code[0] in RENAME_OR_COPY:
            items.pop(0)
    return tuple(entries)


def owned_remote(repository: Path, owner: str) -> str | None:
    """Return the remote whose configured URL belongs to ``owner``.

    The raw configured URL is used, never the ``insteadOf``-rewritten one.
    ``origin`` wins when several remotes qualify.
    """
    pattern = re.compile(
        rf"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
        rf"{re.escape(owner)}/",
        re.IGNORECASE,
    )
    owned = []
    for name in git(repository, "remote").split():
        url = git(repository, "config", "--get", f"remote.{name}.url").strip()
        if pattern.match(url):
            owned.append(name)
    if "origin" in owned:
        return "origin"
    return min(owned) if owned else None


def is_regenerable(path: str) -> bool:
    """Whether an ignored path is rebuilt by tooling and safe to discard."""
    pure = PurePosixPath(path.rstrip("/"))
    parts = pure.parts
    return bool(
        parts
        and (
            parts[0] in REGENERABLE_ROOTS
            or any(part in REGENERABLE_ANY_DEPTH for part in parts)
            or any(PurePosixPath(part).suffix in REGENERABLE_SUFFIXES for part in parts)
        )
    )


def _is_secret_like(path: str) -> bool:
    name = PurePosixPath(path).name
    return name not in SECRET_EXCEPTIONS and any(
        fnmatch(name, pattern) for pattern in SECRET_PATTERNS
    )


def _file_size(path: Path) -> int:
    if path.is_symlink():
        return path.lstat().st_size
    return path.stat().st_size if path.is_file() else 0


def _newest_mtime(paths: list[Path]) -> float:
    return max(
        (path.lstat().st_mtime for path in paths if path.exists() or path.is_symlink()),
        default=0.0,
    )


class SubmoduleScan(NamedTuple):
    """Submodule hazards inside one worktree."""

    initialized: bool
    dirty: tuple[str, ...]
    unpushed: tuple[str, ...]
    ignored: tuple[str, ...]
    status_text: str


def _scan_submodules(worktree: Path) -> SubmoduleScan:
    status_text = git(worktree, "submodule", "status", "--recursive")
    dirty: list[str] = []
    unpushed: list[str] = []
    ignored: list[str] = []
    initialized = False
    for line in status_text.splitlines():
        marker, rest = line[:1], line[1:]
        path = rest.split(" ")[1]
        if marker == "-":
            continue
        initialized = True
        sub = worktree / path
        if marker == "U" or git(
            sub, "status", "--porcelain=v1", "-z", "--untracked-files=all"
        ):
            dirty.append(path)
        if not git(sub, "for-each-ref", "--contains", "HEAD", "refs/remotes"):
            unpushed.append(path)
        sub_ignored = parse_status(
            git(sub, "status", "--porcelain=v1", "-z", "--ignored=traditional")
        )
        ignored.extend(
            f"{path}/{entry.path}"
            for entry in sub_ignored
            if entry.code == "!!" and not is_regenerable(entry.path)
        )
    return SubmoduleScan(
        initialized, tuple(dirty), tuple(unpushed), tuple(ignored), status_text
    )


def observe_worktree(
    worktree: WorktreeEntry,
    registered: tuple[Path, ...],
    remote_name: str | None,
    options: ParkOptions,
) -> ParkEvidence:
    """Collect park evidence for one linked worktree without mutation."""
    path = worktree.path.resolve()
    nested = tuple(
        str(other)
        for other in registered
        if other.resolve() != path and path in other.resolve().parents
    )
    if worktree.prunable or not path.is_dir():
        evidence = _missing_evidence(worktree, path, remote_name, nested)
        return evidence.model_copy(
            update={"blockers": park_blockers(evidence, options)}
        )
    changes = parse_status(
        git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    )
    ignored = tuple(
        entry.path
        for entry in parse_status(
            git(path, "status", "--porcelain=v1", "-z", "--ignored=traditional")
        )
        if entry.code == "!!"
    )
    submodules = _scan_submodules(path)
    changed_paths = [entry.path for entry in changes if not entry.path.endswith("/")]
    sizes = {item: _file_size(path / item) for item in changed_paths}
    admin = Path(git(path, "rev-parse", "--absolute-git-dir").strip())
    newest = _newest_mtime(
        [path / item for item in changed_paths]
        + [admin / "HEAD", admin / "logs" / "HEAD"]
    )
    digest = sha256(
        "\0".join(
            (
                worktree.head or "",
                worktree.branch or "",
                git(path, "rev-parse", "HEAD").strip(),
                *(f"{e.code}{e.path}{sizes.get(e.path, 0)}" for e in changes),
                *ignored,
                submodules.status_text,
                *(
                    f"{item}:{(path / item).lstat().st_mtime_ns}"
                    for item in changed_paths
                    if (path / item).exists() or (path / item).is_symlink()
                ),
            )
        ).encode()
    ).hexdigest()
    evidence = ParkEvidence(
        worktree_path=str(path),
        branch_ref=worktree.branch,
        head_oid=worktree.head,
        remote_name=remote_name,
        locked=worktree.locked,
        missing=False,
        unmerged=tuple(e.path for e in changes if e.code in UNMERGED_CODES),
        secret_like=tuple(item for item in changed_paths if _is_secret_like(item)),
        oversize=tuple(
            item for item, size in sizes.items() if size >= GITHUB_FILE_LIMIT_BYTES
        ),
        push_bytes=sum(sizes.values()),
        embedded_repos=tuple(
            e.path for e in changes if e.code == "??" and e.path.endswith("/")
        ),
        unknown_ignored=tuple(item for item in ignored if not is_regenerable(item)),
        nested_worktrees=nested,
        submodule_dirty=submodules.dirty,
        submodule_unpushed=submodules.unpushed,
        submodule_ignored=submodules.ignored,
        has_initialized_submodules=submodules.initialized,
        idle_seconds=time() - newest,
        state_digest=digest,
    )
    return evidence.model_copy(update={"blockers": park_blockers(evidence, options)})


def _missing_evidence(
    worktree: WorktreeEntry,
    path: Path,
    remote_name: str | None,
    nested: tuple[str, ...],
) -> ParkEvidence:
    return ParkEvidence(
        worktree_path=str(path),
        branch_ref=worktree.branch,
        head_oid=worktree.head,
        remote_name=remote_name,
        locked=worktree.locked,
        missing=True,
        unmerged=(),
        secret_like=(),
        oversize=(),
        push_bytes=0,
        embedded_repos=(),
        unknown_ignored=(),
        nested_worktrees=nested,
        submodule_dirty=(),
        submodule_unpushed=(),
        submodule_ignored=(),
        has_initialized_submodules=False,
        idle_seconds=0.0,
        state_digest="",
    )


def observe_repository(
    repository: Path,
    options: ParkOptions,
) -> tuple[ParkEvidence, ...]:
    """Observe every linked worktree of one repository.

    Args:
        repository: Primary checkout.
        options: Validated park options.

    Returns:
        Evidence with blockers for each linked worktree.
    """
    worktrees = list_worktrees(repository)
    registered = tuple(entry.path for entry in worktrees)
    remote_name = owned_remote(repository, options.owner)
    return tuple(
        _observe_or_fail(entry, registered, remote_name, options)
        for entry in worktrees[1:]
    )


def _observe_or_fail(
    entry: WorktreeEntry,
    registered: tuple[Path, ...],
    remote_name: str | None,
    options: ParkOptions,
) -> ParkEvidence:
    """Turn a Git failure into this worktree's blocker, not the collection's."""
    try:
        return observe_worktree(entry, registered, remote_name, options)
    except GitCommandError as error:
        evidence = _missing_evidence(
            entry, entry.path.resolve(), remote_name, ()
        ).model_copy(update={"missing": False, "observation_error": str(error)})
        return evidence.model_copy(
            update={"blockers": park_blockers(evidence, options)}
        )
