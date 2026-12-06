from worktree_sheriff.evidence import CandidateEvidence
from worktree_sheriff.policy import blockers_for


def candidate(**changes: object) -> CandidateEvidence:
    values: dict[str, object] = {
        "candidate_id": "repo:branch",
        "worktree_path": "/tmp/repo-wt",
        "branch_ref": "refs/heads/feature",
        "head_oid": "a" * 40,
        "target_ref": "refs/remotes/origin/main",
        "target_oid": "b" * 40,
        "target_resolved": True,
        "is_ancestor": True,
        "staged": (),
        "unstaged": (),
        "untracked": (),
        "unknown_ignored": (),
        "allowlisted_cache": (),
        "detached": False,
        "locked": False,
        "is_target_branch": False,
        "has_submodules": False,
        "local_ref_matches_head": True,
    }
    values.update(changes)
    return CandidateEvidence.model_validate(values)


def test_clean_exact_ancestor_is_removable() -> None:
    assert blockers_for(candidate()) == ()


def test_each_preservation_hazard_blocks() -> None:
    hazards = {
        "staged": ("tracked.py",),
        "unstaged": ("tracked.py",),
        "untracked": ("notes.txt",),
        "unknown_ignored": ("results/",),
        "detached": True,
        "locked": True,
        "missing": True,
        "is_target_branch": True,
        "has_submodules": True,
        "local_ref_matches_head": False,
        "is_ancestor": False,
        "target_resolved": False,
    }

    for field, value in hazards.items():
        assert blockers_for(candidate(**{field: value})), field


def test_content_proof_frees_a_non_ancestor() -> None:
    assert blockers_for(candidate(is_ancestor=False)) == ("not-merged",)
    assert blockers_for(candidate(is_ancestor=False, merge_adds_nothing=False)) == (
        "not-merged",
    )
    assert blockers_for(candidate(is_ancestor=False, merge_adds_nothing=True)) == ()
