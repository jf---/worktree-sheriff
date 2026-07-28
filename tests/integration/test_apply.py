from pathlib import Path
from subprocess import run

import pytest

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository
from worktree_sheriff.errors import EvidenceMismatchError, UnsafeSelectionError


def git(path: Path, *args: str) -> str:
    result = run(
        ["git", "-C", path, *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def repository_with_linked_worktree(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "seed.txt").write_text("seed\n")
    git(repo, "add", "seed.txt")
    git(repo, "commit", "-m", "seed")
    git(repo, "branch", "done")
    git(repo, "worktree", "add", str(linked), "done")
    return repo, linked


def test_apply_retains_receipt_then_removes_worktree_and_branch(
    tmp_path: Path,
) -> None:
    repo, linked = repository_with_linked_worktree(tmp_path)
    ledger = audit_repository(repo, target="main", fetch=False)
    candidate = ledger.candidates[0]

    apply_ledger(ledger, (candidate.candidate_id,), execute=True)

    assert not linked.exists()
    assert git(repo, "branch", "--list", "done") == ""
    refs = git(
        repo,
        "for-each-ref",
        "--format=%(refname)",
        "refs/worktree-sheriff/receipts/",
    )
    assert refs.endswith("/local")


def test_dirty_worktree_is_never_selectable(tmp_path: Path) -> None:
    repo, linked = repository_with_linked_worktree(tmp_path)
    (linked / "notes.txt").write_text("not committed\n")
    ledger = audit_repository(repo, target="main", fetch=False)

    with pytest.raises(UnsafeSelectionError):
        apply_ledger(
            ledger,
            (ledger.candidates[0].candidate_id,),
            execute=False,
        )


def test_drift_after_audit_invalidates_apply(tmp_path: Path) -> None:
    repo, linked = repository_with_linked_worktree(tmp_path)
    ledger = audit_repository(repo, target="main", fetch=False)
    (linked / "late.txt").write_text("late\n")

    with pytest.raises(EvidenceMismatchError):
        apply_ledger(
            ledger,
            (ledger.candidates[0].candidate_id,),
            execute=True,
        )
