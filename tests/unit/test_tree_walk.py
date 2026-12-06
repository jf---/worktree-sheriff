import os
from pathlib import Path

from worktree_sheriff.tree_walk import (
    TreeRules,
    TreeWalk,
    tracked_directories,
    tree_bytes,
    walk_tree,
)


def walk(
    root: Path,
    *,
    tracked: frozenset[str] | None = None,
    ignored: frozenset[str] | None = None,
    gitlinks: frozenset[str] | None = None,
) -> TreeWalk:
    tracked = tracked or frozenset()
    ignored = ignored or frozenset()
    return walk_tree(
        str(root),
        TreeRules(
            is_tracked=tracked.__contains__,
            is_ignored=ignored.__contains__,
            gitlinks=gitlinks or frozenset(),
            holds_tracked=tracked_directories(tracked).__contains__,
        ),
    )


def write(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def test_ignored_directory_is_one_entry_and_still_counted(tmp_path: Path) -> None:
    write(tmp_path / "build" / "deep" / "a.o", 3)
    write(tmp_path / "build" / "b.o", 4)

    result = walk(tmp_path, ignored=frozenset({"build/"}))

    assert result == TreeWalk((), (), ("build/",), 7)


def test_ignored_cache_directory_is_allowlisted(tmp_path: Path) -> None:
    write(tmp_path / ".pixi" / "envs" / "python", 5)
    write(tmp_path / "src" / "__pycache__" / "m.pyc", 1)
    write(tmp_path / "src" / "m.pyc", 1)

    result = walk(
        tmp_path,
        ignored=frozenset({".pixi/", "src/__pycache__/", "src/m.pyc"}),
    )

    assert result.allowlisted == (".pixi/", "src/__pycache__/", "src/m.pyc")
    assert result.unknown_ignored == ()
    assert result.disk_bytes == 7


def test_tracked_files_are_counted_not_listed(tmp_path: Path) -> None:
    write(tmp_path / "a.txt", 2)
    write(tmp_path / "notes" / "b.txt", 3)
    write(tmp_path / "notes" / "c.txt", 4)

    result = walk(tmp_path, tracked=frozenset({"a.txt"}))

    assert result.untracked == ("notes/b.txt", "notes/c.txt")
    assert result.disk_bytes == 9


def test_submodule_checkout_is_counted_not_classified(tmp_path: Path) -> None:
    write(tmp_path / "extern" / "lib" / "src.c", 6)
    (tmp_path / "extern" / "lib" / ".git").write_text("gitdir: x\n")

    result = walk(tmp_path, gitlinks=frozenset({"extern/lib"}))

    assert (result.untracked, result.unknown_ignored) == ((), ())
    assert result.disk_bytes == 6 + len("gitdir: x\n")


def test_untracked_nested_repository_is_one_entry(tmp_path: Path) -> None:
    write(tmp_path / "vendor" / "nested" / "f", 1)
    (tmp_path / "vendor" / "nested" / ".git").mkdir()

    assert walk(tmp_path).untracked == ("vendor/nested/",)


def test_symlink_loop_is_an_entry_and_never_followed(tmp_path: Path) -> None:
    (tmp_path / "loop").symlink_to("loop")
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    write(outside / "big", 1000)
    (tmp_path / "linked-dir").symlink_to(outside, target_is_directory=True)

    result = walk(tmp_path)

    assert result.untracked == ("linked-dir", "loop")
    assert result.disk_bytes == len("loop") + len(os.fsencode(outside))


def test_root_git_file_is_counted_not_listed(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("gitdir: elsewhere\n")

    assert walk(tmp_path) == TreeWalk((), (), (), len("gitdir: elsewhere\n"))


def test_missing_directories_measure_zero(tmp_path: Path) -> None:
    assert tree_bytes(str(tmp_path / "gone")) == 0
    assert walk(tmp_path / "gone") == TreeWalk((), (), (), 0)


def test_excluded_directory_holding_tracked_files_is_descended(tmp_path: Path) -> None:
    write(tmp_path / "data" / "kept.txt", 2)
    write(tmp_path / "data" / "extra.txt", 3)
    write(tmp_path / "data" / "scratch" / "x", 4)

    result = walk(
        tmp_path,
        tracked=frozenset({"data/kept.txt"}),
        ignored=frozenset({"data/"}),
    )

    assert result.unknown_ignored == ("data/extra.txt", "data/scratch/")
    assert result.untracked == ()
    assert result.disk_bytes == 9


def test_tracked_directories_lists_every_ancestor() -> None:
    assert tracked_directories(frozenset({"a/b/c.txt", "d.txt"})) == {"a", "a/b"}
