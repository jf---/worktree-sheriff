"""Narrow Dulwich boundary."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from collections.abc import Set as AbstractSet
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from dulwich.client import get_transport_and_path
from dulwich.errors import NotGitRepository
from dulwich.graph import can_fast_forward
from dulwich.objects import ObjectID
from dulwich.porcelain import fetch, status
from dulwich.protocol import ZERO_SHA
from dulwich.refs import Ref
from dulwich.repo import Repo
from dulwich.worktree import WorkTreeInfo, list_worktrees

from worktree_sheriff.credentials import credential_for
from worktree_sheriff.errors import (
    RefRaceError,
    RepositoryDiscoveryError,
    TargetResolutionError,
)

if TYPE_CHECKING:
    from dulwich.pack import UnpackedObject


class WorktreeStatus(NamedTuple):
    """Separated tracked, untracked, and ignored status."""

    staged: tuple[str, ...]
    unstaged: tuple[str, ...]
    untracked: tuple[str, ...]
    ignored: tuple[str, ...]


def open_repository(path: Path) -> Repo:
    """Open an exact repository path."""
    try:
        return Repo(str(path))
    except (FileNotFoundError, NotGitRepository) as error:
        raise RepositoryDiscoveryError(f"not a repository: {path}") from error


def linked_worktrees(repo: Repo) -> tuple[WorkTreeInfo, ...]:
    """Return registered linked worktrees, excluding the primary checkout."""
    registry = Path(repo.commondir()) / "worktrees"
    if not registry.is_dir() or not any(registry.iterdir()):
        return ()
    primary = Path(repo.path).resolve()
    return tuple(
        info for info in list_worktrees(repo) if Path(info.path).resolve() != primary
    )


def fetch_origin(repo: Repo) -> tuple[Ref, ObjectID] | None:
    """Fetch ``origin`` and return its advertised default target."""
    config = repo.get_config_stack()
    try:
        remote_url = config.get((b"remote", b"origin"), b"url").decode()
    except KeyError as error:
        raise TargetResolutionError("origin is not configured") from error
    username: str | None = None
    password: str | None = None
    if remote_url.startswith("https://"):
        username, password = credential_for(remote_url, Path(repo.path))
    # Dulwich 1.2.12 ``prune=True`` also deletes ``refs/remotes/origin/HEAD``,
    # which is never among the advertised branches; prune with git semantics.
    result = fetch(
        repo,
        "origin",
        prune=False,
        quiet=True,
        operation="fetch",
        errstream=BytesIO(),
        username=username,
        password=password,
    )
    _prune_origin_tracking_refs(repo, result.refs)
    remote_head = result.symrefs.get(Ref(b"HEAD"))
    if remote_head is None or not remote_head.startswith(b"refs/heads/"):
        return None
    remote_oid = result.refs.get(remote_head)
    if remote_oid is None:
        return None
    suffix = remote_head.removeprefix(b"refs/heads/")
    return Ref(b"refs/remotes/origin/" + suffix), remote_oid


def _prune_origin_tracking_refs(
    repo: Repo,
    advertised: Mapping[Ref, ObjectID | None],
) -> None:
    """Delete origin tracking refs for branches the server no longer has."""
    base = b"refs/remotes/origin/"
    branches = {
        name.removeprefix(b"refs/heads/")
        for name in advertised
        if name.startswith(b"refs/heads/")
    }
    for name in repo.refs.subkeys(Ref(base.rstrip(b"/"))):
        if name == b"HEAD" or name in branches:
            continue
        ref = Ref(base + name)
        oid = repo.refs.read_ref(ref)
        if oid is None or oid.startswith(b"ref: "):
            continue
        if not repo.refs.remove_if_equals(
            ref, ObjectID(oid), message=b"fetch: prune origin"
        ):
            raise RefRaceError(f"tracking ref changed during prune: {ref.decode()}")


def delete_origin_ref(repo: Repo, ref: Ref, expected: ObjectID) -> None:
    """Delete a server ref only when its advertised OID is unchanged."""
    config = repo.get_config_stack()
    remote_url = config.get((b"remote", b"origin"), b"url").decode()
    username: str | None = None
    password: str | None = None
    if remote_url.startswith("https://"):
        username, password = credential_for(remote_url, Path(repo.path))
    client, path = get_transport_and_path(
        remote_url,
        config=config,
        operation="push",
        username=username,
        password=password,
    )

    def update_refs(old_refs: dict[Ref, ObjectID]) -> dict[Ref, ObjectID]:
        if old_refs.get(ref) != expected:
            raise RefRaceError(f"remote ref moved: {ref.decode()}")
        return {ref: ObjectID(ZERO_SHA)}

    def empty_pack(
        have: AbstractSet[ObjectID],
        want: AbstractSet[ObjectID],
        *,
        ofs_delta: bool = True,
        progress: Callable[[bytes], None] | None = None,
    ) -> tuple[int, Iterator[UnpackedObject]]:
        del have, want, ofs_delta, progress
        return 0, iter(())

    client.send_pack(
        path.encode(),
        update_refs,
        empty_pack,
        atomic=True,
    )


def resolve_target(repo: Repo, target: str | None) -> tuple[Ref, ObjectID]:
    """Resolve an explicit ref or the fetched remote default."""
    if target is None:
        chain, oid = repo.refs.follow(Ref(b"refs/remotes/origin/HEAD"))
        minimum_symbolic_chain_length = 2
        if oid is None or len(chain) < minimum_symbolic_chain_length:
            raise TargetResolutionError("origin/HEAD is missing or not symbolic")
        return chain[-1], oid
    candidates = (
        target.encode(),
        f"refs/heads/{target}".encode(),
        f"refs/remotes/{target}".encode(),
    )
    for ref in candidates:
        try:
            typed_ref = Ref(ref)
            return typed_ref, repo.refs[typed_ref]
        except KeyError:
            continue
    raise TargetResolutionError(f"target not found: {target}")


def decode_path(value: bytes | str) -> str:
    """Decode a Dulwich status path."""
    return value.decode() if isinstance(value, bytes) else value


def worktree_status(path: Path) -> WorktreeStatus:
    """Collect tracked, untracked, and ignored status explicitly."""
    ordinary = status(path, ignored=False, untracked_files="all")
    with_ignored = status(path, ignored=True, untracked_files="all")
    staged = tuple(
        sorted(
            decode_path(item) for items in ordinary.staged.values() for item in items
        )
    )
    unstaged = tuple(sorted(decode_path(item) for item in ordinary.unstaged))
    untracked = frozenset(decode_path(item) for item in ordinary.untracked)
    all_untracked = frozenset(decode_path(item) for item in with_ignored.untracked)
    return WorktreeStatus(
        staged,
        unstaged,
        tuple(sorted(untracked)),
        tuple(sorted(all_untracked - untracked)),
    )


def is_ancestor(repo: Repo, ancestor: bytes, descendant: bytes) -> bool:
    """Return exact commit ancestry from the object graph."""
    return can_fast_forward(repo, ObjectID(ancestor), ObjectID(descendant))
