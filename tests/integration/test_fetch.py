from pathlib import Path
from subprocess import run

from worktree_sheriff.audit import audit_repository


def git(path: Path, *args: str) -> None:
    run(["git", "-C", path, *args], check=True, capture_output=True)


def test_fetch_uses_advertised_remote_head(tmp_path: Path) -> None:
    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    repository = tmp_path / "repository"
    linked = tmp_path / "linked"
    source.mkdir()
    git(source, "init", "-b", "main")
    git(source, "config", "user.name", "Test")
    git(source, "config", "user.email", "test@example.com")
    (source / "seed").write_text("seed\n")
    git(source, "add", "seed")
    git(source, "commit", "-m", "seed")
    run(
        ["git", "init", "--bare", "-b", "main", remote], check=True, capture_output=True
    )
    git(source, "remote", "add", "origin", str(remote))
    git(source, "push", "origin", "main")
    git(source, "branch", "done")
    git(source, "push", "origin", "done")
    run(["git", "clone", remote, repository], check=True, capture_output=True)
    git(repository, "branch", "done")
    git(repository, "worktree", "add", str(linked), "done")

    ledger = audit_repository(repository, target=None, fetch=True)

    assert ledger.target_ref == "refs/remotes/origin/main"
    assert ledger.candidates[0].removable
    assert ledger.candidates[0].remote_oid == ledger.candidates[0].head_oid
