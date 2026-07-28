from pathlib import Path
from subprocess import run

from worktree_sheriff.audit import audit_repository
from worktree_sheriff.discovery import discover_repositories


def test_unborn_repository_has_empty_complete_audit(tmp_path: Path) -> None:
    repository = tmp_path / "empty"
    repository.mkdir()
    run(
        ["git", "-C", repository, "init", "-b", "main"],
        check=True,
        capture_output=True,
    )

    assert discover_repositories(repository) == (repository.resolve(),)
    ledger = audit_repository(repository, target=None, fetch=False)
    assert ledger.candidates == ()
    assert ledger.target_ref == ""
