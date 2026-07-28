from pathlib import Path
from subprocess import run

from worktree_sheriff.discovery import discover_repositories


def git(path: Path, *args: str) -> None:
    run(["git", "-C", path, *args], check=True, capture_output=True)


def test_collection_selects_only_immediate_repositories_with_linked_worktrees(
    tmp_path: Path,
) -> None:
    active = tmp_path / "active"
    quiet = tmp_path / "quiet"
    linked = tmp_path / "active-linked"
    for repo in (active, quiet):
        repo.mkdir()
        git(repo, "init", "-b", "main")
        git(repo, "config", "user.name", "Test")
        git(repo, "config", "user.email", "test@example.com")
        (repo / "seed").write_text("seed\n")
        git(repo, "add", "seed")
        git(repo, "commit", "-m", "seed")
    git(active, "branch", "done")
    git(active, "worktree", "add", str(linked), "done")

    assert discover_repositories(tmp_path) == (active.resolve(),)


def test_direct_repository_is_retained_without_linked_worktrees(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")

    assert discover_repositories(repo) == (repo.resolve(),)
