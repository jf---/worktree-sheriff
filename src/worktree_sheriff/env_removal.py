"""Removal of detached pixi environments, alone or with their worktree."""

from __future__ import annotations

from pathlib import Path
from shutil import rmtree, which
from subprocess import run
from typing import TYPE_CHECKING

from worktree_sheriff.envs import (
    REMOVING_SUFFIX,
    env_directories,
    env_manifests,
    observe_env,
)
from worktree_sheriff.errors import EnvBlockedError, EnvInUseError, EnvToolError

if TYPE_CHECKING:
    from worktree_sheriff.envs import PixiStore


def _open_paths() -> tuple[Path, ...]:
    """Return every path a visible process has open, mapped, or as its cwd."""
    executable = which("lsof")
    if executable is None:
        raise EnvToolError("removing pixi environments needs lsof on PATH")
    # -w: no warnings, -n/-P: no name lookups, -Fn: names only. lsof exits 1
    # when it could not inspect some process, so output decides.
    result = run(  # noqa: S603 - resolved executable, fixed arguments
        [executable, "-w", "-n", "-P", "-Fn"],
        capture_output=True,
        text=True,
        errors="surrogateescape",
        check=False,
    )
    paths = tuple(
        Path(line[1:]) for line in result.stdout.splitlines() if line.startswith("n/")
    )
    if not paths:
        raise EnvToolError(f"lsof reported no open files: {result.stderr.strip()}")
    return paths


def require_unused(store: PixiStore, names: tuple[str, ...]) -> None:
    """Refuse when a process uses any of the environments.

    Raises:
        EnvInUseError: A process has a file or its working directory there.
    """
    if not names:
        return
    opened = _open_paths()
    for name in names:
        env = store.env_root / name
        holder = next((path for path in opened if path.is_relative_to(env)), None)
        if holder is not None:
            raise EnvInUseError(f"{env} is in use: {holder}")


def _delete(env: Path) -> None:
    """Rename, then delete, so pixi never sees a half-deleted environment."""
    if env.name.endswith(REMOVING_SUFFIX):
        rmtree(env)
        return
    doomed = env.with_name(env.name + REMOVING_SUFFIX)
    env.rename(doomed)
    rmtree(doomed)


def clear_env(store: PixiStore, name: str, *, idle_days: float | None) -> None:
    """Prove again that one environment may go, then delete it.

    Args:
        store: Pixi's storage locations.
        name: Environment directory name.
        idle_days: The threshold the selection was made with.

    Raises:
        EnvBlockedError: It must be kept.
        EnvInUseError: A process uses it.
    """
    env = next((path for path in env_directories(store) if path.name == name), None)
    if env is None:
        raise EnvBlockedError(f"no such environment: {name}")
    require_unused(store, (name,))
    evidence = observe_env(env, idle_days=idle_days)
    if not evidence.clearable:
        raise EnvBlockedError(f"{name} is kept: {','.join(evidence.blockers)}")
    _delete(env)


def envs_of_worktree(store: PixiStore | None, worktree: Path) -> tuple[str, ...]:
    """Return environments installed only for manifests inside a worktree.

    Args:
        store: Pixi's storage locations, or ``None`` without detached ones.
        worktree: Worktree root.

    Returns:
        Sorted environment names.
    """
    if store is None:
        return ()
    root = worktree.resolve()
    return tuple(
        env.name
        for env in env_directories(store)
        if (manifests := env_manifests(env))
        and all(path.is_relative_to(root) for path in manifests)
    )


def remove_worktree_envs(store: PixiStore | None, names: tuple[str, ...]) -> None:
    """Delete the environments of a worktree that has just been removed.

    Args:
        store: Pixi's storage locations.
        names: Result of :func:`envs_of_worktree` from before the removal.

    Raises:
        EnvBlockedError: A manifest still exists.
    """
    if store is None:
        return
    for name in names:
        clear_env(store, name, idle_days=None)
