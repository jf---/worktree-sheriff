from pathlib import Path

from worktree_sheriff.payloads import is_allowlisted_cache, scan_payload


def test_cache_allowlist_is_narrow() -> None:
    assert is_allowlisted_cache(Path(".pixi/cache/item"))
    assert is_allowlisted_cache(Path("src/__pycache__/module.pyc"))
    assert not is_allowlisted_cache(Path("site/index.html"))
    assert not is_allowlisted_cache(Path(".env"))


def test_payload_scan_measures_and_separates_ignored_paths(tmp_path: Path) -> None:
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "module.pyc").write_bytes(b"cache")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_bytes(b"result")

    scan = scan_payload(
        tmp_path,
        frozenset({"__pycache__/module.pyc", "site/index.html"}),
    )

    assert scan.disk_bytes == len(b"cache") + len(b"result")
    assert scan.allowlisted == ("__pycache__/module.pyc",)
    assert scan.unknown_ignored == ("site/index.html",)
