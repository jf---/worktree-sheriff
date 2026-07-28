# Evidence

Audit ledgers are strict Pydantic models serialized as deterministic JSON. The
envelope digest is SHA-256 over the same ledger with an empty `digest` field.
Unknown fields and coercion are rejected.

Each candidate records:

- canonical worktree path and stable candidate ID;
- branch ref, head object ID, target ref, and target object ID;
- exact ancestry result;
- staged, unstaged, untracked, ignored-cache, and unknown-ignored paths;
- detached, locked, target-branch, gitlink, and ref/head consistency flags;
- measured payload bytes and stable blocker codes.

The build identity includes the Sheriff version, Dulwich version, and a digest
of canonical audit roots. A ledger’s timestamp is provenance, so apply compares
candidate evidence rather than expecting a later audit envelope to have the
same digest.
