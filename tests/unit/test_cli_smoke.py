from typer.testing import CliRunner

from worktree_sheriff.cli import app


def test_root_help_names_audit_and_apply() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "audit" in result.stdout
    assert "apply" in result.stdout
