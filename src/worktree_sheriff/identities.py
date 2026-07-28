"""Domain identities used in evidence and mutation boundaries."""

from typing import NewType

ByteCount = NewType("ByteCount", int)
CandidateId = NewType("CandidateId", str)
Digest = NewType("Digest", str)
GitOid = NewType("GitOid", str)
GitRef = NewType("GitRef", str)
