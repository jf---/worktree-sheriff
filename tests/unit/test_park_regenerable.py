import pytest

from worktree_sheriff.park_observe import is_regenerable


@pytest.mark.parametrize(
    "path",
    [
        ".pixi/",
        "build/",
        "upstream/build/",
        "docs/.pixi/",
        "src/pkg.egg-info/",
        "assets/.DS_Store",
        ".DS_Store",
        "src/pkg/__pycache__/",
        "src/mod.pyc",
        "dist/",
        "wheelhouse/",
        ".cache/",
        ".pytest-tmp/",
        ".testmondata-wal",
        ".testmondata-shm",
    ],
)
def test_regenerable(path: str) -> None:
    assert is_regenerable(path)


@pytest.mark.parametrize(
    "path",
    [
        ".superpowers/",
        ".scratch/",
        "docs/run.log",
        "src/result.npz",
        "library/meshes/",
        "CLAUDE.local.md",
        "src/dist/",
    ],
)
def test_not_regenerable(path: str) -> None:
    assert not is_regenerable(path)
