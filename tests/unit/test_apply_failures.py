from pathlib import Path
from subprocess import run

import pytest

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository
from worktree_sheriff.errors import EvidenceMismatchError, UnsafeSelectionError
from worktree_sheriff.evidence import AuditLedger


def empty_ledger(tmp_path: Path) -> AuditLedger:
    repository = tmp_path / "repo"
    repository.mkdir()

    run(
        ["git", "-C", repository, "init", "-b", "main"],
        check=True,
        capture_output=True,
    )
    return audit_repository(repository, target=None, fetch=False)


def test_invalid_digest_fails_before_selection(tmp_path: Path) -> None:
    ledger = empty_ledger(tmp_path).model_copy(update={"digest": "0" * 64})
    with pytest.raises(EvidenceMismatchError):
        apply_ledger(ledger, (), execute=False)


def test_duplicate_and_unknown_selection_fail(tmp_path: Path) -> None:
    ledger = empty_ledger(tmp_path)
    with pytest.raises(UnsafeSelectionError):
        apply_ledger(ledger, ("x", "x"), execute=False)
    with pytest.raises(UnsafeSelectionError):
        apply_ledger(ledger, ("x",), execute=False)
