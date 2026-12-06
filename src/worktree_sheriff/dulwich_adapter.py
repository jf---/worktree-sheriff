"""Narrow Dulwich boundary."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Mapping
from collections.abc import Set as AbstractSet
from contextlib import suppress
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from dulwich.client import get_transport_and_path
from dulwich.errors import GitProtocolError, NotGitRepository
from dulwich.graph import can_fast_forward, find_merge_base
from dulwich.ignore import (
    IgnoreFilter,
    IgnoreFilterManager,
    default_user_ignore_filter_path,
)
from dulwich.index import IndexEntry, get_unstaged_changes
from dulwich.merge import three_way_merge
from dulwich.object_store import MemoryObjectStore, OverlayObjectStore
from dulwich.objects import Commit, ObjectID
from dulwich.porcelain import fetch, get_tree_changes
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
from worktree_sheriff.tree_walk import TreeRules, tracked_directories, walk_tree

if TYPE_CHECKING:
    from dulwich.config import Config
    from dulwich.pack import UnpackedObject


GITLINK_MODE = 0o160000
# Used for SSH remotes unless GIT_SSH_COMMAND, GIT_SSH or core.sshCommand says
# otherwise: a key that would prompt fails at once instead of hanging an audit.
NON_INTERACTIVE_SSH = "ssh -o BatchMode=yes -o ConnectTimeout=15"


class WorktreeObservation(NamedTuple):
    """Status and payload of one worktree, from one traversal."""

    staged: tuple[str, ...]
    unstaged: tuple[str, ...]
    untracked: tuple[str, ...]
    allowlisted: tuple[str, ...]
    unknown_ignored: tuple[str, ...]
    disk_bytes: int
    has_submodules: bool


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


def _ssh_command(repo: Repo) -> str | None:
    """Return Sheriff's non-interactive SSH command unless the user chose one."""
    if os.environ.get("GIT_SSH_COMMAND") or os.environ.get("GIT_SSH"):
        return None
    try:
        repo.get_config_stack().get((b"core",), b"sshCommand")
    except KeyError:
        return NON_INTERACTIVE_SSH
    return None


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
    try:
        result = fetch(
            repo,
            "origin",
            prune=False,
            quiet=True,
            operation="fetch",
            errstream=BytesIO(),
            username=username,
            password=password,
            ssh_command=_ssh_command(repo),
        )
    except (GitProtocolError, OSError) as error:
        raise TargetResolutionError(f"fetch from origin failed: {error}") from error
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
    """Decode a Dulwich tree path."""
    return os.fsdecode(value)


def _ignore_manager(repo: Repo, config: Config) -> IgnoreFilterManager:
    """Build Dulwich's ignore manager with Git's sources for a worktree.

    ``IgnoreFilterManager.from_repo`` reads ``info/exclude`` below the
    worktree's own git directory; Git reads it from the common directory, so
    patterns there apply to every linked worktree.
    """
    filters: list[IgnoreFilter] = []
    for source in (
        Path(repo.commondir()) / "info" / "exclude",
        Path(default_user_ignore_filter_path(config)).expanduser(),
    ):
        with suppress(OSError):
            filters.append(IgnoreFilter.from_path(str(source)))
    return IgnoreFilterManager(
        repo.path,
        filters,
        config.get_boolean(b"core", b"ignorecase", default=False),
    )


def observe_worktree(path: Path) -> WorktreeObservation:
    """Observe staged, unstaged, untracked and ignored state in one traversal.

    Staged changes compare the index with ``HEAD``; unstaged changes use
    Dulwich's stat-shortcut comparison with the repository's blob normalizer,
    so clean filters such as LFS apply. Untracked and ignored paths come from
    a single walk driven by the index and Dulwich's ignore rules.

    Args:
        path: Linked worktree root.

    Returns:
        Complete observation of the worktree.
    """
    repo = Repo(str(path))
    try:
        config = repo.get_config_stack()
        index = repo.open_index(config=config)
        staged = tuple(
            sorted(
                decode_path(item)
                for items in get_tree_changes(repo, index).values()
                for item in items
            )
        )
        normalizer = repo.get_blob_normalizer(config=config)
        try:
            max_stat: int | None = int(config.get(b"core", b"maxStat"))
        except KeyError:
            max_stat = None
        unstaged = tuple(
            sorted(
                decode_path(item)
                for item in get_unstaged_changes(
                    index,
                    repo.path,
                    normalizer.checkin_normalize,
                    config.get_boolean(b"core", b"preloadIndex", default=False),
                    config.get_boolean(b"core", b"trustctime", default=True),
                    max_stat,
                )
            )
        )
        tracked = frozenset(decode_path(name) for name in index)
        gitlinks = frozenset(
            decode_path(name)
            for name, entry in index.items()
            if isinstance(entry, IndexEntry) and entry.mode == GITLINK_MODE
        )
        ignore = _ignore_manager(repo, config)
        holding = tracked_directories(tracked)
        walk = walk_tree(
            str(path),
            TreeRules(
                is_tracked=tracked.__contains__,
                is_ignored=lambda relative: ignore.is_ignored(relative) is True,
                gitlinks=gitlinks,
                holds_tracked=holding.__contains__,
            ),
            precompose_unicode=config.get_boolean(
                b"core", b"precomposeunicode", default=False
            ),
        )
    finally:
        repo.close()
    return WorktreeObservation(
        staged=staged,
        unstaged=unstaged,
        untracked=walk.untracked,
        allowlisted=walk.allowlisted,
        unknown_ignored=walk.unknown_ignored,
        disk_bytes=walk.disk_bytes,
        has_submodules=bool(gitlinks),
    )


def is_ancestor(repo: Repo, ancestor: bytes, descendant: bytes) -> bool:
    """Return exact commit ancestry from the object graph."""
    return can_fast_forward(repo, ObjectID(ancestor), ObjectID(descendant))


def _commit(store: OverlayObjectStore, oid: ObjectID) -> Commit:
    obj = store[oid]
    if not isinstance(obj, Commit):
        raise TypeError(f"not a commit: {oid.decode()}")
    return obj


def merge_adds_nothing(repo: Repo, branch: bytes, target: bytes) -> bool:
    """Whether merging ``branch`` into ``target`` would leave the target's tree as is.

    This is the evidence a squash or rebase merge leaves: everything the branch
    committed is already in the target. The three-way merge runs on an overlay
    store that reads the repository and keeps every new object in memory, so
    nothing is written to ``.git``. Only a single merge base is accepted.

    Args:
        repo: Primary repository.
        branch: Candidate commit.
        target: Integration target commit.

    Returns:
        ``True`` only for a conflict-free merge whose tree is the target's.
    """
    bases = find_merge_base(repo, [ObjectID(target), ObjectID(branch)])
    if len(bases) != 1:
        return False
    memory = MemoryObjectStore(object_format=repo.object_store.object_format)
    store = OverlayObjectStore([repo.object_store, memory], add_store=memory)
    ours = _commit(store, ObjectID(target))
    tree, conflicts = three_way_merge(
        store,
        _commit(store, bases[0]),
        ours,
        _commit(store, ObjectID(branch)),
    )
    return not conflicts and tree.id == ours.tree
