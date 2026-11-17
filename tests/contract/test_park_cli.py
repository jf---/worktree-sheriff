from pathlib import Path

from typer.testing import CliRunner

from tests.integration.test_park import OWNER, make_dirty, owned_repository
from worktree_sheriff.cli import app


def test_park_cli_dry_run_then_execute(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)
    make_dirty(linked)
    args = ["park", str(repo), "--owner", OWNER, "--idle-hours", "0"]

    dry = CliRunner().invoke(app, args)

    assert dry.exit_code == 0, dry.output
    assert dry.output.startswith("PARK ")
    assert linked.is_dir()

    executed = CliRunner().invoke(app, [*args, "--execute"])

    assert executed.exit_code == 0, executed.output
    assert executed.output.startswith("PARKED ")
    assert not linked.exists()


def test_park_cli_reports_blockers(tmp_path: Path) -> None:
    repo, linked, _ = owned_repository(tmp_path)

    result = CliRunner().invoke(
        app, ["park", str(repo), "--owner", "someone-else", "--idle-hours", "0"]
    )

    assert result.exit_code == 0, result.output
    assert "KEEP" in result.output
    assert "no-owned-remote" in result.output
    assert linked.is_dir()
