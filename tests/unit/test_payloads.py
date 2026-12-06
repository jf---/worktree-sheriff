from pathlib import PurePosixPath

import pytest

from worktree_sheriff.payloads import is_allowlisted_cache


@pytest.mark.parametrize(
    "path",
    [
        ".pixi/cache/item",
        ".pixi/",
        "src/__pycache__/module.pyc",
        "src/pkg/__pycache__/",
        "src/module.pyc",
        "dir.pyo/",
    ],
)
def test_regenerable_caches_are_allowlisted(path: str) -> None:
    assert is_allowlisted_cache(path)


@pytest.mark.parametrize(
    "path",
    ["site/index.html", "build/", ".env", ".pyc", "docs/.pixi/item", ""],
)
def test_everything_else_is_not(path: str) -> None:
    assert not is_allowlisted_cache(path)


def test_pure_paths_are_accepted() -> None:
    assert is_allowlisted_cache(PurePosixPath(".pixi/cache/item"))
    assert not is_allowlisted_cache(PurePosixPath("site/index.html"))
