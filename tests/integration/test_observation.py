"""The single-pass observation agrees with Git, used as an independent oracle."""

from pathlib import Path
from subprocess import run

from worktree_sheriff.dulwich_adapter import observe_worktree


def git(path: Path, *args: str) -> str:
    return run(
        ["git", "-C", path, *args], check=True, capture_output=True, text=True
    ).stdout


def porcelain(path: Path, *args: str) -> dict[str, set[str]]:
    entries: dict[str, set[str]] = {}
    for item in git(path, "status", "--porcelain=v1", "-z", *args).split("\0"):
        if item:
            entries.setdefault(item[:2], set()).add(item[3:])
    return entries


def linked_worktree(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    linked = tmp_path / "linked"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    (repo / ".gitignore").write_text(
        "build/\n*.log\n!keep.log\n__pycache__/\n.pixi/\ndata/\n"
    )
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text("/vendored\n")
    (repo / "data").mkdir()
    (repo / "data" / "kept.txt").write_text("forced\n")
    (repo / "src").mkdir()
    (repo / "src" / ".gitignore").write_text("generated/\n")
    (repo / "src" / "mod.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "add", "-f", "data/kept.txt")
    git(repo, "commit", "-m", "seed")
    git(repo, "branch", "work")
    git(repo, "worktree", "add", str(linked), "work")

    (linked / "build" / "deep").mkdir(parents=True)
    (linked / "build" / "deep" / "obj.o").write_bytes(b"o" * 10)
    (linked / "src" / "__pycache__").mkdir()
    (linked / "src" / "__pycache__" / "mod.pyc").write_bytes(b"c")
    (linked / "src" / "generated").mkdir()
    (linked / "src" / "generated" / "out.txt").write_text("g")
    (linked / "run.log").write_text("log")
    (linked / "keep.log").write_text("keep")
    (linked / ".pixi" / "envs").mkdir(parents=True)
    (linked / ".pixi" / "envs" / "python").write_bytes(b"p")
    (linked / "notes").mkdir()
    (linked / "notes" / "a.txt").write_text("a")
    (linked / "notes" / "b.txt").write_text("b")
    (linked / "src" / "mod.py").write_text("x = 2\n")
    (linked / "new.py").write_text("y = 1\n")
    git(linked, "add", "new.py")
    nested = linked / "vendor" / "nested"
    nested.mkdir(parents=True)
    git(nested, "init")
    (nested / "f").write_text("f")
    (linked / "loop").symlink_to("loop")
    (linked / "data" / "extra.txt").write_text("extra\n")
    (linked / "vendored").mkdir()
    (linked / "vendored" / "lib.c").write_text("c")
    return linked


def test_observation_matches_git(tmp_path: Path) -> None:
    linked = linked_worktree(tmp_path)
    oracle_all = porcelain(linked, "--untracked-files=all")
    oracle_ignored = porcelain(
        linked, "--ignored=traditional", "--untracked-files=normal"
    )

    observed = observe_worktree(linked)

    assert set(observed.untracked) == oracle_all["??"]
    assert (
        set(observed.allowlisted) | set(observed.unknown_ignored)
        == (oracle_ignored["!!"])
    )
    assert observed.allowlisted == (".pixi/", "src/__pycache__/")
    assert observed.unknown_ignored == (
        "build/",
        "data/extra.txt",
        "run.log",
        "src/generated/",
        "vendored/",
    )
    assert observed.staged == ("new.py",)
    assert observed.unstaged == ("src/mod.py",)
    assert not observed.has_submodules


def test_observation_never_writes(tmp_path: Path) -> None:
    linked = linked_worktree(tmp_path)
    gitdir = Path(git(linked, "rev-parse", "--absolute-git-dir").strip())
    before = {path: path.stat() for path in gitdir.rglob("*") if path.is_file()}

    observe_worktree(linked)

    after = {path: path.stat() for path in gitdir.rglob("*") if path.is_file()}
    assert {path: (s.st_mtime_ns, s.st_ino) for path, s in after.items()} == {
        path: (s.st_mtime_ns, s.st_ino) for path, s in before.items()
    }
