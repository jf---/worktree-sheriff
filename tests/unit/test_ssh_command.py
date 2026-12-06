from pathlib import Path
from subprocess import run

import pytest

from worktree_sheriff.dulwich_adapter import (
    NON_INTERACTIVE_SSH,
    _ssh_command,
    open_repository,
)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    run(["git", "init", "-b", "main", str(tmp_path)], check=True, capture_output=True)
    return tmp_path


def test_default_ssh_is_non_interactive(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)

    assert _ssh_command(open_repository(repository)) == NON_INTERACTIVE_SSH


@pytest.mark.parametrize("variable", ["GIT_SSH_COMMAND", "GIT_SSH"])
def test_environment_choice_is_respected(
    repository: Path, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    monkeypatch.setenv(variable, "ssh -i key")

    assert _ssh_command(open_repository(repository)) is None


def test_configured_ssh_command_is_respected(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    run(
        ["git", "-C", repository, "config", "core.sshCommand", "ssh -i key"],
        check=True,
    )

    assert _ssh_command(open_repository(repository)) is None
