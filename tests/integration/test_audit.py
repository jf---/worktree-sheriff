from pathlib import Path
from subprocess import run

from worktree_sheriff.audit import audit_repository


def git(path: Path, *args: str) -> None:
    run(["git", "-C", path, *args], check=True, capture_output=True)


def test_audit_finds_clean_merged_linked_worktree(tmp_path: Path) -> None:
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

    ledger = audit_repository(repo, target="main", fetch=False)

    assert len(ledger.candidates) == 1
    assert ledger.candidates[0].removable


def test_audit_resolves_remote_default_without_guessing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "seed.txt").write_text("seed\n")
    git(repo, "add", "seed.txt")
    git(repo, "commit", "-m", "seed")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(
        repo,
        "symbolic-ref",
        "refs/remotes/origin/HEAD",
        "refs/remotes/origin/main",
    )
    git(repo, "branch", "done")
    git(repo, "worktree", "add", str(linked), "done")

    ledger = audit_repository(repo, target=None, fetch=False)

    assert ledger.target_ref == "refs/remotes/origin/main"
    assert ledger.candidates[0].removable


def test_missing_origin_is_candidate_blocker_not_collection_abort(
    tmp_path: Path,
) -> None:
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

    ledger = audit_repository(repo, target=None, fetch=True)

    assert ledger.candidates[0].blockers == ("target-unresolved",)


def test_remote_default_branch_is_never_a_candidate(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "seed.txt").write_text("seed\n")
    git(repo, "add", "seed.txt")
    git(repo, "commit", "-m", "seed")
    git(repo, "branch", "admin")
    git(repo, "switch", "admin")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    git(
        repo,
        "symbolic-ref",
        "refs/remotes/origin/HEAD",
        "refs/remotes/origin/main",
    )
    git(repo, "worktree", "add", str(linked), "main")

    ledger = audit_repository(repo, target=None, fetch=False)
    local_ledger = audit_repository(repo, target="main", fetch=False)

    assert "target-branch" in ledger.candidates[0].blockers
    assert "target-branch" in local_ledger.candidates[0].blockers
