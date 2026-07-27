# Worktree Sheriff: Evidence-Gated Cleanup

**Status:** Approved for implementation

**Date:** 2026-07-26

**Scope:** Version 1

## 1. Outcome

`worktree-sheriff` audits linked Git worktrees across a collection of
repositories and can remove only candidates for which it has current,
machine-checkable evidence that no work will be lost.

The tool solves a structural problem: merged branch worktrees accumulate after
the branch has ceased to carry unique work. It does not equate “merged” with
“safe to remove.” A candidate is removable only when independent proofs cover
the worktree payload, local branch, integration target, associated remote
branch, and the absence of state drift.

Audit is the default operation. Cleanup requires a previously written evidence
ledger, an explicit candidate selection, and `--execute`.

## 2. Scope

### 2.1 In scope

- A standalone Python 3.12 project at `~/Code/CADCAM/worktree-sheriff`.
- Collection audits such as `~/Code/CADCAM`.
- A single repository passed directly as an audit root.
- Registered linked worktrees belonging to each selected repository.
- Cleanliness checks covering staged, unstaged, untracked, ignored, and
  submodule state.
- Exact commit-graph containment against a freshly fetched authoritative
  remote target.
- Associated local and remote branch evidence.
- Human-readable audit tables and a strict, content-addressed JSON ledger.
- A guarded apply path with complete live revalidation.
- Local branch deletion and conditional remote branch deletion.
- MkDocs Material documentation and a built-wheel CLI contract.

### 2.2 Out of scope

- The repository's primary checkout.
- Detached worktrees.
- Locked worktrees.
- Worktrees whose branch is the integration target.
- Patch-equivalence, squash-merge, or rebase equivalence as deletion proof.
- Guessing `main`, `master`, a remote, or an upstream.
- Force removal or force branch deletion.
- Stashing, resetting, committing, rebasing, or otherwise repairing a
  candidate.
- Removing recovery receipts created by successful apply operations.
- Recursive discovery of arbitrary nested repositories.
- Interactive “yes to all” cleanup.
- Automatic authentication or transport fallback.
- Global transactional guarantees across Git, the filesystem, and a remote
  server.

An out-of-scope state is reported as a blocker; it is never silently ignored.

## 3. Safety thesis

For candidate worktree \(W\), attached local branch \(L\), authoritative target
\(T\), and associated remote branch \(R\), cleanup is permitted only if:

1. \(W\) is a registered linked worktree, not the primary checkout.
2. \(W\) is attached to one unambiguous named branch.
3. \(W\) is unlocked.
4. \(W\) has no staged, unstaged, untracked, or submodule state.
5. Every ignored payload is explicitly classified as regenerable cache.
6. `tip(L)` is an ancestor of the exact fetched `tip(T)`.
7. If \(R\) exists, its exact advertised tip is an ancestor of `tip(T)`.
8. All objects needed for the proofs are present and the repository is not
   shallow or otherwise unsupported.
9. Apply observes the exact state recorded by audit immediately before each
   mutation.
10. Before deletion, apply creates immutable local recovery refs for every
    local or remote candidate tip it intends to remove.

If any proposition is false, unknown, unsupported, or cannot be proven, the
candidate is blocked.

This is a fail-closed contract. A tool error cannot become cleanup permission.

### 3.1 What “merged” means

Version 1 grants permission only for exact commit ancestry:

```text
is_ancestor(branch_tip, fetched_target_tip) == true
```

`git cherry`, patch IDs, textual similarity, or equivalent changes after a
squash/rebase may be useful diagnostics, but never grant removal permission.
This intentionally retains some branches a human could prove redundant.

### 3.2 Threat model

The tool protects against:

- forgotten staged, unstaged, untracked, and ignored work;
- branch tips that were never integrated;
- stale local remote-tracking refs;
- a default branch guessed incorrectly;
- remote branches that advanced after audit;
- repositories advancing between audit and apply, or during apply;
- missing objects, shallow histories, and ambiguous worktree metadata;
- partial failure during multi-step cleanup.

