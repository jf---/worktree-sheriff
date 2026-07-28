from pathlib import Path

import pytest

from worktree_sheriff.discovery import discover_repositories
from worktree_sheriff.errors import RepositoryDiscoveryError


def test_non_directory_root_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_text("not a repository")
    with pytest.raises(RepositoryDiscoveryError):
        discover_repositories(path)
