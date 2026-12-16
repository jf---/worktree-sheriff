"""Evidence-gated mutation pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from dulwich.objects import ObjectID
from dulwich.refs import Ref
from dulwich.repo import Repo
from dulwich.worktree import remove_worktree

from worktree_sheriff.audit import audit_repository
from worktree_sheriff.dulwich_adapter import delete_origin_ref
from worktree_sheriff.env_removal import (
    envs_of_worktree,
    remove_worktree_envs,
    require_unused,
)
from worktree_sheriff.errors import (
    EvidenceMismatchError,
    RefRaceError,
    UnsafeSelectionError,
)
from worktree_sheriff.ledger import verify

if TYPE_CHECKING:
    from worktree_sheriff.envs import PixiStore
    from worktree_sheriff.evidence import AuditLedger, CandidateEvidence


def _selected(
    ledger: AuditLedger,
    candidate_ids: tuple[str, ...],
) -> tuple[CandidateEvidence, ...]:
    if len(candidate_ids) != len(set(candidate_ids)):
        raise UnsafeSelectionError("duplicate candidate selection")
    by_id = {candidate.candidate_id: candidate for candidate in ledger.candidates}
    unknown = sorted(set(candidate_ids) - by_id.keys())
    if unknown:
        raise UnsafeSelectionError(f"unknown candidates: {', '.join(unknown)}")
    selected = tuple(by_id[candidate_id] for candidate_id in candidate_ids)
    blocked = tuple(candidate for candidate in selected if not candidate.removable)
    if blocked:
        details = "; ".join(
            f"{candidate.candidate_id}: {','.join(candidate.blockers)}"
            for candidate in blocked
        )
        raise UnsafeSelectionError(f"blocked candidates: {details}")
    return selected


def _revalidate(
    ledger: AuditLedger,
    selected: tuple[CandidateEvidence, ...],
) -> tuple[CandidateEvidence, ...]:
    live = audit_repository(
        Path(ledger.repository_path),
        target=ledger.target_ref,
        fetch=(
            ledger.target_ref.startswith("refs/remotes/")
            or any(item.remote_oid for item in selected)
        ),
    )
    if (live.target_ref, live.target_oid) != (ledger.target_ref, ledger.target_oid):
        raise EvidenceMismatchError("target moved after audit")
    live_by_id = {candidate.candidate_id: candidate for candidate in live.candidates}
    for audited in selected:
        current = live_by_id.get(audited.candidate_id)
        if current != audited:
            raise EvidenceMismatchError(
                f"candidate changed after audit: {audited.candidate_id}"
            )
    return tuple(live_by_id[item.candidate_id] for item in selected)


def _retain_receipt(
    repo: Repo,
    ledger: AuditLedger,
    candidate: CandidateEvidence,
    *,
    oid: str | None = None,
    kind: str = "local",
) -> bytes:
    retained_oid = oid or candidate.head_oid
    if retained_oid is None:
        raise UnsafeSelectionError("cannot retain missing head")
    receipt = (
        "refs/worktree-sheriff/receipts/"
        f"{ledger.digest}/{candidate.candidate_id}/{kind}"
    ).encode()
    head = retained_oid.encode()
    receipt_ref = Ref(receipt)
    head_oid = ObjectID(head)
    if repo.refs.add_if_new(receipt_ref, head_oid):
        return receipt
    try:
        existing = repo.refs[receipt_ref]
    except KeyError as error:
        raise RefRaceError(f"receipt creation raced: {receipt.decode()}") from error
    if existing != head:
        raise RefRaceError(f"receipt collision: {receipt.decode()}")
    return receipt


def _remove_one(
    repo: Repo,
    ledger: AuditLedger,
    candidate: CandidateEvidence,
    pixi: PixiStore | None,
) -> None:
    if candidate.branch_ref is None or candidate.head_oid is None:
        raise UnsafeSelectionError("candidate lacks branch identity")
    envs = envs_of_worktree(pixi, Path(candidate.worktree_path))
    if pixi is not None:
        require_unused(pixi, envs)
    _retain_receipt(repo, ledger, candidate)
    remove_worktree(repo, candidate.worktree_path, force=False)
    deleted = repo.refs.remove_if_equals(
        Ref(candidate.branch_ref.encode()),
        ObjectID(candidate.head_oid.encode()),
    )
    if not deleted:
        raise RefRaceError(f"local branch moved: {candidate.branch_ref}")
    if (
        candidate.remote_ref is not None
        and candidate.remote_oid is not None
        and candidate.remote_is_ancestor
    ):
        _retain_receipt(
            repo,
            ledger,
            candidate,
            oid=candidate.remote_oid,
            kind="remote",
        )
        delete_origin_ref(
            repo,
            Ref(candidate.remote_ref.encode()),
            ObjectID(candidate.remote_oid.encode()),
        )
        tracking_ref = Ref(
            b"refs/remotes/origin/"
            + candidate.remote_ref.removeprefix("refs/heads/").encode()
        )
        repo.refs.remove_if_equals(
            tracking_ref,
            ObjectID(candidate.remote_oid.encode()),
        )
    remove_worktree_envs(pixi, envs)


def apply_ledger(
    ledger: AuditLedger,
    candidate_ids: tuple[str, ...],
    *,
    execute: bool,
    pixi: PixiStore | None = None,
) -> tuple[str, ...]:
    """Validate a selection and optionally execute monotonic cleanup.

    Args:
        ledger: Previously sealed audit ledger.
        candidate_ids: Exact candidate identifiers selected by the user.
        execute: Mutate only when explicitly true.
        pixi: Where detached pixi environments live; those installed for a
            removed worktree go with it. ``None`` leaves environments alone.

    Returns:
        Candidate identifiers validated or removed.
    """
    if not verify(ledger):
        raise EvidenceMismatchError("ledger digest is invalid")
    selected = _selected(ledger, candidate_ids)
    live = _revalidate(ledger, selected)
    if pixi is not None:
        for item in live:
            require_unused(pixi, envs_of_worktree(pixi, Path(item.worktree_path)))
    if not execute:
        return tuple(item.candidate_id for item in live)
    repo = Repo(ledger.repository_path)
    completed: list[str] = []
    for candidate in live:
        current = _revalidate(ledger, (candidate,))[0]
        _remove_one(repo, ledger, current, pixi)
        completed.append(candidate.candidate_id)
    return tuple(completed)
