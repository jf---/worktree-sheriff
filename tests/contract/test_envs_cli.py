import json
from pathlib import Path
from subprocess import Popen

import pytest
from typer.testing import CliRunner

from tests.integration.test_envs import make_env, project, store
from worktree_sheriff import cli


def test_envs_cli_is_dry_until_execute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pixi = store(tmp_path)
    monkeypatch.setattr(cli, "require_store", lambda: pixi)
    old = make_env(pixi, "old", project(tmp_path / "a"), idle_days=30)
    new = make_env(pixi, "new", project(tmp_path / "b"), idle_days=1)
    report = tmp_path / "envs.json"
    args = ["envs", "--idle-days", "14", "--json", str(report)]

    dry = CliRunner().invoke(cli.app, args)

    assert dry.exit_code == 0, dry.output
    assert "CLEAR" in dry.output
    assert "recently-used" in dry.output
    assert old.is_dir()
    rows = {row["name"]: row for row in json.loads(report.read_text())}
    assert rows["old"]["blockers"] == []
    assert rows["new"]["blockers"] == ["recently-used"]

    executed = CliRunner().invoke(cli.app, [*args, "--execute"])

    assert executed.exit_code == 0, executed.output
    assert "CLEARED old" in executed.output
    assert not old.exists()
    assert new.is_dir()


def test_envs_cli_skips_an_env_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pixi = store(tmp_path)
    monkeypatch.setattr(cli, "require_store", lambda: pixi)
    busy = make_env(pixi, "busy", tmp_path / "gone" / "pixi.toml")
    free = make_env(pixi, "free", tmp_path / "gone" / "pixi.toml")
    process = Popen(["/bin/sleep", "60"], cwd=busy)
    try:
        result = CliRunner().invoke(cli.app, ["envs", "--execute"])
    finally:
        process.kill()
        process.wait()

    assert result.exit_code == 0, result.output
    assert "KEPT" in result.output
    assert busy.is_dir()
    assert not free.exists()
