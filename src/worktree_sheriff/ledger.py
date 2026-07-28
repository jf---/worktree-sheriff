"""Canonical JSON ledger encoding."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from worktree_sheriff.evidence import AuditLedger


def canonical_bytes(ledger: AuditLedger, *, include_digest: bool = True) -> bytes:
    """Encode a ledger deterministically.

    Args:
        ledger: Ledger to encode.
        include_digest: Include its envelope digest.

    Returns:
        Canonical UTF-8 JSON.
    """
    value = ledger if include_digest else ledger.model_copy(update={"digest": ""})
    return value.model_dump_json(
        by_alias=True,
        exclude_none=False,
        round_trip=True,
    ).encode()


def seal(ledger: AuditLedger) -> AuditLedger:
    """Content-address an audit ledger.

    Args:
        ledger: Unsealed ledger.

    Returns:
        Ledger carrying the SHA-256 of its digest-free representation.
    """
    digest = sha256(canonical_bytes(ledger, include_digest=False)).hexdigest()
    return ledger.model_copy(update={"digest": digest})


def verify(ledger: AuditLedger) -> bool:
    """Verify the ledger envelope digest."""
    return seal(ledger).digest == ledger.digest


def write(ledger: AuditLedger, destination: Path) -> None:
    """Write a sealed ledger atomically.

    Args:
        ledger: Sealed ledger.
        destination: Output JSON path.
    """
    temporary = destination.with_suffix(f"{destination.suffix}.tmp")
    temporary.write_bytes(canonical_bytes(ledger) + b"\n")
    temporary.replace(destination)


def read(source: Path) -> AuditLedger:
    """Read and validate a ledger.

    Args:
        source: JSON ledger path.

    Returns:
        Strict validated ledger.
    """
    return AuditLedger.model_validate_json(source.read_bytes())
