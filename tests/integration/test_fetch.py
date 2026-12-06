from pathlib import Path
from subprocess import run

import pytest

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


def test_unreachable_ssh_origin_is_unresolved_not_a_hang(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "seed").write_text("seed\n")
    git(repo, "add", "seed")
    git(repo, "commit", "-m", "seed")
    git(repo, "remote", "add", "origin", "git@unreachable.invalid:o/r.git")
    git(repo, "branch", "done")
    git(repo, "worktree", "add", str(linked), "done")

    ledger = audit_repository(repo, target=None, fetch=True)

    assert ledger.candidates[0].blockers == ("target-unresolved",)
