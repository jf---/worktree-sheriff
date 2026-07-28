from pathlib import Path
from subprocess import run

from typer.testing import CliRunner

from worktree_sheriff.audit import audit_repository
from worktree_sheriff.cli import app
from worktree_sheriff.ledger import write


def git(path: Path, *args: str) -> None:
    run(["git", "-C", path, *args], check=True, capture_output=True)


def test_audit_cli_writes_strict_ledger(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    output = tmp_path / "audit.json"
    repository.mkdir()
    git(repository, "init", "-b", "main")

    result = CliRunner().invoke(
        app,
        ["audit", str(repository), "--no-fetch", "--output", str(output)],
    )

    assert result.exit_code == 0
    assert output.is_file()


def test_apply_cli_preflights_explicit_candidate(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    linked = tmp_path / "linked"
    ledger_path = tmp_path / "audit.json"
    repository.mkdir()
    git(repository, "init", "-b", "main")
    git(repository, "config", "user.name", "Test")
    git(repository, "config", "user.email", "test@example.com")
    (repository / "seed").write_text("seed\n")
    git(repository, "add", "seed")
    git(repository, "commit", "-m", "seed")
    git(repository, "branch", "done")
    git(repository, "worktree", "add", str(linked), "done")
    ledger = audit_repository(repository, target="main", fetch=False)
    write(ledger, ledger_path)

    result = CliRunner().invoke(
        app,
        [
            "apply",
            str(ledger_path),
            "--candidate",
            ledger.candidates[0].candidate_id,
        ],
    )

    assert result.exit_code == 0
    assert result.stdout.startswith("validated:")
