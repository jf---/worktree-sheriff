"""Read-only evidence pipeline."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from dulwich.objects import ObjectID
from dulwich.refs import Ref

from worktree_sheriff.dulwich_adapter import (
    WorktreeObservation,
    fetch_origin,
    is_ancestor,
    linked_worktrees,
    merge_adds_nothing,
    observe_worktree,
    open_repository,
    resolve_target,
)
from worktree_sheriff.errors import TargetResolutionError
from worktree_sheriff.evidence import AuditLedger, BuildIdentity, CandidateEvidence
from worktree_sheriff.ledger import seal
from worktree_sheriff.policy import decide

if TYPE_CHECKING:
    from dulwich.repo import Repo
    from dulwich.worktree import WorkTreeInfo

# Worktree observations are file-system bound; threads overlap their I/O.
MAX_OBSERVATION_WORKERS = 8
MISSING = WorktreeObservation(
    staged=(),
    unstaged=(),
    untracked=(),
    allowlisted=(),
    unknown_ignored=(),
    disk_bytes=0,
    has_submodules=False,
)


def _candidate_id(repo_path: Path, branch_ref: str | None) -> str:
    material = f"{repo_path.resolve()}\0{branch_ref or 'DETACHED'}".encode()
    return sha256(material).hexdigest()[:20]


def _ref_matches_head(repo: Repo, branch: bytes | None, head: bytes | None) -> bool:
    if branch is None or head is None:
        return False
    try:
        return repo.refs[Ref(branch)] == ObjectID(head)
    except KeyError:
        return False


class ResolvedTarget(NamedTuple):
    """Resolved integration target or explicit unresolved evidence."""

    ref: Ref | None
    oid: ObjectID | None
    ref_text: str
    oid_text: str
    resolved: bool


def _resolve_audit_target(
    repo: Repo,
    target: str | None,
    *,
    fetch: bool,
) -> ResolvedTarget:
    fetch_needed = fetch and (
        target is None or target.startswith(("origin/", "refs/remotes/"))
    )
    try:
        fetched_default = None
        if fetch_needed:
            try:
                fetched_default = fetch_origin(repo)
            except TargetResolutionError:
                if target is None:
                    raise
        if target is None and fetched_default is not None:
            ref, oid = fetched_default
        else:
            ref, oid = resolve_target(repo, target)
    except TargetResolutionError:
        return ResolvedTarget(
            ref=None,
            oid=None,
            ref_text="",
            oid_text="",
            resolved=False,
        )
    return ResolvedTarget(
        ref=ref,
        oid=oid,
        ref_text=ref.decode(),
        oid_text=oid.decode(),
        resolved=True,
    )


def _remote_branch_evidence(
    repo: Repo,
    branch_ref: str | None,
    target_oid: ObjectID | None,
) -> tuple[str | None, str | None, bool | None]:
    if branch_ref is None or not branch_ref.startswith("refs/heads/"):
        return None, None, None
    tracking_ref = Ref(
        b"refs/remotes/origin/" + branch_ref.removeprefix("refs/heads/").encode()
    )
    try:
        remote_oid = repo.refs[tracking_ref]
    except KeyError:
        return None, None, None
    return (
        branch_ref,
        remote_oid.decode(),
        bool(target_oid and is_ancestor(repo, remote_oid, target_oid)),
    )


def _is_target_branch(branch: Ref | None, target: Ref | None) -> bool:
    if branch is None or target is None:
        return False
    if branch == target:
        return True
    remote_prefix = b"refs/remotes/origin/"
    if target.startswith(remote_prefix):
        return branch == Ref(b"refs/heads/" + target.removeprefix(remote_prefix))
    return False


def _is_missing(worktree: WorkTreeInfo) -> bool:
    return not Path(worktree.path).resolve().is_dir() or worktree.prunable


def _observe_tree(worktree: WorkTreeInfo) -> WorktreeObservation | None:
    """Observe one worktree's files; ``None`` when it is missing or prunable."""
    if _is_missing(worktree):
        return None
    return observe_worktree(Path(worktree.path).resolve())


def _candidate(
    repo: Repo,
    repository: Path,
    worktree: WorkTreeInfo,
    observation: WorktreeObservation | None,
    target: ResolvedTarget,
) -> CandidateEvidence:
    path = Path(worktree.path).resolve()
    observed = observation or MISSING
    branch_ref = worktree.branch.decode() if worktree.branch else None
    head_oid = worktree.head.decode() if worktree.head else None
    remote_ref, remote_oid, remote_is_ancestor = _remote_branch_evidence(
        repo,
        branch_ref,
        target.oid,
    )
    candidate = decide(
        CandidateEvidence(
            candidate_id=_candidate_id(repository, branch_ref),
            worktree_path=str(path),
            branch_ref=branch_ref,
            head_oid=head_oid,
            target_ref=target.ref_text,
            target_oid=target.oid_text,
            target_resolved=target.resolved,
            remote_ref=remote_ref,
            remote_oid=remote_oid,
            remote_is_ancestor=remote_is_ancestor,
            is_ancestor=bool(
                target.oid
                and worktree.head
                and is_ancestor(repo, worktree.head, target.oid)
            ),
            staged=observed.staged,
            unstaged=observed.unstaged,
            untracked=observed.untracked,
            unknown_ignored=observed.unknown_ignored,
            allowlisted_cache=observed.allowlisted,
            detached=worktree.detached,
            locked=worktree.locked,
            missing=observation is None,
            is_target_branch=_is_target_branch(worktree.branch, target.ref),
            has_submodules=observed.has_submodules,
            local_ref_matches_head=_ref_matches_head(
                repo,
                worktree.branch,
                worktree.head,
            ),
            disk_bytes=observed.disk_bytes,
        )
    )
    # The merge proof is attempted only where it decides the outcome.
    if candidate.blockers == ("not-merged",) and worktree.head and target.oid:
        proven = merge_adds_nothing(repo, worktree.head, target.oid)
        candidate = decide(candidate.model_copy(update={"merge_adds_nothing": proven}))
    return candidate


def audit_repository(
    repository: Path,
    *,
    target: str | None,
    fetch: bool,
) -> AuditLedger:
    """Audit all linked worktrees belonging to one repository.

    Args:
        repository: Primary repository checkout.
        target: Explicit target branch or full ref.
        fetch: Reserved for remote-backed target refresh.

    Returns:
        Sealed immutable audit ledger.
    """
    repo = open_repository(repository.resolve())
    worktrees = linked_worktrees(repo)
    root = str(repository.resolve())
    build = BuildIdentity.create(
        (root,),
        version("worktree-sheriff"),
        version("dulwich"),
    )
    if not worktrees:
        return seal(
            AuditLedger.create(
                build,
                (),
                repository_path=root,
            )
        )
    resolved_target = _resolve_audit_target(repo, target, fetch=fetch)
    workers = min(MAX_OBSERVATION_WORKERS, len(worktrees))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        observations = tuple(pool.map(_observe_tree, worktrees))
    candidates = tuple(
        _candidate(repo, repository, worktree, observation, resolved_target)
        for worktree, observation in zip(worktrees, observations, strict=True)
    )
    return seal(
        AuditLedger.create(
            build,
            candidates,
            repository_path=root,
            target_ref=resolved_target.ref_text,
            target_oid=resolved_target.oid_text,
        )
    )
