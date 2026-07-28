from pathlib import Path
from subprocess import run

from worktree_sheriff.audit import audit_repository


def git(path: Path, *args: str) -> None:
    run(["git", "-C", path, *args], check=True, capture_output=True)


def test_missing_registered_worktree_is_visible_and_blocked(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    linked = tmp_path / "linked"
    displaced = tmp_path / "displaced"
    repository.mkdir()
    git(repository, "init", "-b", "main")
    git(repository, "config", "user.name", "Test")
    git(repository, "config", "user.email", "test@example.com")
    (repository / "seed").write_text("seed\n")
    git(repository, "add", "seed")
    git(repository, "commit", "-m", "seed")
    git(repository, "branch", "done")
    git(repository, "worktree", "add", str(linked), "done")
    linked.rename(displaced)

    ledger = audit_repository(repository, target="main", fetch=False)

    assert ledger.candidates[0].missing
    assert ledger.candidates[0].blockers == ("missing-worktree",)
