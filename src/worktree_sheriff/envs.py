"""Read-only observation of detached pixi environments. See ``docs/envs.md``."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from shutil import which
from subprocess import run
from time import time

from pydantic import BaseModel, ConfigDict

from worktree_sheriff.errors import EnvToolError
from worktree_sheriff.evidence import EvidenceModel

SECONDS_PER_DAY = 86400
# An environment is renamed to this suffix before deletion: pixi trusts a
# half-deleted prefix whose fingerprint survived, so it must never see one.
REMOVING_SUFFIX = ".sheriff-removing"
# macOS mounts removable and network volumes here; a manifest on an absent
# volume is unreachable, not deleted.
VOLUMES = Path("/Volumes")


class EnvState(StrEnum):
    """Whether the project an environment was installed for still exists."""

    LIVE = "live"
    ORPHAN = "orphan"
    UNKNOWN = "unknown"


class PixiStore(EvidenceModel):
    """Where pixi keeps its package cache and detached environments."""

    cache_dir: Path
    env_root: Path


class EnvEvidence(EvidenceModel):
    """One detached environment directory and why it must be kept."""

    name: str
    state: EnvState
    manifests: tuple[str, ...]
    idle_days: float
    blockers: tuple[str, ...]

    @property
    def clearable(self) -> bool:
        """Whether nothing requires keeping the environment."""
        return not self.blockers


class _PixiInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    cache_dir: Path


class _EnvMetadata(BaseModel):
    """The part of ``conda-meta/pixi`` Sheriff reads."""

    model_config = ConfigDict(extra="ignore")

    manifest_path: Path


def _pixi_json(executable: str, *arguments: str) -> str:
    # Run from the root: a workspace's own configuration must not answer.
    result = run(  # noqa: S603 - resolved executable, fixed arguments
        [executable, *arguments, "--json"],
        cwd="/",
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise EnvToolError(f"pixi {arguments[0]} failed: {result.stderr.strip()}")
    return result.stdout


def pixi_cache_dir() -> Path | None:
    """Ask pixi where its cache is, detached environments or not.

    Returns:
        The directory, or ``None`` when pixi is not installed or has not
        created it yet.
    """
    executable = which("pixi")
    if executable is None:
        return None
    cache_dir = _PixiInfo.model_validate_json(_pixi_json(executable, "info")).cache_dir
    return cache_dir.resolve() if cache_dir.is_dir() else None


def locate_store() -> PixiStore | None:
    """Ask pixi where detached environments live.

    Returns:
        The store, or ``None`` when pixi is not installed, keeps environments
        inside each project, or has not created the directory yet.
    """
    executable = which("pixi")
    if executable is None:
        return None
    setting = json.loads(_pixi_json(executable, "config", "list")).get(
        "detached-environments", False
    )
    if setting is False:
        return None
    cache_dir = _PixiInfo.model_validate_json(_pixi_json(executable, "info")).cache_dir
    env_root = cache_dir / "envs" if setting is True else Path(setting)
    if not env_root.is_dir():
        return None
    return PixiStore(cache_dir=cache_dir.resolve(), env_root=env_root.resolve())


def require_store() -> PixiStore:
    """Return the detached environment store.

    Raises:
        EnvToolError: Pixi is missing or environments are not detached.
    """
    store = locate_store()
    if store is None:
        raise EnvToolError("pixi is not installed or keeps no detached environments")
    return store


def env_directories(store: PixiStore) -> tuple[Path, ...]:
    """Return every environment directory, sorted by name."""
    return tuple(
        sorted(
            path
            for path in store.env_root.iterdir()
            if path.is_dir() and not path.is_symlink()
        )
    )


def env_manifests(env: Path) -> tuple[Path, ...]:
    """Return the manifests an environment directory was installed from."""
    return tuple(
        sorted(
            {
                _EnvMetadata.model_validate_json(path.read_text()).manifest_path
                for path in env.glob("envs/*/conda-meta/pixi")
            }
        )
    )


def _last_used(env: Path) -> float:
    """Newest install, pixi task, or executable access, as a Unix time.

    Running a program updates its access time; the packages pixi clones keep
    older ones, so the newest of all signals is the last use.
    """
    installed = [env.lstat().st_mtime]
    installed += [
        path.lstat().st_mtime
        for pattern in ("envs/*/conda-meta/*", "task-cache-v0/*")
        for path in env.glob(pattern)
    ]
    accessed = [
        path.lstat().st_atime
        for path in env.glob("envs/*/bin/*")
        if not path.is_symlink()
    ]
    return max(installed + accessed)


def _unmounted(manifest: Path) -> bool:
    if not manifest.is_relative_to(VOLUMES):
        return False
    return not (VOLUMES / manifest.relative_to(VOLUMES).parts[0]).exists()


def observe_env(env: Path, *, idle_days: float | None) -> EnvEvidence:
    """Observe one environment directory.

    Args:
        env: Directory directly below the environment root.
        idle_days: Days without use after which an environment whose project
            still exists may go; ``None`` keeps all of those.

    Returns:
        Evidence with every reason to keep it.
    """
    manifests = env_manifests(env)
    idle = (time() - _last_used(env)) / SECONDS_PER_DAY
    present = [manifest for manifest in manifests if manifest.exists()]
    blockers: tuple[str, ...]
    if env.name.endswith(REMOVING_SUFFIX):
        state, blockers = EnvState.ORPHAN, ()
    elif not manifests:
        state, blockers = EnvState.UNKNOWN, ("no-metadata",)
    elif any(map(_unmounted, manifests)):
        state, blockers = EnvState.UNKNOWN, ("volume-unmounted",)
    elif not present:
        state, blockers = EnvState.ORPHAN, ()
    else:
        state = EnvState.LIVE
        if idle_days is None:
            blockers = ("live",)
        else:
            gates = (
                ("recently-used", idle < idle_days),
                (
                    "no-lockfile",
                    not all((path.parent / "pixi.lock").is_file() for path in present),
                ),
            )
            blockers = tuple(code for code, blocked in gates if blocked)
    return EnvEvidence(
        name=env.name,
        state=state,
        manifests=tuple(map(str, manifests)),
        idle_days=idle,
        blockers=blockers,
    )


def observe_envs(
    store: PixiStore, *, idle_days: float | None
) -> tuple[EnvEvidence, ...]:
    """Observe every detached environment, sorted by name.

    Args:
        store: Pixi's storage locations.
        idle_days: See :func:`observe_env`.

    Returns:
        One record per environment directory.
    """
    return tuple(
        observe_env(env, idle_days=idle_days) for env in env_directories(store)
    )
