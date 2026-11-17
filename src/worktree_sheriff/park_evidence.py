"""Immutable evidence and options for parking worktrees."""

from __future__ import annotations

import re
from typing import Self

from pydantic import Field

from worktree_sheriff.errors import InvalidParkOptionsError
from worktree_sheriff.evidence import EvidenceModel

# GitHub user/org names: alphanumerics and single hyphens, at most 39 chars.
GITHUB_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


class ParkOptions(EvidenceModel):
    """Validated park configuration."""

    owner: str
    idle_seconds: int = Field(ge=0)

    @classmethod
    def build(cls, *, owner: str, idle_seconds: int) -> Self:
        """Validate options.

        Args:
            owner: GitHub account whose remotes may receive receipts.
            idle_seconds: Minimum quiet time before a worktree may be parked.

        Returns:
            Validated options.

        Raises:
            InvalidParkOptionsError: An invariant does not hold.
        """
        if not GITHUB_OWNER.fullmatch(owner):
            raise InvalidParkOptionsError(f"not a GitHub owner name: {owner!r}")
        if idle_seconds < 0:
            raise InvalidParkOptionsError("idle_seconds must be non-negative")
        return cls(owner=owner, idle_seconds=idle_seconds)


class ParkEvidence(EvidenceModel):
    """Everything park needs to prove a worktree can be removed losslessly."""

    worktree_path: str
    branch_ref: str | None
    head_oid: str | None
    remote_name: str | None
    locked: bool
    missing: bool
    unmerged: tuple[str, ...]
    secret_like: tuple[str, ...]
    oversize: tuple[str, ...]
    push_bytes: int = Field(ge=0)
    embedded_repos: tuple[str, ...]
    unknown_ignored: tuple[str, ...]
    nested_worktrees: tuple[str, ...]
    submodule_dirty: tuple[str, ...]
    submodule_unpushed: tuple[str, ...]
    submodule_ignored: tuple[str, ...]
    has_initialized_submodules: bool
    idle_seconds: float
    state_digest: str
    observation_error: str | None = None
    blockers: tuple[str, ...] = ()

    @property
    def parkable(self) -> bool:
        """Whether every park gate passed."""
        return not self.blockers


class ParkOutcome(EvidenceModel):
    """A planned or executed park of one worktree."""

    worktree_path: str
    executed: bool
    remote_name: str
    receipt_ref: str | None = None
    receipt_oid: str | None = None
