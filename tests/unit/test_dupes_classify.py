from pathlib import Path

from worktree_sheriff.dupes import classify_group

PRIMARY = Path("/code/repo")
NESTED = PRIMARY / ".worktrees" / "a"
OUTSIDE = Path("/code/repo-b")
CHECKOUTS = (PRIMARY, NESTED, OUTSIDE)


def test_all_distinct_copies_are_reclaimable_and_attributed() -> None:
    paths = ("/code/repo-b/f", "/code/repo/.worktrees/a/f", "/code/repo/f")
    extents = {path: index for index, path in enumerate(paths)}

    group, per_checkout, known = classify_group(10, paths, CHECKOUTS, extents.get)

    assert group.canonical == "/code/repo/f"
    assert (group.reclaimable, group.shared) == (20, 0)
    assert per_checkout == {NESTED: 10, OUTSIDE: 10}
    assert known


def test_copies_sharing_an_extent_are_not_reclaimable() -> None:
    paths = ("/code/repo/f", "/code/repo/.worktrees/a/f", "/code/repo-b/f")
    extents = {paths[0]: 1, paths[1]: 1, paths[2]: 2}

    group, per_checkout, _ = classify_group(10, paths, CHECKOUTS, extents.get)

    assert (group.reclaimable, group.shared) == (10, 10)
    assert per_checkout == {OUTSIDE: 10}


def test_clones_of_each_other_count_once() -> None:
    paths = ("/code/repo/f", "/code/repo/.worktrees/a/f", "/code/repo-b/f")
    extents = {paths[0]: 1, paths[1]: 2, paths[2]: 2}

    group, _, _ = classify_group(10, paths, CHECKOUTS, extents.get)

    assert (group.reclaimable, group.shared) == (10, 10)


def test_unknown_extents_are_an_upper_bound() -> None:
    paths = ("/code/repo-b/f", "/code/repo/.worktrees/a/f")

    group, per_checkout, known = classify_group(
        10, paths, CHECKOUTS, lambda _path: None
    )

    assert group.canonical == "/code/repo-b/f"
    assert group.reclaimable == 10
    assert per_checkout == {NESTED: 10}
    assert not known
