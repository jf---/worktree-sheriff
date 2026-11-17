"""Narrow Git CLI boundary for operations Dulwich does not cover faithfully."""

from __future__ import annotations

from collections.abc import Mapping
from os import environ
from pathlib import Path
from subprocess import run

from worktree_sheriff.errors import GitCommandError


def git(
    cwd: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
) -> str:
    """Run Git and return stdout, failing loudly on any non-zero exit.

    Args:
        cwd: Directory passed to ``git -C``.
        *args: Git arguments.
        env: Extra environment variables layered over the process environment.

    Returns:
        Raw stdout text.

    Raises:
        GitCommandError: Git exited non-zero.
    """
    # --no-optional-locks keeps observation from refreshing the index, which
    # would rewrite it and reset the idle clock.
    result = run(  # noqa: S603
        ["git", "--no-optional-locks", "-C", str(cwd), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
        env={**environ, **env} if env else None,
    )
    if result.returncode != 0:
        raise GitCommandError(
            f"git {' '.join(args)} failed in {cwd}: {result.stderr.strip()}"
        )
    return result.stdout


def split_z(output: str) -> tuple[str, ...]:
    """Split NUL-terminated Git output."""
    return tuple(item for item in output.split("\0") if item)
