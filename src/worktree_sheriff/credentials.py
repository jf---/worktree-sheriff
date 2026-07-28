"""Secret-safe HTTPS credential-helper boundary."""

from __future__ import annotations

from pathlib import Path
from shutil import which
from subprocess import run
from urllib.parse import urlsplit

from worktree_sheriff.errors import CredentialHelperError


def credential_for(url: str, repository: Path) -> tuple[str, str]:
    """Obtain an HTTPS credential without exposing it in process arguments.

    Args:
        url: HTTPS Git remote URL.
        repository: Repository whose Git configuration selects the helper.

    Returns:
        Username and password/token held only in memory.
    """
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname is None:
        raise CredentialHelperError("credential helper requires an HTTPS URL")
    request = (
        f"protocol={parsed.scheme}\n"
        f"host={parsed.hostname}\n"
        f"path={parsed.path.lstrip('/')}\n\n"
    )
    git_executable = which("git")
    if git_executable is None:
        raise CredentialHelperError("Git executable is unavailable")
    gh_executable = which("gh")
    if parsed.hostname == "github.com":
        if gh_executable is None:
            raise CredentialHelperError("GitHub CLI credential helper is unavailable")
        helper = f"!{gh_executable} auth git-credential"
        command = [
            git_executable,
            "-c",
            f"credential.helper={helper}",
            "credential",
            "fill",
        ]
    else:
        command = [git_executable, "credential", "fill"]
    result = run(  # noqa: S603 - resolved executable, fixed arguments
        command,
        cwd=repository,
        input=request,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise CredentialHelperError("Git credential helper failed")
    fields = dict(
        line.split("=", maxsplit=1)
        for line in result.stdout.splitlines()
        if "=" in line
    )
    username = fields.get("username")
    password = fields.get("password")
    if not username or not password:
        raise CredentialHelperError("Git credential helper returned no credential")
    return username, password
