from worktree_sheriff.identities import (
    ByteCount,
    CandidateId,
    Digest,
    GitOid,
    GitRef,
)


def test_domain_identities_preserve_runtime_values() -> None:
    assert ByteCount(7) == 7
    assert CandidateId("candidate") == "candidate"
    assert Digest("digest") == "digest"
    assert GitOid("oid") == "oid"
    assert GitRef("ref") == "ref"
