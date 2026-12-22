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


class GitCommandError(SheriffError):
    """Raised when a Git CLI command exits non-zero."""


class ParkPushError(SheriffError):
    """Raised when the remote does not hold the pushed park receipt."""


class ParkDriftError(SheriffError):
    """Raised when a worktree changed between snapshot and removal."""


class InvalidParkOptionsError(SheriffError):
    """Raised when park options violate their invariants."""


class DupesToolError(SheriffError):
    """The duplicate grouper could not run or failed."""


class EnvToolError(SheriffError):
    """Pixi or lsof could not run, or answered something unusable."""


class EnvBlockedError(SheriffError):
    """Raised when a pixi environment selected for removal must be kept."""


class EnvInUseError(SheriffError):
    """Raised when a running process holds files in a pixi environment."""


class ScanStoreError(SheriffError):
    """Raised when a stored size scan cannot be read or does not validate."""


class NoPreviousScanError(SheriffError):
    """Raised when growth needs two scans of a root and fewer are stored."""