Version 1 does not claim protection against a hostile local process mounting a
filesystem replacement attack between two adjacent system calls. It does
protect against ordinary concurrent Git and editor activity by revalidating,
using non-force operations, refusing unknown payloads, and applying exact-OID
compare-and-swap rules. Recovery refs retain every removed tip even if the
authoritative target is force-moved after the final target check.

## 4. Repository and target discovery

### 4.1 Repository scope

Each positional audit root is resolved before use:

- If the root is a Git repository, audit that repository.
- Otherwise, inspect only its immediate child directories and select valid Git
  repositories with at least one registered linked worktree.

Version 1 does not descend recursively. This prevents a collection audit from
mistaking linked worktrees, vendored repositories, or private nested histories
for additional primary repositories. Multiple roots may be supplied when a
deeper layout is intentional.

Once a repository is selected, every linked worktree registered in its common
Git directory is audited regardless of where the linked path resides. The
repository root selects ownership; it does not limit worktree path location.
A directly requested repository with no linked worktrees yields an empty,
complete audit without contacting a remote.

Duplicate repositories are collapsed by canonical common-Git-directory
identity, not by spelling of the input path.

### 4.2 Authoritative target

The default target is the remote default branch designated by `origin/HEAD`.
An explicit `--target <remote>/<branch>` overrides it.

The tool never:

- guesses `main` or `master`;
- substitutes the current branch;
- falls back from an explicit target;
- treats a stale remote-tracking ref as current.

Audit contacts the selected remote, reads its advertised ref, fetches the target
objects, and records the exact target OID. Missing symbolic default refs,
ambiguous configuration, authentication failure, transport failure, and a
moving target during fetch are named failures.

Apply contacts the remote again. If the target OID differs from the ledger, the
entire selected apply set fails preflight without cleanup mutation. The user
must produce a fresh audit even if the new target would probably preserve the
ancestry proof.

Fetching may update Git object and remote-tracking metadata. “Audit-only” means
no worktree or branch deletion, not a network-free or metadata-free operation.

## 5. Git engine boundary

### 5.1 Production engine

Dulwich 1.2 is the sole production Git semantics engine. The project pins:

```toml
dulwich = ">=1.2.12,<1.3"
```

The Pixi lockfile records the exact resolved version. Dulwich is behind a small
project-owned adapter so library changes remain confined to one boundary.

The adapter owns:

- repository and common-directory discovery;
- registered worktree enumeration and lock state;
- staged, unstaged, untracked, ignored, and submodule status;
- config and branch/upstream resolution;
- ref and object access;
- commit ancestry;
- fetch and advertised remote refs;
- non-force worktree removal;
- exact local ref deletion;
- remote ref update negotiation;
- worktree metadata pruning.

Production code does not parse output from `git status`, `git worktree list`,
`git branch`, or `git merge-base`.

### 5.2 Remote authentication

Git graph and ref semantics remain in Dulwich. Authentication is selected
explicitly by remote URL scheme:

- SSH remotes use Dulwich's configured SSH vendor and the user's SSH agent.
- HTTPS remotes use one credential-provider adapter that delegates credential
  acquisition to the installed Git credential helper protocol.

Credential material is held only for the transport call and is never written to
the evidence ledger, logs, exceptions, or test snapshots. If the configured
provider cannot authenticate, the operation raises
`RemoteAuthenticationError`. There is no automatic transport fallback.

### 5.3 Independent contract oracle

The system Git executable is a test oracle, not the production decision engine.
Integration tests construct real temporary repositories and compare Dulwich
adapter results with stable C Git behavior for:

- worktree registration and lock state;
- dirty and ignored status;
- exact ancestry;
- ref deletion and pruning.

A contract disagreement fails the test suite. Production does not “fall back”
to whichever engine returns a convenient answer.

## 6. Typed evidence model

Types exist where they carry identity or invariants; simple control flow uses
normal return values and named exceptions.

Validated path and identity primitives include:

- `RepositoryRoot`
- `CommonGitDirectory`
- `WorktreeRoot`
- `RefName`
- `ObjectId`
- `RemoteName`
- `CandidateId`
- `ContentDigest`
- `SchemaVersion`

