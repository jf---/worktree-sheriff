from pathlib import Path
from subprocess import CompletedProcess

import pytest

from worktree_sheriff import credentials
from worktree_sheriff.errors import CredentialHelperError


def test_credential_helper_parses_secret_without_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, object] = {}

    def fake_run(*args: object, **kwargs: object) -> CompletedProcess[str]:
        observed["args"] = args
        observed["kwargs"] = kwargs
        return CompletedProcess(
            args=["git"],
            returncode=0,
            stdout="username=jelle\npassword=secret-token\n",
            stderr="",
        )

    monkeypatch.setattr(credentials, "run", fake_run)

    assert credentials.credential_for(
        "https://github.com/jf---/private.git",
        Path("/repository"),
    ) == ("jelle", "secret-token")
    assert "secret-token" not in repr(observed["args"])
    command = observed["args"][0]
    assert "gh" in " ".join(command)
    assert observed["kwargs"]["input"] == (
        "protocol=https\nhost=github.com\npath=jf---/private.git\n\n"
    )


def test_credential_helper_fails_loudly_without_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(*_args: object, **_kwargs: object) -> CompletedProcess[str]:
        return CompletedProcess(
            args=["git"],
            returncode=0,
            stdout="username=jelle\n",
            stderr="",
        )

    monkeypatch.setattr(credentials, "run", fake_run)

    with pytest.raises(CredentialHelperError):
        credentials.credential_for(
            "https://github.com/jf---/private.git",
            Path("/repository"),
        )


def test_non_https_url_is_rejected() -> None:
    with pytest.raises(CredentialHelperError):
        credentials.credential_for(
            "ssh://git@github.com/jf---/private.git",
            Path("/repository"),
        )


def test_missing_git_executable_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(credentials, "which", lambda _name: None)
    with pytest.raises(CredentialHelperError):
        credentials.credential_for(
            "https://github.com/jf---/private.git",
            Path("/repository"),
        )


def test_missing_github_helper_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        credentials,
        "which",
        lambda name: "/usr/bin/git" if name == "git" else None,
    )
    with pytest.raises(CredentialHelperError):
        credentials.credential_for(
            "https://github.com/jf---/private.git",
            Path("/repository"),
        )
