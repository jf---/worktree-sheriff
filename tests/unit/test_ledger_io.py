from pathlib import Path

from worktree_sheriff.evidence import AuditLedger, BuildIdentity
from worktree_sheriff.ledger import read, seal, verify, write


def test_sealed_ledger_round_trips_atomically(tmp_path: Path) -> None:
    ledger = seal(
        AuditLedger.create(
            BuildIdentity.create(("repo",), "0.1.0", "1.2.12"),
            (),
        )
    )
    destination = tmp_path / "audit.json"

    write(ledger, destination)

    assert read(destination) == ledger
    assert verify(ledger)
    assert not verify(ledger.model_copy(update={"digest": "0" * 64}))