Paths use `pathlib.Path`. Domain factories resolve and validate paths once at
the boundary. No domain path handling uses Python's `os.path`.

Evidence is decomposed by lifetime and consumer:

- `RepositorySnapshot`: repository identity and common Git directory.
- `TargetSnapshot`: remote, ref, advertised OID, fetched OID, and fetch time.
- `WorktreeSnapshot`: registered path, primary/linked state, attachment, lock
  state, and disk size.
- `PayloadProof`: staged, unstaged, untracked, ignored, submodule, and cache
  inventory evidence.
- `LocalBranchProof`: local ref, exact tip, and target-containment result.
- `RemoteBranchProof`: associated remote ref, advertised tip, and
  target-containment result, or explicit absence.
- `RecoveryReceipt`: content-addressed local ref retaining a tip before its
  branch ref is deleted.
- `CandidateDecision`: immutable proof references, verdict, and blocker codes.
- `BuildIdentity`: tool version, Python version, Dulwich version, schema
  version, policy digest, and input-set digest.

These are frozen Pydantic v2 models with strict field validation and explicit
factory methods for cross-field invariants. Bypass construction is confined to
Pydantic internals and never used by application code.

Verdicts are a closed `Literal` vocabulary:

- `REMOVABLE`
- `BLOCKED`
- `NOT_A_CANDIDATE`

Blocker codes are stable strings in the JSON contract and are documented
independently from human explanations.

## 7. Payload classification

### 7.1 Hard preservation guards

Any of the following blocks cleanup:

- staged changes;
- unstaged changes;
- untracked files or directories;
- any gitlink or submodule entry in the candidate index;
- an ignored path outside the cache allowlist;
- `.env` at any depth, regardless of ignore rules;
- an unreadable path or an entry whose type changes during inspection.

### 7.2 Version 1 cache allowlist

The built-in allowlist is deliberately narrow:

```text
.pixi/
.pytest_cache/
.ruff_cache/
.mypy_cache/
.hypothesis/
__pycache__/          at any depth
.testmondata
*.pyc
*.pyo
```

`.pixi/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `.hypothesis/`,
and the `.testmondata` file match only at the worktree root. `__pycache__/`,
`*.pyc`, and `*.pyo` match at any depth.

The following common directories are intentionally not allowlisted:

```text
.venv/
build/
dist/
node_modules/
.cache/
outputs/
results/
```

They may contain locally significant tools, wheels, generated evidence, or
research results. A future policy file may extend cache classification, but
version 1 has no command-line “ignore this blocker” escape hatch.

Cache traversal and disk sizing never follow symbolic links. The inventory
records relative path, entry type, byte count, and a digest of the path/type
set. Cache contents are not hashed because the classification declares them
regenerable; the path/type set is revalidated before deletion. One filesystem
traversal per worktree produces both disk size and ignored-cache inventory.

Apply removes only allowlisted ignored payloads, leaf first, then calls
Dulwich's worktree removal with `force=False`. A changed inventory, boundary
escape, or newly introduced non-cache path stops the operation. No force API or
force CLI flag exists. Sheriff's immediately preceding payload revalidation is
the authoritative cleanliness gate; version 1 does not claim that Dulwich
independently repeats that proof inside its remover.

## 8. Local and remote branch association

The local branch is the worktree's attached `refs/heads/...` ref.

The tool inspects both possible associations:

1. the branch's configured upstream;
2. the same branch name on the authoritative target remote.

If exactly one live ref exists, it is associated. If both resolve to the same
live remote ref, that ref is associated. If they identify two different live
refs, the association is ambiguous and cleanup is blocked. If neither exists,
the evidence records remote absence. The tool never deletes every remote ref
that happens to point at the same object.

An absent associated remote branch is valid evidence of absence; local cleanup
can proceed if every other proof passes. A present associated remote branch
must independently be an ancestor of the exact target.

Audit reads the associated remote's live advertisement and fetches the exact
branch tip when its objects are not already available through the target
history. Apply repeats the advertisement and required object checks. A remote
that cannot be contacted or authenticated makes the ledger incomplete.

## 9. Evidence ledger

### 9.1 Canonical JSON

Audit writes UTF-8 JSON with:

- schema version;
- `BuildIdentity`;
- audit time and normalized roots;
- complete repository, target, worktree, payload, and ref snapshots;
- candidate decisions and blocker codes;
- completeness state;
- content digest.

The digest is SHA-256 over canonical JSON with the digest field omitted:

```text
sort_keys = true
separators = (",", ":")
ensure_ascii = false
```

The generated JSON Schema is bundled in the wheel and versioned with the report
schema. Reading a ledger must pass all of:

1. `json.loads`;
2. bundled JSON Schema validation;
3. strict typed-model decoding;
4. content-digest verification;
5. supported schema and policy-version checks.

Unknown fields are rejected. Existing ledger files are never overwritten.

If any repository cannot be audited completely, the ledger records
`complete: false`, no apply is permitted from it, and the audit command exits
nonzero. The partial evidence remains available for diagnosis.

### 9.2 Human output

The terminal table includes:

- repository;
- worktree path;
- branch;
- estimated disk size;
- local tip;
- associated remote tip or absence;
- target ref and tip;
- verdict;
- blocker summary;
- stable candidate ID.

The table is a view of the typed evidence, never a separate decision path.

## 10. CLI contract

```bash
pixi run sheriff audit ~/Code/CADCAM --output audit.json
pixi run sheriff audit repo-a repo-b --target upstream/trunk --output audit.json

