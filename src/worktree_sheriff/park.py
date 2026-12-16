"""Park worktrees: snapshot, push receipt, revalidate, remove; keep the branch."""

from __future__ import annotations

from pathlib import Path
from shutil import copyfile, rmtree, which
from typing import TYPE_CHECKING

from worktree_sheriff.env_removal import (
    envs_of_worktree,
    remove_worktree_envs,
    require_unused,
)
from worktree_sheriff.errors import (
    CredentialHelperError,
    ParkDriftError,
    ParkPushError,
)
from worktree_sheriff.git_cli import git
from worktree_sheriff.park_evidence import ParkEvidence, ParkOptions, ParkOutcome
from worktree_sheriff.park_observe import (
    list_worktrees,
    observe_repository,
    observe_worktree,
    owned_remote,
)

if TYPE_CHECKING:
    from worktree_sheriff.envs import PixiStore

RECEIPT_NAMESPACE = "refs/worktree-sheriff/parked"
# Twelve hex digits keep receipt names unique per branch in practice while
# remaining readable; the full OID is the ref's value.
RECEIPT_OID_DIGITS = 12


def _receipt_name(evidence: ParkEvidence) -> str:
    if evidence.branch_ref and evidence.branch_ref.startswith("refs/heads/"):
        return evidence.branch_ref.removeprefix("refs/heads/")
    return f"detached-{Path(evidence.worktree_path).name}"


def snapshot(evidence: ParkEvidence) -> str:
    """Write a stash-shaped commit holding index and worktree state.

    Parents are ``HEAD`` and an index commit, as ``git stash`` writes them, so
    ``git stash apply --index <receipt>`` restores staged, unstaged and
    untracked files. A clean worktree's receipt is ``HEAD`` itself.

    Args:
        evidence: Parkable evidence.

    Returns:
        Receipt commit OID.
    """
    worktree = Path(evidence.worktree_path)
    name = _receipt_name(evidence)
    head = git(worktree, "rev-parse", "HEAD").strip()
    head_tree = git(worktree, "rev-parse", "HEAD^{tree}").strip()
    index_tree = git(worktree, "write-tree").strip()
    real_index = worktree / git(worktree, "rev-parse", "--git-path", "index").strip()
    scratch_index = (
        worktree
        / git(
            worktree, "rev-parse", "--git-path", "worktree-sheriff-park-index"
        ).strip()
    )
    copyfile(real_index, scratch_index)
    try:
        env = {"GIT_INDEX_FILE": str(scratch_index)}
        git(worktree, "add", "-A", env=env)
        work_tree = git(worktree, "write-tree", env=env).strip()
    finally:
        scratch_index.unlink()
    if index_tree == head_tree == work_tree:
        return head
    index_commit = git(
        worktree, "commit-tree", index_tree, "-p", head, "-m", f"index on {name}"
    ).strip()
    message = f"park {name}\n\nworktree: {evidence.worktree_path}\nhead: {head}\n"
    return git(
        worktree,
        "commit-tree",
        work_tree,
        "-p",
        head,
        "-p",
        index_commit,
        "-m",
        message,
    ).strip()


def push_receipt(repository: Path, remote: str, oid: str, ref: str) -> None:
    """Push a receipt and prove the remote now holds exactly that OID.

    Raises:
        ParkPushError: The remote does not report the pushed OID.
    """
    gh = which("gh")
    if gh is None:
        raise CredentialHelperError("GitHub CLI credential helper is unavailable")
    # Same helper as the audit fetch; conda Git ships no osxkeychain default.
    helper = (
        "-c",
        "credential.helper=",
        "-c",
        f"credential.helper=!{gh} auth git-credential",
    )
    # A receipt is not a code push: repository hooks (pre-commit stashes the
    # primary checkout, runs tests) must not gate or touch anything here.
    git(repository, *helper, "push", "--no-verify", "--quiet", remote, f"{oid}:{ref}")
    advertised = git(repository, *helper, "ls-remote", remote, ref).split()
    if not advertised or advertised[0] != oid:
        raise ParkPushError(f"{remote} does not hold {ref} at {oid}")


def _remove(repository: Path, evidence: ParkEvidence) -> None:
    worktree = Path(evidence.worktree_path)
    if not evidence.has_initialized_submodules:
        git(repository, "worktree", "remove", "--force", str(worktree))
        return
    # Git refuses to remove worktrees with initialized submodules; the
    # submodule proof (clean, pushed, no unknown ignored) already holds.
    admin = Path(git(worktree, "rev-parse", "--absolute-git-dir").strip())
    rmtree(worktree)
    rmtree(admin)


def park_one(
    repository: Path,
    evidence: ParkEvidence,
    options: ParkOptions,
    *,
    pixi: PixiStore | None = None,
) -> ParkOutcome:
    """Park one proven worktree, and the pixi environments installed for it.

    Raises:
        ParkDriftError: The worktree changed after its snapshot.
        EnvInUseError: A process uses one of its environments.
    """
    if evidence.remote_name is None:
        raise ParkPushError(f"no owned remote for {evidence.worktree_path}")
    envs = envs_of_worktree(pixi, Path(evidence.worktree_path))
    if pixi is not None:
        require_unused(pixi, envs)
    oid = snapshot(evidence)
    ref = f"{RECEIPT_NAMESPACE}/{_receipt_name(evidence)}/{oid[:RECEIPT_OID_DIGITS]}"
    git(repository, "check-ref-format", ref)
    git(repository, "update-ref", ref, oid)
    push_receipt(repository, evidence.remote_name, oid, ref)
    worktrees = list_worktrees(repository)
    entry = next(
        item
        for item in worktrees
        if item.path.resolve() == Path(evidence.worktree_path)
    )
    live = observe_worktree(
        entry,
        tuple(item.path for item in worktrees),
        owned_remote(repository, options.owner),
        options.model_copy(update={"idle_seconds": 0}),
    )
    if live.state_digest != evidence.state_digest or live.blockers:
        raise ParkDriftError(
            f"{evidence.worktree_path} changed after snapshot; receipt {ref} kept"
        )
    _remove(repository, evidence)
    remove_worktree_envs(pixi, envs)
    return ParkOutcome(
        worktree_path=evidence.worktree_path,
        executed=True,
        remote_name=evidence.remote_name,
        receipt_ref=ref,
        receipt_oid=oid,
    )


def park_repository(
    repository: Path,
    options: ParkOptions,
    *,
    execute: bool,
    pixi: PixiStore | None = None,
) -> tuple[ParkOutcome, ...]:
    """Plan or execute parking for every parkable worktree of a repository.

    Args:
        repository: Primary checkout.
        options: Validated park options.
        execute: Mutate only when true; otherwise return the plan.
        pixi: Where detached pixi environments live, if anywhere.

    Returns:
        One outcome per parkable worktree.
    """
    parkable = [e for e in observe_repository(repository, options) if e.parkable]
    if not execute:
        return tuple(
            ParkOutcome(
                worktree_path=e.worktree_path,
                executed=False,
                remote_name=e.remote_name or "",
            )
            for e in parkable
        )
    return tuple(park_one(repository, e, options, pixi=pixi) for e in parkable)
