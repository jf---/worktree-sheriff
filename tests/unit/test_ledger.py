from worktree_sheriff.evidence import AuditLedger, BuildIdentity
from worktree_sheriff.ledger import canonical_bytes, seal


def test_ledger_digest_is_stable_and_content_addressed() -> None:
    identity = BuildIdentity.create(("root-a",), "0.1.0", "1.2.12")
    ledger = AuditLedger.create(identity, ())

    first = seal(ledger)
    second = seal(ledger)

    assert first.digest == second.digest
    assert canonical_bytes(first) == canonical_bytes(second)