# Revalidate selected evidence; perform no cleanup mutation.
pixi run sheriff apply audit.json --all-removable
pixi run sheriff apply audit.json --candidate <id>

# Revalidate, then execute.
pixi run sheriff apply audit.json --all-removable --execute
pixi run sheriff apply audit.json --candidate <id> --execute
```

`apply` requires exactly one selection mode: one or more `--candidate` values,
or `--all-removable`. `--execute` is the only mutation switch. There is no
interactive confirmation, force switch, fallback target, or best-effort
continuation mode.

Exit codes are stable:

- `0`: requested operation completed; an audit may contain ordinary blocked
  candidates while still being complete;
- `2`: invalid CLI use;
- `3`: incomplete audit or invalid evidence ledger;
- `4`: revalidation or state-drift failure;
- `5`: cleanup operation failed after execution began.

Every CLI command is a project entry point and a Pixi task. There are no wrapper
scripts.

## 11. Apply protocol

### 11.1 Whole-set preflight

Before mutation, apply:

1. validates schema, typed model, digest, tool compatibility, and completeness;
2. resolves the explicit candidate selection;
3. rediscovers every involved repository;
4. contacts each authoritative remote and fetches each target;
5. reconstructs every selected proof;
6. requires exact equality with the audited repository identity, paths, refs,
   local tips, remote tips, target tips, attachment, lock state, payload state,
   and cache inventory.

Any mismatch aborts the whole selected set before cleanup mutation.

### 11.2 Per-candidate execution

Candidates execute in stable repository/path order. Immediately before each
candidate, the tool repeats its live proof. It then performs:

1. create immutable local recovery refs for the audited local and remote tips;
2. remove only the exact, revalidated allowlisted cache inventory;
3. remove the linked worktree through Dulwich with `force=False`;
4. delete the local ref only if it still equals the audited local OID;
5. delete the remote ref only if the server advertises the audited remote OID;
6. prune stale worktree metadata;
7. re-audit the repository and write a new immutable apply-result ledger.

Recovery refs use:

```text
refs/worktree-sheriff/receipts/<audit-digest>/<candidate-id>/local
refs/worktree-sheriff/receipts/<audit-digest>/<candidate-id>/remote
```

Each ref must be absent or already equal the intended OID. A conflicting
receipt stops execution. Receipts are intentionally retained by version 1 and
are documented in the apply-result ledger so recovery does not depend on
reflogs or object-retention timing.

Remote deletion uses Dulwich's `send_pack` update callback. The callback sees
server-advertised refs and emits a delete update only for the exact expected
OID. A missing or changed ref is `ReferenceDriftError`, not success.

The protocol is monotonic but not globally atomic. A later failure can leave
redundant state:

- worktree removed but local branch retained;
- local branch removed but remote branch retained;
- cleanup complete but metadata not yet pruned.

These states retain extra refs, never fewer recovery refs. Apply stops at the
first failure and writes a failure result describing receipts, completed steps,
and pending steps. It does not continue to unrelated candidates.

## 12. Error model

Audit blockers are typed data, not exceptions. Infrastructure and contract
failures use named exceptions:

- `RepositoryDiscoveryError`
- `WorktreeRegistryError`
- `TargetResolutionError`
- `RemoteAuthenticationError`
- `RemoteTransportError`
- `MissingObjectError`
- `UnsupportedRepositoryStateError`
- `EvidenceSchemaError`
- `EvidenceDigestMismatchError`
- `EvidenceDriftError`
- `ReferenceDriftError`
- `RecoveryReceiptError`
- `CacheBoundaryError`
- `WorktreeRemovalError`
- `LocalReferenceDeletionError`
- `RemoteReferenceDeletionError`
- `ApplyResultWriteError`

CLI handlers translate these once into concise messages and stable exit codes.
Lower layers never catch broad exceptions to continue silently.

## 13. Module boundaries

Each file has one responsibility:

```text
src/worktree_sheriff/
  cli.py                 command parsing and exit-code translation
  paths.py               validated path identities
  identities.py          OIDs, refs, digests, BuildIdentity
  evidence.py            immutable evidence models
  blockers.py            stable blocker vocabulary
  errors.py              named exception model
  policy.py              pure removability decision
  discovery.py           collection and repository discovery
  payloads.py            status, ignored cache, submodule evidence
  targets.py             authoritative target resolution
  branches.py            local/remote association and ancestry proofs
  receipts.py            content-addressed recovery refs
  dulwich_adapter.py     bounded Dulwich API surface
  credentials.py         explicit credential-provider boundary
  ledger.py              canonical JSON, schema, and digests
  audit.py               typed audit pipeline orchestration
  apply.py               preflight and monotonic execution
  rendering.py           Rich human table
