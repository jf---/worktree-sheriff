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


def test_fetch_prunes_stale_tracking_refs_but_keeps_origin_head(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    repository = tmp_path / "repository"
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
    git(source, "push", "origin", "main", "main:gone")
    run(["git", "clone", remote, repository], check=True, capture_output=True)
    git(source, "push", "origin", "--delete", "gone")
    git(repository, "worktree", "add", str(tmp_path / "linked"), "-b", "work")

    audit_repository(repository, target=None, fetch=True)

    head = run(
        ["git", "-C", repository, "symbolic-ref", "refs/remotes/origin/HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert head.stdout.strip() == "refs/remotes/origin/main"
    stale = run(
        ["git", "-C", repository, "show-ref", "--verify", "refs/remotes/origin/gone"],
        check=False,
        capture_output=True,
    )
    assert stale.returncode != 0
