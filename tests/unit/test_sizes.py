import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from worktree_sheriff.errors import NoPreviousScanError, ScanStoreError
from worktree_sheriff.growth import compare
from worktree_sheriff.identities import ByteCount
from worktree_sheriff.scan_store import ScanStore
from worktree_sheriff.size_walk import SizeSnapshot, measure_tree

KIB = 1024


def allocated(path: Path) -> int:
    return path.stat().st_blocks * 512


def write(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(os.urandom(size))
    return path


def test_bytes_roll_up_to_every_ancestor_within_depth(tmp_path: Path) -> None:
    deep = write(tmp_path / "a" / "b" / "c" / "d" / "deep.bin", 200 * KIB)
    top = write(tmp_path / "a" / "top.bin", 100 * KIB)

    snapshot = measure_tree(tmp_path, depth=2)

    assert snapshot.nodes["a/b"] == allocated(deep)
    assert snapshot.nodes["a"] == allocated(deep) + allocated(top)
    assert snapshot.nodes[""] == snapshot.nodes["a"]
    assert "a/b/c" not in snapshot.nodes
    assert snapshot.depth == 2


def test_symlinks_are_not_followed(tmp_path: Path) -> None:
    outside = write(tmp_path / "outside" / "big.bin", 300 * KIB)
    (tmp_path / "root").mkdir()
    (tmp_path / "root" / "link").symlink_to(outside.parent)

    snapshot = measure_tree(tmp_path / "root", depth=3)

    assert snapshot.nodes[""] < allocated(outside)


def test_a_hard_link_is_counted_once(tmp_path: Path) -> None:
    first = write(tmp_path / "x" / "file.bin", 256 * KIB)
    (tmp_path / "y").mkdir()
    (tmp_path / "y" / "file.bin").hardlink_to(first)

    snapshot = measure_tree(tmp_path, depth=1)

    assert snapshot.nodes[""] == allocated(first)


def test_an_unreadable_directory_is_recorded_not_skipped(tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    write(locked / "secret.bin", 64 * KIB)
    locked.chmod(0)
    try:
        snapshot = measure_tree(tmp_path, depth=2)
    finally:
        locked.chmod(0o755)

    assert snapshot.unreadable == ("locked",)


def test_depth_must_be_positive(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="depth"):
        measure_tree(tmp_path, depth=0)


def snapshot_at(root: Path, when: datetime, nodes: dict[str, int]) -> SizeSnapshot:
    return SizeSnapshot.build(
        root=root,
        depth=3,
        started=when,
        finished=when,
        nodes={key: ByteCount(value) for key, value in nodes.items()},
        unreadable=(),
    )


def test_store_returns_the_two_latest_scans_of_a_root(tmp_path: Path) -> None:
    store = ScanStore(tmp_path / "store")
    root = tmp_path / "code"
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    for days in (0, 1, 2):
        store.save(snapshot_at(root, t0 + timedelta(days=days), {"": days}))
    store.save(snapshot_at(tmp_path / "other", t0 + timedelta(days=9), {"": 99}))

    previous, latest = store.latest_two(root)

    assert previous.nodes[""] == 1
    assert latest.nodes[""] == 2


def test_store_without_two_scans_says_so(tmp_path: Path) -> None:
    store = ScanStore(tmp_path / "store")
    root = tmp_path / "code"
    store.save(snapshot_at(root, datetime(2026, 12, 1, tzinfo=UTC), {"": 1}))

    with pytest.raises(NoPreviousScanError):
        store.latest_two(root)


def test_store_rejects_a_corrupt_scan(tmp_path: Path) -> None:
    store = ScanStore(tmp_path / "store")
    root = tmp_path / "code"
    path = store.save(snapshot_at(root, datetime(2026, 12, 1, tzinfo=UTC), {"": 1}))
    path.write_text("{not json")

    with pytest.raises(ScanStoreError):
        store.latest(root)


def test_growth_descends_only_into_changes_above_the_threshold(
    tmp_path: Path,
) -> None:
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    before = snapshot_at(
        tmp_path,
        t0,
        {"": 100, "a": 60, "a/x": 50, "a/y": 10, "b": 40, "b/z": 40},
    )
    after = snapshot_at(
        tmp_path,
        t0 + timedelta(days=1),
        {"": 190, "a": 145, "a/x": 52, "a/y": 10, "a/new": 83, "b": 45, "b/z": 45},
    )

    rows = compare(before, after, min_change=ByteCount(20))

    assert [(row.path, row.delta) for row in rows] == [
        ("", 90),
        ("a", 85),
        ("a/new", 83),
    ]
    assert rows[2].before == 0


def test_growth_reports_shrinkage_and_removed_paths(tmp_path: Path) -> None:
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    before = snapshot_at(tmp_path, t0, {"": 100, "gone": 70, "kept": 30})
    after = snapshot_at(tmp_path, t0 + timedelta(days=1), {"": 30, "kept": 30})

    rows = compare(before, after, min_change=ByteCount(10))

    assert [(row.path, row.delta, row.after) for row in rows] == [
        ("", -70, 30),
        ("gone", -70, 0),
    ]


def test_growth_shows_changes_that_cancel_out_above_them(tmp_path: Path) -> None:
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    before = snapshot_at(tmp_path, t0, {"": 100, "a": 50, "a/x": 50, "b": 50})
    after = snapshot_at(
        tmp_path, t0 + timedelta(days=1), {"": 100, "a": 50, "a/x": 20, "a/y": 30}
    )

    rows = compare(before, after, min_change=ByteCount(25))

    assert [(row.path, row.delta) for row in rows] == [
        ("", 0),
        ("b", -50),
        ("a", 0),
        ("a/x", -30),
        ("a/y", 30),
    ]


def test_growth_refuses_scans_of_different_roots(tmp_path: Path) -> None:
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="root"):
        compare(
            snapshot_at(tmp_path / "a", t0, {"": 1}),
            snapshot_at(tmp_path / "b", t0, {"": 1}),
            min_change=ByteCount(1),
        )
