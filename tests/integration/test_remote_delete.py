from pathlib import Path
from subprocess import run

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository


def git(path: Path, *args: str) -> str:
    result = run(
        ["git", "-C", path, *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_apply_exact_deletes_merged_remote_branch(tmp_path: Path) -> None:
    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    linked = tmp_path / "linked"
    source.mkdir()
    git(source, "init", "-b", "main")
    git(source, "config", "user.name", "Test")
    git(source, "config", "user.email", "test@example.com")
    (source / "seed").write_text("seed\n")
    git(source, "add", "seed")
    git(source, "commit", "-m", "seed")
    run(
        ["git", "init", "--bare", "-b", "main", remote],
        check=True,
        capture_output=True,
    )
    git(source, "remote", "add", "origin", str(remote))
    git(source, "push", "origin", "main")
    git(source, "branch", "done")
    git(source, "push", "origin", "done")
    git(source, "worktree", "add", str(linked), "done")
    ledger = audit_repository(source, target=None, fetch=True)

    apply_ledger(
        ledger,
        (ledger.candidates[0].candidate_id,),
        execute=True,
    )

    assert git(remote, "for-each-ref", "--format=%(refname)", "refs/heads/done") == ""
