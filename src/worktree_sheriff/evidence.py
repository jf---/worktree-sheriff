"""Strict immutable audit evidence."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from typing import Self

from pydantic import BaseModel, ConfigDict, Field


class EvidenceModel(BaseModel):
    """Base contract for persisted evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class BuildIdentity(EvidenceModel):
    """Content identity of audit inputs and software."""

    tool_version: str
    dulwich_version: str
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        roots: tuple[str, ...],
        tool_version: str,
        dulwich_version: str,
    ) -> Self:
        """Create an identity from canonical audit roots.

        Args:
            roots: Canonical repository roots.
            tool_version: Sheriff package version.
            dulwich_version: Dulwich package version.

        Returns:
            Validated build identity.
        """
        material = b"\0".join(root.encode() for root in roots)
        return cls(
            tool_version=tool_version,
            dulwich_version=dulwich_version,
            input_digest=sha256(material).hexdigest(),
        )


class CandidateEvidence(EvidenceModel):
    """Evidence for one linked worktree."""

    candidate_id: str
    worktree_path: str
    branch_ref: str | None
    head_oid: str | None
    target_ref: str
    target_oid: str
    target_resolved: bool = True
    remote_ref: str | None = None
    remote_oid: str | None = None
    remote_is_ancestor: bool | None = None
    is_ancestor: bool
    merge_adds_nothing: bool | None = None
    staged: tuple[str, ...]
    unstaged: tuple[str, ...]
    untracked: tuple[str, ...]
    unknown_ignored: tuple[str, ...]
    allowlisted_cache: tuple[str, ...]
    detached: bool
    locked: bool
    missing: bool = False
    is_target_branch: bool
    has_submodules: bool
    local_ref_matches_head: bool
    disk_bytes: int = Field(default=0, ge=0)
    blockers: tuple[str, ...] = ()

    @property
    def removable(self) -> bool:
        """Whether all preservation gates passed."""
        return not self.blockers


class AuditLedger(EvidenceModel):
    """Canonical result of a repository audit."""

    schema_version: str = "worktree-sheriff.audit.v2"
    created_at: datetime
    build: BuildIdentity
    repository_path: str = ""
    target_ref: str = ""
    target_oid: str = ""
    candidates: tuple[CandidateEvidence, ...]
    digest: str = ""

    @classmethod
    def create(
        cls,
        build: BuildIdentity,
        candidates: tuple[CandidateEvidence, ...],
        *,
        repository_path: str = "",
        target_ref: str = "",
        target_oid: str = "",
    ) -> Self:
        """Create an unsealed ledger.

        Args:
            build: Content identity for inputs and versions.
            candidates: Ordered candidate evidence.
            repository_path: Canonical repository path.
            target_ref: Resolved target reference.
            target_oid: Resolved target commit.

        Returns:
            Immutable unsealed ledger.
        """
        return cls(
            created_at=datetime.now(UTC),
            build=build,
            repository_path=repository_path,
            target_ref=target_ref,
            target_oid=target_oid,
            candidates=candidates,
        )
