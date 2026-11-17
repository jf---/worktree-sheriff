"""Pure park policy: which hazards prevent a lossless park."""

from worktree_sheriff.park_evidence import ParkEvidence, ParkOptions

# GitHub rejects any single file of 100 MiB or more.
GITHUB_FILE_LIMIT_BYTES = 100 * 1024 * 1024
# GitHub rejects pushes larger than 2 GiB.
GITHUB_PUSH_LIMIT_BYTES = 2 * 1024 * 1024 * 1024


def park_blockers(evidence: ParkEvidence, options: ParkOptions) -> tuple[str, ...]:
    """Return every failed park gate.

    Args:
        evidence: Observed worktree evidence.
        options: Validated park options.

    Returns:
        Stable blocker codes.
    """
    if evidence.observation_error is not None:
        return ("observation-failed",)
    blockers: list[str] = []
    sequence_hazards = (
        ("unmerged", evidence.unmerged),
        ("secret-like", evidence.secret_like),
        ("oversize-file", evidence.oversize),
        ("embedded-repo", evidence.embedded_repos),
        ("unknown-ignored", evidence.unknown_ignored),
        ("nested-worktree", evidence.nested_worktrees),
        ("submodule-dirty", evidence.submodule_dirty),
        ("submodule-unpushed", evidence.submodule_unpushed),
        ("submodule-ignored", evidence.submodule_ignored),
    )
    blockers.extend(code for code, paths in sequence_hazards if paths)
    boolean_hazards = (
        ("locked", evidence.locked),
        ("missing-worktree", evidence.missing),
        ("missing-head", evidence.head_oid is None),
        ("no-owned-remote", evidence.remote_name is None),
        ("push-too-large", evidence.push_bytes > GITHUB_PUSH_LIMIT_BYTES),
        ("recently-active", evidence.idle_seconds < options.idle_seconds),
    )
    blockers.extend(code for code, active in boolean_hazards if active)
    return tuple(blockers)
