"""Detached pixi environments: observation, storage, and removal."""

import json
import os
from pathlib import Path
from subprocess import Popen, run
from time import time

import pytest

from tests.integration.test_apply import repository_with_linked_worktree
from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository
from worktree_sheriff.env_removal import clear_env, envs_of_worktree
from worktree_sheriff.env_storage import measure
from worktree_sheriff.envs import EnvState, PixiStore, observe_envs
from worktree_sheriff.errors import EnvBlockedError, EnvInUseError

DAY = 86400
PAYLOAD = 256 * 1024  # bytes; above the 16 KiB sharing threshold


def store(tmp_path: Path) -> PixiStore:
    cache = (tmp_path / "cache").resolve()
    (cache / "envs").mkdir(parents=True, exist_ok=True)
    return PixiStore(cache_dir=cache, env_root=cache / "envs")


def project(root: Path, *, lock: bool = True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pixi.toml").write_text("[workspace]\n")
    if lock:
        (root / "pixi.lock").write_text("version: 6\n")
    return root / "pixi.toml"


def make_env(
    pixi: PixiStore, name: str, manifest: Path | None, *, idle_days: float = 0
) -> Path:
    prefix = pixi.env_root / name / "envs" / "default"
    (prefix / "conda-meta").mkdir(parents=True)
    (prefix / "bin").mkdir()
    (prefix / "bin" / "tool").write_bytes(os.urandom(PAYLOAD))
    if manifest is not None:
        (prefix / "conda-meta" / "pixi").write_text(
            json.dumps({"manifest_path": str(manifest)})
        )
    (prefix / "conda-meta" / ".pixi-environment-fingerprint").write_text("f")
    stamp = time() - idle_days * DAY
    env = pixi.env_root / name
    for path in (env, *env.rglob("*")):
        os.utime(path, (stamp, stamp))
    return env


def test_live_env_is_cleared_only_once_idle(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    manifest = project(tmp_path / "work")
    make_env(pixi, "old", manifest, idle_days=30)
    make_env(pixi, "new", manifest, idle_days=1)

    unasked = observe_envs(pixi, idle_days=None)
    asked = {env.name: env for env in observe_envs(pixi, idle_days=14)}

    assert [env.blockers for env in unasked] == [("live",), ("live",)]
    assert asked["old"].clearable
    assert asked["new"].blockers == ("recently-used",)


def test_running_an_executable_resets_the_idle_clock(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    env = make_env(pixi, "old", project(tmp_path / "work"), idle_days=30)
    tool = env / "envs" / "default" / "bin" / "tool"
    os.utime(tool, (time(), tool.stat().st_mtime))

    assert observe_envs(pixi, idle_days=14)[0].blockers == ("recently-used",)


def test_env_without_lockfile_is_kept(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    make_env(pixi, "old", project(tmp_path / "work", lock=False), idle_days=30)

    assert observe_envs(pixi, idle_days=14)[0].blockers == ("no-lockfile",)


def test_orphan_is_clearable_and_unknown_is_not(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    make_env(pixi, "orphan", tmp_path / "gone" / "pixi.toml")
    make_env(pixi, "unknown", None)

    envs = {env.name: env for env in observe_envs(pixi, idle_days=None)}

    assert envs["orphan"].state is EnvState.ORPHAN
    assert envs["orphan"].clearable
    assert envs["unknown"].blockers == ("no-metadata",)


def test_manifest_on_an_unmounted_volume_is_not_an_orphan(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    make_env(pixi, "external", Path("/Volumes/sheriff-no-such-disk/p/pixi.toml"))

    assert observe_envs(pixi, idle_days=None)[0].blockers == ("volume-unmounted",)


def test_measure_counts_only_storage_the_selection_alone_holds(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    first = make_env(pixi, "first", project(tmp_path / "a"))
    make_env(pixi, "second", project(tmp_path / "b"))
    package = pixi.cache_dir / "pkgs" / "lib"
    package.parent.mkdir()
    package.write_bytes(os.urandom(PAYLOAD))
    os.link(package, first / "envs" / "default" / "bin" / "shared")

    usage = measure(pixi)

    assert usage.freed_by(("first",)) == PAYLOAD
    assert usage.freed_by(("first", "second")) == 2 * PAYLOAD
    assert usage.apparent["first"] == 2 * PAYLOAD


def test_storage_two_envs_share_is_freed_only_with_both(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    first = make_env(pixi, "first", project(tmp_path / "a"))
    second = make_env(pixi, "second", project(tmp_path / "b"))
    inside = Path("envs", "default", "bin", "shared")
    (first / inside).write_bytes(os.urandom(PAYLOAD))
    os.link(first / inside, second / inside)

    usage = measure(pixi)

    assert usage.freed_by(("first",)) == PAYLOAD
    assert usage.freed_by(("first", "second")) == 3 * PAYLOAD


def test_clear_removes_one_env_and_leaves_the_project(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    manifest = project(tmp_path / "work")
    env = make_env(pixi, "old", manifest, idle_days=30)
    other = make_env(pixi, "other", manifest, idle_days=1)

    clear_env(pixi, "old", idle_days=14)

    assert not env.exists()
    assert other.is_dir()
    assert manifest.is_file()
    assert [path.name for path in pixi.env_root.iterdir()] == ["other"]


def test_clear_rechecks_the_blockers(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    env = make_env(pixi, "new", project(tmp_path / "work"), idle_days=1)

    with pytest.raises(EnvBlockedError, match="recently-used"):
        clear_env(pixi, "new", idle_days=14)

    assert env.is_dir()


def test_env_in_use_is_kept(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    env = make_env(pixi, "orphan", tmp_path / "gone" / "pixi.toml")
    process = Popen(["/bin/sleep", "60"], cwd=env)
    try:
        with pytest.raises(EnvInUseError):
            clear_env(pixi, "orphan", idle_days=None)
    finally:
        process.kill()
        process.wait()

    assert env.is_dir()


def test_interrupted_removal_is_reported_as_an_orphan(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    make_env(pixi, "old.sheriff-removing", project(tmp_path / "work"))

    assert observe_envs(pixi, idle_days=None)[0].state is EnvState.ORPHAN


def test_envs_of_worktree_finds_nested_projects_only_inside_it(tmp_path: Path) -> None:
    pixi = store(tmp_path)
    tree = tmp_path / "work"
    make_env(pixi, "root", project(tree))
    make_env(pixi, "nested", project(tree / "sub"))
    make_env(pixi, "sibling", project(tmp_path / "work-2"))

    assert envs_of_worktree(pixi, tree) == ("nested", "root")


def test_apply_removes_the_worktrees_env(tmp_path: Path) -> None:
    repo, linked = repository_with_linked_worktree(tmp_path)
    pixi = store(tmp_path)
    for name in ("pixi.toml", "pixi.lock"):
        (linked / name).write_text("x\n")
    commit = ["git", "-C", str(linked)]
    run([*commit, "add", "."], check=True)
    run([*commit, "commit", "-qm", "pixi"], check=True)
    run(["git", "-C", str(repo), "merge", "-q", "done"], check=True)
    env = make_env(pixi, "linked", linked.resolve() / "pixi.toml")
    ledger = audit_repository(repo, target="main", fetch=False)
    selection = (ledger.candidates[0].candidate_id,)

    apply_ledger(ledger, selection, execute=False, pixi=pixi)
    assert env.is_dir()

    apply_ledger(ledger, selection, execute=True, pixi=pixi)
    assert not linked.exists()
    assert not env.exists()


def test_apply_refuses_before_mutation_when_the_env_is_in_use(tmp_path: Path) -> None:
    repo, linked = repository_with_linked_worktree(tmp_path)
    pixi = store(tmp_path)
    env = make_env(pixi, "linked", linked.resolve() / "pixi.toml")
    ledger = audit_repository(repo, target="main", fetch=False)
    process = Popen(["/bin/sleep", "60"], cwd=env)
    try:
        with pytest.raises(EnvInUseError):
            apply_ledger(
                ledger,
                (ledger.candidates[0].candidate_id,),
                execute=True,
                pixi=pixi,
            )
    finally:
        process.kill()
        process.wait()

    assert linked.is_dir()
    assert env.is_dir()
