from pathlib import Path
from subprocess import run

import pytest

import worktree_sheriff.park as park_module
import worktree_sheriff.park_observe as observe_module
from worktree_sheriff.errors import GitCommandError, ParkDriftError
from worktree_sheriff.park import ParkOptions, observe_repository, park_repository

OWNER = "test-owner"
OVERSIZE_BYTES = 100 * 1024 * 1024


def git(path: Path, *args: str) -> str:
    result = run(
        ["git", "-C", path, *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def options(**overrides: object) -> ParkOptions:
    values: dict[str, object] = {"owner": OWNER, "idle_seconds": 0}
    values.update(overrides)
    return ParkOptions.build(**values)  # type: ignore[arg-type]


def owned_repository(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create a repo whose GitHub-style origin URL is rewritten to a bare repo."""
    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    run(["git", "init", "--bare", "-b", "main", remote], check=True)
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    url = f"https://github.com/{OWNER}/repo.git"
    git(repo, "config", f"url.{remote}.insteadOf", url)
    git(repo, "remote", "add", "origin", url)
    (repo / ".gitignore").write_text("build/\nresults/\n")
    (repo / "seed.txt").write_text("seed\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "seed")
    git(repo, "push", "origin", "main")
    git(repo, "worktree", "add", str(linked), "-b", "work")
    return repo, linked, remote


def make_dirty(linked: Path) -> None:
    (linked / "seed.txt").write_text("staged\n")
    git(linked, "add", "seed.txt")
    (linked / "seed.txt").write_text("staged then edited\n")
    (linked / "new.txt").write_text("untracked\n")
    (linked / "build").mkdir()
    (linked / "build" / "out.o").write_text("regenerable\n")


def test_park_pushes_receipt_removes_worktree_and_keeps_branch(
    tmp_path: Path,
) -> None:
    repo, linked, remote = owned_repository(tmp_path)
    make_dirty(linked)
    head = git(linked, "rev-parse", "HEAD")

    parked = park_repository(repo, options(), execute=True)

    assert len(parked) == 1
    receipt = parked[0]
    assert not linked.exists()
    assert git(repo, "rev-parse", "refs/heads/work") == head
    assert git(remote, "rev-parse", receipt.receipt_ref) == receipt.receipt_oid
    restored = tmp_path / "restored"
    git(repo, "worktree", "add", str(restored), "work")
    git(restored, "stash", "apply", "--index", receipt.receipt_oid)
    assert (restored / "seed.txt").read_text() == "staged then edited\n"
    assert (restored / "new.txt").read_text() == "untracked\n"
    assert git(restored, "show", ":seed.txt") == "staged"


def test_clean_worktree_receipt_is_head(tmp_path: Path) -> None:
    repo, linked, remote = owned_repository(tmp_path)
    head = git(linked, "rev-parse", "HEAD")

    parked = park_repository(repo, options(), execute=True)

    assert parked[0].receipt_oid == head
    assert git(remote, "rev-parse", parked[0].receipt_ref) == head
    assert not linked.exists()


def test_dry_run_mutates_nothing(tmp_path: Path) -> None:
    repo, linked, remote = owned_repository(tmp_path)
    make_dirty(linked)

    planned = park_repository(repo, options(), execute=False)

    assert len(planned) == 1
    assert linked.is_dir()
    assert git(remote, "for-each-ref", "refs/worktree-sheriff") == ""
    assert git(repo, "for-each-ref", "refs/worktree-sheriff") == ""


def test_unowned_remote_blocks(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)

    evidence = observe_repository(repo, options(owner="someone-else"))

    assert evidence[0].blockers == ("no-owned-remote",)
    assert park_repository(repo, options(owner="someone-else"), execute=True) == ()
    assert linked.is_dir()


@pytest.mark.parametrize(
    ("setup", "blocker"),
    [
        (lambda wt: (wt / ".env").write_text("TOKEN=x\n"), "secret-like"),
        (
            lambda wt: (
                (wt / "results").mkdir() or (wt / "results" / "r.csv").write_text("1")
            ),
            "unknown-ignored",
        ),
        (
            lambda wt: run(["git", "init", "-q", wt / "nested"], check=True),
            "embedded-repo",
        ),
    ],
)
def test_preservation_hazards_block(
    tmp_path: Path,
    setup: object,
    blocker: str,
) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    setup(linked)  # type: ignore[operator]

    evidence = observe_repository(repo, options())

    assert blocker in evidence[0].blockers


def test_oversize_file_blocks(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    with (linked / "big.bin").open("wb") as handle:
        handle.truncate(OVERSIZE_BYTES)

    evidence = observe_repository(repo, options())

    assert "oversize-file" in evidence[0].blockers


def test_recent_activity_blocks(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    (linked / "new.txt").write_text("fresh\n")

    evidence = observe_repository(repo, options(idle_seconds=3600))

    assert "recently-active" in evidence[0].blockers


def test_nested_worktree_blocks_outer(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    (linked / ".gitignore").write_text("build/\nresults/\ninner/\n")
    git(linked, "add", ".gitignore")
    git(linked, "commit", "-m", "ignore inner")
    git(repo, "worktree", "add", str(linked / "inner"), "-b", "inner")

    evidence = {e.worktree_path: e for e in observe_repository(repo, options())}

    assert "nested-worktree" in evidence[str(linked.resolve())].blockers
    assert evidence[str((linked / "inner").resolve())].blockers == ()


def test_unpushed_submodule_commit_blocks(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    sub_source = tmp_path / "sub"
    sub_source.mkdir()
    git(sub_source, "init", "-b", "main")
    git(sub_source, "config", "user.name", "Test")
    git(sub_source, "config", "user.email", "test@example.com")
    (sub_source / "s.txt").write_text("s\n")
    git(sub_source, "add", ".")
    git(sub_source, "commit", "-m", "s")
    git(
        linked,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(sub_source),
        "sub",
    )
    git(linked, "commit", "-m", "add sub")
    sub = linked / "sub"
    git(sub, "config", "user.name", "Test")
    git(sub, "config", "user.email", "test@example.com")
    (sub / "local.txt").write_text("local\n")
    git(sub, "add", ".")
    git(sub, "commit", "-m", "local only")

    evidence = observe_repository(repo, options())

    assert "submodule-unpushed" in evidence[0].blockers


def test_pushed_submodule_parks(tmp_path: Path) -> None:
    repo, linked, remote = owned_repository(tmp_path)
    sub_source = tmp_path / "sub"
    sub_source.mkdir()
    git(sub_source, "init", "-b", "main")
    git(sub_source, "config", "user.name", "Test")
    git(sub_source, "config", "user.email", "test@example.com")
    (sub_source / "s.txt").write_text("s\n")
    git(sub_source, "add", ".")
    git(sub_source, "commit", "-m", "s")
    git(
        linked,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(sub_source),
        "sub",
    )
    git(linked, "commit", "-m", "add sub")

    parked = park_repository(repo, options(), execute=True)

    assert not linked.exists()
    assert git(remote, "rev-parse", parked[0].receipt_ref) == parked[0].receipt_oid


def test_drift_after_push_keeps_worktree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    make_dirty(linked)

    original = park_module.push_receipt

    def push_then_edit(*args: object, **kwargs: object) -> None:
        original(*args, **kwargs)  # type: ignore[arg-type]
        (linked / "new.txt").write_text("edited after snapshot\n")

    monkeypatch.setattr(park_module, "push_receipt", push_then_edit)

    with pytest.raises(ParkDriftError):
        park_repository(repo, options(), execute=True)
    assert (linked / "new.txt").read_text() == "edited after snapshot\n"


def test_observation_failure_blocks_only_that_worktree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    second = tmp_path / "second"
    git(repo, "worktree", "add", str(second), "-b", "second")

    original = observe_module._scan_submodules  # noqa: SLF001

    def fail_for_linked(worktree: Path) -> object:
        if worktree == linked.resolve():
            raise GitCommandError("submodule path is a symlink")
        return original(worktree)

    monkeypatch.setattr(observe_module, "_scan_submodules", fail_for_linked)

    evidence = {e.worktree_path: e for e in observe_repository(repo, options())}

    failed = evidence[str(linked.resolve())]
    assert failed.blockers == ("observation-failed",)
    assert failed.observation_error == "submodule path is a symlink"
    assert evidence[str(second.resolve())].parkable


def test_receipt_push_skips_pre_push_hooks(tmp_path: Path) -> None:
    repo, linked, remote = owned_repository(tmp_path)
    hook = repo / ".git" / "hooks" / "pre-push"
    marker = tmp_path / "hook-ran"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\nexit 1\n")
    hook.chmod(0o755)

    parked = park_repository(repo, options(), execute=True)

    assert not marker.exists()
    assert not linked.exists()
    assert git(remote, "rev-parse", parked[0].receipt_ref) == parked[0].receipt_oid
