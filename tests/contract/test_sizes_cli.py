import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from worktree_sheriff import cli
from worktree_sheriff.scan_store import ScanStore
from worktree_sheriff.size_walk import SizeSnapshot

MIB = 2**20


def test_sizes_then_growth_points_at_the_directory_that_grew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "pixi_cache_dir", lambda: None)
    root = tmp_path / "code"
    (root / "repo" / "src").mkdir(parents=True)
    (root / "quiet").mkdir()
    store = tmp_path / "store"
    args = ["sizes", str(root), "--store", str(store), "--min-mib", "1"]

    first = CliRunner().invoke(cli.app, args)
    assert first.exit_code == 0, first.output
    assert "first scan" in first.output

    output = root / "repo" / ".worktrees" / "wt" / "_output"
    output.mkdir(parents=True)
    (output / "run.npz").write_bytes(os.urandom(3 * MIB))
    report = tmp_path / "growth.json"

    second = CliRunner().invoke(cli.app, [*args, "--json", str(report)])

    assert second.exit_code == 0, second.output
    lines = [line.split()[-1] for line in second.output.splitlines() if "+" in line]
    assert lines[-1] == "repo/.worktrees/wt/_output"
    assert "quiet" not in second.output
    rows = json.loads(report.read_text())
    assert rows[-1]["path"] == "repo/.worktrees/wt/_output"
    assert rows[-1]["delta"] >= 3 * MIB

    stored = CliRunner().invoke(
        cli.app, ["growth", str(root), "--store", str(store), "--min-mib", "1"]
    )
    assert stored.exit_code == 0, stored.output
    assert "repo/.worktrees/wt/_output" in stored.output

    scans = ScanStore(store).scans(root)
    assert len(scans) == 2
    SizeSnapshot.model_validate_json(scans[-1].read_text(), strict=False)


def test_growth_without_two_scans_fails_loud(tmp_path: Path) -> None:
    root = tmp_path / "code"
    root.mkdir()

    result = CliRunner().invoke(
        cli.app, ["growth", str(root), "--store", str(tmp_path / "store")]
    )

    assert result.exit_code != 0
    assert "growth needs two" in str(result.exception)


def test_sizes_reports_the_pixi_cache_before_the_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    for name, size in (("pkgs", 1), ("envs", 3)):
        (cache / name).mkdir(parents=True)
        (cache / name / "blob").write_bytes(os.urandom(size * MIB))
    monkeypatch.setattr(cli, "pixi_cache_dir", lambda: cache)
    root = tmp_path / "code"
    root.mkdir()

    result = CliRunner().invoke(
        cli.app, ["sizes", str(root), "--store", str(tmp_path / "store")]
    )

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].startswith(f"pixi cache {cache.resolve()}: ")
    # Largest first, ahead of anything about the requested root.
    assert [line.split()[-1] for line in lines[1:3]] == ["envs", "pkgs"]
    assert lines.index(next(x for x in lines if x.startswith("scanned"))) > 2
    assert len(ScanStore(tmp_path / "store").scans(cache)) == 1
