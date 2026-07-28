"""Non-recursive repository discovery."""

from __future__ import annotations

from pathlib import Path

from dulwich.errors import NotGitRepository
from dulwich.repo import Repo

from worktree_sheriff.dulwich_adapter import linked_worktrees
from worktree_sheriff.errors import RepositoryDiscoveryError


def _is_repository(path: Path) -> bool:
    try:
        Repo(str(path)).close()
    except (FileNotFoundError, NotGitRepository):
        return False
    return True


def discover_repositories(root: Path) -> tuple[Path, ...]:
    """Resolve a direct repository or immediate-child collection.

    Args:
        root: Repository or collection root.

    Returns:
        Canonical primary repository paths.
    """
    canonical = root.resolve()
    if _is_repository(canonical):
        return (canonical,)
    if not canonical.is_dir():
        raise RepositoryDiscoveryError(f"audit root is not a directory: {root}")
    repositories: list[Path] = []
    for child in sorted(canonical.iterdir()):
        if not child.is_dir() or not _is_repository(child):
            continue
        repo = Repo(str(child))
        try:
            if linked_worktrees(repo):
                repositories.append(child.resolve())
        finally:
            repo.close()
    return tuple(repositories)
