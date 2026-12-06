"""Pure preservation policy."""

from worktree_sheriff.evidence import CandidateEvidence


def blockers_for(candidate: CandidateEvidence) -> tuple[str, ...]:
    """Return every failed preservation gate.

    Args:
        candidate: Complete immutable candidate evidence.

    Returns:
        Stable blocker codes.
    """
    blockers: list[str] = []
    sequence_hazards = (
        ("staged", candidate.staged),
        ("unstaged", candidate.unstaged),
        ("untracked", candidate.untracked),
        ("unknown-ignored", candidate.unknown_ignored),
    )
    blockers.extend(code for code, paths in sequence_hazards if paths)
    boolean_hazards = (
        ("detached", candidate.detached),
        ("locked", candidate.locked),
        ("missing-worktree", candidate.missing),
        ("target-branch", candidate.is_target_branch),
        ("submodules", candidate.has_submodules),
        ("ref-head-mismatch", not candidate.local_ref_matches_head),
    )
    blockers.extend(code for code, active in boolean_hazards if active)
    if not candidate.target_resolved:
        blockers.append("target-unresolved")
    elif not (candidate.is_ancestor or candidate.merge_adds_nothing):
        blockers.append("not-merged")
    if candidate.branch_ref is None:
        blockers.append("missing-branch")
    if candidate.head_oid is None:
        blockers.append("missing-head")
    return tuple(blockers)


def decide(candidate: CandidateEvidence) -> CandidateEvidence:
    """Attach policy blockers to evidence.

    Args:
        candidate: Candidate without a verdict.

    Returns:
        Candidate with deterministic blockers.
    """
    return candidate.model_copy(update={"blockers": blockers_for(candidate)})
