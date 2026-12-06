"""Dupes reports real duplicates through fclones and never changes a file."""

import json
import os
import sys
from pathlib import Path
from subprocess import run

import pytest
from typer.testing import CliRunner

from worktree_sheriff.cli import app
from worktree_sheriff.dupes import report_duplicates

SIZE = 200_000


def git(path: Path, *args: str) -> None:
    run(["git", "-C", path, *args], check=True, capture_output=True)


def checkouts(tmp_path: Path) -> tuple[Path, Path, Path]:
    repo = tmp_path / "repo"
    nested = repo / ".worktrees" / "a"
    outside = tmp_path / "repo-b"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    (repo / ".gitignore").write_text(".worktrees/\n")
    (repo / "data.bin").write_bytes(os.urandom(SIZE))
    (repo / "small.txt").write_text("below the size floor\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "seed")
    git(repo, "worktree", "add", "-b", "a", str(nested))
    git(repo, "worktree", "add", "-b", "b", str(outside))
    os.sync()
    return repo, nested, outside


def snapshot(root: Path) -> dict[Path, tuple[int, int, int, int]]:
    return {
        path: (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
        for path in [root, *root.rglob("*")]
        for info in [path.lstat()]
    }


def test_dupes_counts_copies_and_changes_nothing(tmp_path: Path) -> None:
    repo, nested, outside = checkouts(tmp_path)
    before = snapshot(tmp_path)

    report = report_duplicates(repo, extent_of=lambda _path: None)

    assert snapshot(tmp_path) == before
    assert (report.redundant_bytes, report.reclaimable_bytes) == (2 * SIZE, 2 * SIZE)
    assert not report.sharing_known
    assert {share.checkout: share.reclaimable for share in report.per_checkout} == {
        str(nested): SIZE,
        str(outside): SIZE,
    }
    assert report.groups[0].canonical == str(repo / "data.bin")


@pytest.mark.skipif(sys.platform != "darwin", reason="APFS clones")
def test_existing_clones_are_reported_as_shared(tmp_path: Path) -> None:
    repo, nested, _ = checkouts(tmp_path)
    run(["cp", "-c", repo / "data.bin", nested / "clone.bin"], check=True)
    os.sync()
    before = snapshot(tmp_path)

    report = report_duplicates(repo)

    assert snapshot(tmp_path) == before
    assert report.sharing_known
    assert (report.redundant_bytes, report.shared_bytes) == (3 * SIZE, SIZE)
    assert report.reclaimable_bytes == 2 * SIZE


def test_dupes_cli_prints_and_writes_json(tmp_path: Path) -> None:
    repo, _, _ = checkouts(tmp_path)
    output = tmp_path / "dupes.json"

    result = CliRunner().invoke(
        app, ["dupes", str(repo), "--json", str(output), "--top", "1"]
    )

    assert result.exit_code == 0, result.output
    assert "reclaimable" in result.output
    assert json.loads(output.read_text())[0]["repository"] == str(repo.resolve())
