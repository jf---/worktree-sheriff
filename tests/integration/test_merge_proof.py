"""Squash and rebase merges are proven by content; Git's merge-tree is the oracle."""

from collections.abc import Callable
from pathlib import Path
from subprocess import run

import pytest

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository


def git(path: Path, *args: str) -> str:
    return run(
        ["git", "-C", path, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(path: Path, name: str, text: str, message: str) -> None:
    (path / name).write_text(text)
    git(path, "add", name)
    git(path, "commit", "-q", "-m", message)


def oracle_adds_nothing(repo: Path, target: str, branch: str) -> bool:
    merged = run(
        ["git", "-C", repo, "merge-tree", "--write-tree", target, branch],
        capture_output=True,
        text=True,
        check=False,
    )
    tree = merged.stdout.split("\n", 1)[0]
    return merged.returncode == 0 and tree == git(
        repo, "rev-parse", f"{target}^{{tree}}"
    )


def setup(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    # Git's own background maintenance would race the read-only assertion.
    git(repo, "config", "gc.auto", "0")
    git(repo, "config", "maintenance.auto", "false")
    commit(repo, "base.txt", "one\ntwo\nthree\n", "base")
    git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
    commit(linked, "feature.txt", "feature\n", "feature 1")
    commit(linked, "base.txt", "one\nTWO\nthree\n", "feature 2")
    return repo, linked


def squash(repo: Path, _linked: Path) -> None:
    git(repo, "merge", "-q", "--squash", "feature")
    git(repo, "commit", "-q", "-m", "squash feature")


def rebase(repo: Path, _linked: Path) -> None:
    git(repo, "commit", "-q", "--allow-empty", "-m", "main moved")
    git(repo, "cherry-pick", "main..feature")


def squash_then_main_moves(repo: Path, linked: Path) -> None:
    squash(repo, linked)
    commit(repo, "other.txt", "elsewhere\n", "unrelated change")


def squash_then_branch_moves(repo: Path, linked: Path) -> None:
    squash(repo, linked)
    commit(linked, "late.txt", "after the squash\n", "feature 3")


def conflicting(repo: Path, _linked: Path) -> None:
    commit(repo, "base.txt", "one\nzwei\nthree\n", "main edits the same line")


def unmerged(_repo: Path, _linked: Path) -> None:
    """Nothing reaches main."""


@pytest.mark.parametrize(
    ("history", "removable"),
    [
        (squash, True),
        (rebase, True),
        (squash_then_main_moves, True),
        (squash_then_branch_moves, False),
        (conflicting, False),
        (unmerged, False),
    ],
)
def test_content_proof_agrees_with_git(
    tmp_path: Path, history: Callable[[Path, Path], None], *, removable: bool
) -> None:
    repo, linked = setup(tmp_path)
    history(repo, linked)

    candidate = audit_repository(repo, target="main", fetch=False).candidates[0]

    assert not candidate.is_ancestor
    assert candidate.merge_adds_nothing is removable
    assert candidate.removable is removable
    assert oracle_adds_nothing(repo, "main", "feature") is removable


def test_proof_is_skipped_when_something_else_blocks(tmp_path: Path) -> None:
    repo, linked = setup(tmp_path)
    squash(repo, linked)
    (linked / "notes.txt").write_text("not committed\n")

    candidate = audit_repository(repo, target="main", fetch=False).candidates[0]

    assert candidate.merge_adds_nothing is None
    assert candidate.blockers == ("untracked", "not-merged")


def test_proof_writes_nothing_to_git(tmp_path: Path) -> None:
    repo, linked = setup(tmp_path)
    squash(repo, linked)
    objects = repo / ".git" / "objects"
    before = sorted(path.name for path in objects.rglob("*"))

    assert audit_repository(repo, target="main", fetch=False).candidates[0].removable

    assert sorted(path.name for path in objects.rglob("*")) == before


def test_squash_merged_worktree_is_removed_and_its_tip_kept(tmp_path: Path) -> None:
    repo, linked = setup(tmp_path)
    squash(repo, linked)
    tip = git(linked, "rev-parse", "HEAD")
    ledger = audit_repository(repo, target="main", fetch=False)

    apply_ledger(ledger, (ledger.candidates[0].candidate_id,), execute=True)

    assert not linked.exists()
    assert "feature" not in git(repo, "branch", "--list", "feature")
    receipts = git(
        repo, "for-each-ref", "--format=%(objectname)", "refs/worktree-sheriff/"
    )
    assert tip in receipts.split()