```

If a module begins serving multiple consumers with different change rates, it
is decomposed before growth, not after reaching the file-size limit.

The audit pipeline is a sequence of typed transformations:

```text
AuditRoots
  -> RepositoryRoots
  -> RepositorySnapshots
  -> TargetSnapshots
  -> WorktreeSnapshots
  -> PayloadAndBranchProofs
  -> CandidateDecisions
  -> AuditLedger
```

Apply consumes only `AuditLedger` and produces `ApplyResultLedger`.

## 14. Packaging and documentation

All Python, dependency, Pixi, test, lint, type-check, coverage, and build
configuration lives in `pyproject.toml`. Pixi uses `[tool.pixi.workspace]`;
there is no `pixi.toml`.

MkDocs requires one minimal `mkdocs.yml`; it contains only MkDocs-native site
navigation and plugin/theme declarations.

The documentation set is:

- `index.md`: BLUF, safety promise, and first audit;
- `architecture.md`: typed data flow and Git boundary;
- `safety.md`: formal safety thesis, threat model, and non-guarantees;
- `evidence.md`: schema, digest, and `BuildIdentity`;
- `cli.md`: commands, exit codes, and selection;
- `failures.md`: blocker and exception taxonomy with receipt-based recovery;
- `examples.md`: clean, dirty, unpushed, ignored, ambiguous, and raced cases;
- `development.md`: Pixi tasks, TDD, contract tests, and release gates;
- generated API reference through mkdocstrings.

Documentation uses Markdown, Google-style Python docstrings, fenced code blocks
with language identifiers, Material admonitions, and strict builds.

## 15. Test and verification strategy

Implementation follows red-green-refactor TDD. No test is skipped or xfailed.

### 15.1 Pure policy tests

Table-driven tests cover every blocker individually and in interaction.
Hypothesis generates proof-state combinations and asserts:

```text
any blocker or unknown proof => verdict != REMOVABLE
REMOVABLE => every required proof is true and evidence is complete
```

### 15.2 Dulwich integration tests

Real temporary repositories cover:

- clean and dirty linked worktrees;
- staged, unstaged, untracked, and ignored payloads;
- the exact cache allowlist and unknown ignored payloads;
- attached, detached, locked, missing, and stale registrations;
- conservative rejection of every gitlink/submodule state;
- local ancestry and divergent histories;
- explicit and remote-default targets;
- shallow and missing-object rejection;
- sheriff-gated worktree removal and metadata pruning.

### 15.3 Remote race tests

Local bare repositories act as remotes. Tests advance:

- the target after audit;
- the remote candidate branch after audit;
- the local branch after audit;
- the payload between preflight and per-candidate execution.

Every race must stop deletion of the changed state. The remote test verifies
the server-side exact-OID conditional delete, not merely a client-side check.
Tests also force-move the target after final revalidation and prove that local
and remote candidate tips remain reachable through recovery receipts.

### 15.4 Boundary contract tests

- JSON round-trips through `json.loads`, bundled JSON Schema, strict typed
  decoding, and digest verification.
- C Git contract tests compare stable worktree/status/ancestry behavior.
- A built wheel installs in an isolated Pixi test environment and exposes the
  console entry point, schema, and MkDocs API objects.
- MkDocs builds with `--strict`.

### 15.5 Required gates

Pixi tasks provide:

```text
ruff check
ruff format --check
mypy --strict
pytest --testmon -n auto
pytest -n auto
coverage
python -m build
mkdocs build --strict
```

After Python changes, affected tests run with `--testmon -n auto`; the full
suite runs with `-n auto` before publication.

GitHub Actions runs Linux and macOS jobs with concurrency cancellation enabled.
CI invokes only Pixi tasks so local and remote gates share one contract.

## 16. Acceptance criteria

Version 1 is complete only when:

1. A CADCAM collection audit produces a complete, schema-valid,
   content-addressed ledger and readable table.
2. Dirty, untracked, unknown ignored, detached, locked, shallow, missing-object,
   unpushed, and ambiguous cases are blocked by tests and a live audit.
3. A known clean, exact-ancestor linked worktree can be removed without force.
4. Local ref deletion uses exact-OID compare-and-delete.
5. Remote ref deletion is rejected when the server advertises any OID other
   than the audited OID.
6. Recovery receipts retain every deleted local and remote candidate tip,
   including across a concurrent target force-move.
7. Apply rejects target, branch, payload, registry, or policy drift before
   deleting the changed state.
8. Evidence passes JSON, schema, typed-model, digest, and built-wheel contracts.
9. Ruff, strict mypy, parallel pytest, coverage, build, and strict MkDocs gates
   pass on Linux and macOS.
10. The GitHub repository is private and the published branch tip matches the
   verified local commit.

## 17. Explicit design consequences

- Safety has false negatives by design. Squash-merged or rebased work may remain
  until a human chooses another proof policy in a future version.
- Repository advancement invalidates a ledger rather than being silently
  reinterpreted.
- Unknown ignored output is treated as work, not trash.
- Remote branch existence does not itself create risk; its exact tip and
  containment do.
- Unpushed work and dirty state are preservation guards even when a branch name
  appears in a merged listing.
- Cleanup order maximizes recoverability: retain tips under content-addressed
  recovery refs, revalidate the payload, remove the worktree, exact-delete
  branches, then prune metadata.
- Version 1 intentionally accumulates tiny recovery refs while reclaiming
  worktree payloads. Receipt pruning requires a separately designed policy.

## 18. Upstream references

- [Dulwich documentation](https://dulwich.readthedocs.io/)
- [Dulwich worktree API](https://www.dulwich.io/api/dulwich.worktree.html)
- [Dulwich porcelain API](https://www.dulwich.io/api/dulwich.porcelain.html)
- [Dulwich client API](https://www.dulwich.io/api/dulwich.client.html)
- [Git worktree documentation](https://git-scm.com/docs/git-worktree)
