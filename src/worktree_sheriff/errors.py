"""Named failure modes for fail-closed operation."""


class SheriffError(RuntimeError):
    """Base error for a failed Sheriff operation."""


class RepositoryDiscoveryError(SheriffError):
    """Raised when an audit root is not an unambiguous repository."""


class TargetResolutionError(SheriffError):
    """Raised when the integration target cannot be resolved exactly."""


class EvidenceMismatchError(SheriffError):
    """Raised when apply evidence differs from live state."""


class UnsafeSelectionError(SheriffError):
    """Raised when apply selects a blocked or unknown candidate."""


class RefRaceError(SheriffError):
    """Raised when a ref moved before compare-and-delete."""


class CredentialHelperError(SheriffError):
    """Raised when Git's credential helper cannot authenticate HTTPS."""
