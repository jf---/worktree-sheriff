# Evidence

Audit ledgers are strict Pydantic models serialized as deterministic JSON. The
envelope digest is SHA-256 over the same ledger with an empty `digest` field.
Unknown fields and coercion are rejected.

Each candidate records:

- canonical worktree path and stable candidate ID;
- branch ref, head object ID, target ref, and target object ID;
- exact ancestry result, and whether merging into the target would change
  nothing (`merge_adds_nothing`; `null` when not evaluated);
- staged, unstaged, untracked, ignored-cache, and unknown-ignored paths;
  ignored payload is recorded per top-most ignored path, see below;
- detached, locked, target-branch, gitlink, and ref/head consistency flags;
- measured payload bytes and stable blocker codes.

The build identity includes the Sheriff version, Dulwich version, and a digest
of canonical audit roots. A ledger’s timestamp is provenance, so apply compares
candidate evidence rather than expecting a later audit envelope to have the
same digest.

## Ignored payload granularity

Schema `worktree-sheriff.audit.v2` records ignored payload per top-most ignored
path. An ignored directory is one entry ending in `/`. It is an allowlisted
cache when its own path is one (`.pixi/`, `src/pkg/__pycache__/`), otherwise it
is unknown. Version 1 listed every file; the blocker outcome is identical,
because every path below a cache directory is itself a cache path and a
non-cache directory always contributed its own path as unknown. Ledgers shrink
from megabytes to kilobytes. A version 1 ledger cannot be applied with version
2: re-audit.
