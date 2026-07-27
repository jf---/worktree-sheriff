# Worktree Sheriff V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a fail-closed Python 3.12 CLI that audits linked Git worktrees, writes content-addressed evidence, and removes only fully revalidated exact-ancestor candidates.

**Architecture:** A typed audit pipeline uses Dulwich for repository, worktree, status, graph, ref, and transport semantics. Pure policy converts immutable evidence into verdicts; apply accepts only a verified ledger, repeats the complete audit, retains branch tips under recovery refs, and performs compare-and-delete mutations in a monotonic sequence.

**Tech Stack:** Python 3.12, Dulwich 1.2.12, Pydantic 2, jsonschema, Typer, Rich, Hypothesis, pytest/xdist/testmon, Ruff, mypy strict, Pixi, MkDocs Material, mkdocstrings, Hatchling.

## Global Constraints

- Work only on `feature/worktree-sheriff-v1`; never mutate `main` or `master`.
- Set author and committer to `Jelle Feringa <jelleferinga@gmail.com>` for every commit.
- Python is `>=3.12,<3.13`.
- Dulwich is `>=1.2.12,<1.3`; `pixi.lock` pins the exact resolution.
- Dulwich is the sole production Git semantics engine. The installed Git executable is used only by the HTTPS credential-helper boundary and test oracles.
- Sheriff's immediately preceding payload revalidation is the authoritative cleanliness gate. Always call Dulwich worktree removal with `force=False`, but do not claim Dulwich independently repeats the dirty-state proof.
- Never expose a force option, fallback target, recursive discovery mode, stash, reset, repair, or best-effort continuation.
- All paths cross domain boundaries through `pathlib.Path`; do not use `os.path`.
- `__init__.py` stays minimal and never defines `__all__`. This explicit user policy overrides the generic ETH review checklist.
- Types carry identities and units: use `NewType` for paths, refs, OIDs, digests, candidate IDs, and byte counts.
- Pydantic evidence models are frozen, strict, and reject unknown fields.
- Every infrastructure failure has a named exception; audit blockers are typed data.
- No conditional imports, dependency fallbacks, `HAS_*` flags, skips, skipifs, or xfails.
- Every Python change runs `pixi run testmon <focused tests>`; that task includes `pytest --testmon -n auto`.
- Every full test run uses `pytest -n auto`.
- All dependency, Pixi, Ruff, mypy, pytest, coverage, and build configuration lives in `pyproject.toml`.
- MkDocs uses one minimal `mkdocs.yml`; documentation is Markdown with Google-style docstrings.
- The design source is `docs/superpowers/specs/2026-07-26-worktree-sheriff-design.md`.
- Do not execute cleanup against `~/Code/CADCAM`; version 1 acceptance performs a live audit only. Cleanup requires a separate explicit user selection.

## File Map

```text
pyproject.toml
pixi.lock
mkdocs.yml
.github/workflows/ci.yml
src/worktree_sheriff/__init__.py
src/worktree_sheriff/cli.py
src/worktree_sheriff/paths.py
src/worktree_sheriff/identities.py
src/worktree_sheriff/evidence.py
src/worktree_sheriff/blockers.py
src/worktree_sheriff/errors.py
src/worktree_sheriff/policy.py
src/worktree_sheriff/discovery.py
src/worktree_sheriff/payloads.py
src/worktree_sheriff/targets.py
src/worktree_sheriff/branches.py
src/worktree_sheriff/receipts.py
src/worktree_sheriff/dulwich_adapter.py
src/worktree_sheriff/credentials.py
src/worktree_sheriff/ledger.py
src/worktree_sheriff/audit.py
src/worktree_sheriff/apply.py
src/worktree_sheriff/rendering.py
src/worktree_sheriff/schemas/audit-v1.schema.json
src/worktree_sheriff/schemas/apply-result-v1.schema.json
tests/support/git.py
tests/support/cgit_oracle.py
tests/unit/test_paths.py
tests/unit/test_identities.py
tests/unit/test_evidence.py
tests/unit/test_ledger.py
tests/unit/test_policy.py
tests/unit/test_credentials.py
tests/unit/test_payloads.py
tests/unit/test_branches.py
tests/unit/test_receipts.py
tests/unit/test_apply_selection.py
tests/integration/test_discovery.py
tests/integration/test_dulwich_contract.py
tests/integration/test_payload_scan.py
tests/integration/test_target_fetch.py
tests/integration/test_audit_pipeline.py
tests/integration/test_apply_preflight.py
tests/integration/test_apply_execution.py
tests/integration/test_remote_ref_race.py
tests/contract/test_json_schema.py
tests/contract/test_cli.py
tests/contract/test_wheel.py
docs/index.md
docs/architecture.md
docs/safety.md
docs/evidence.md
docs/cli.md
docs/failures.md
docs/examples.md
docs/development.md
docs/api.md
```

---

### Task 1: Package, Pixi, and CLI Skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `src/worktree_sheriff/__init__.py`
- Create: `tests/unit/test_cli_smoke.py`
- Create: `src/worktree_sheriff/cli.py`
- Create: `pixi.lock`

**Interfaces:**
- Produces: `worktree_sheriff.cli.app: typer.Typer`
- Produces: console entry point `worktree-sheriff`
- Produces: Pixi tasks `sheriff`, `test`, `testmon`, `lint`, `format-check`, `typecheck`, `coverage`, `build`, `docs`, `schema`, `check`

- [ ] **Step 1: Create the project and Pixi contract**

Write `pyproject.toml` with these exact dependency bounds and tasks:

```toml
[build-system]
requires = ["hatchling>=1.27,<2"]
build-backend = "hatchling.build"

[project]
name = "worktree-sheriff"
version = "0.1.0"
description = "Evidence-gated cleanup for merged Git worktrees"
readme = "README.md"
requires-python = ">=3.12,<3.13"
dependencies = [
  "dulwich>=1.2.12,<1.3",
  "jsonschema>=4.25,<5",
  "pydantic>=2.11,<3",
  "rich>=14,<15",
  "typer>=0.16,<1",
]

[project.scripts]
worktree-sheriff = "worktree_sheriff.cli:app"
worktree-sheriff-schema = "worktree_sheriff.ledger:write_bundled_schemas"

[tool.pixi.workspace]
channels = ["conda-forge"]
platforms = ["osx-arm64", "linux-64"]

[tool.pixi.dependencies]
git = ">=2.45"
python = "3.12.*"

[tool.pixi.pypi-dependencies]
worktree-sheriff = { path = ".", editable = true }
build = ">=1.3,<2"
coverage = ">=7.10,<8"
hypothesis = ">=6.138,<7"
mkdocs-material = ">=9.6,<10"
mkdocstrings-python = ">=1.16,<2"
mypy = ">=1.17,<2"
pytest = ">=8.4,<9"
pytest-testmon = ">=2.1,<3"
pytest-xdist = ">=3.8,<4"
ruff = ">=0.12,<1"

[tool.pixi.tasks]
sheriff = "worktree-sheriff"
test = "pytest -n auto"
testmon = "pytest --testmon -n auto"
lint = "ruff check ."
format = "ruff format ."
format-check = "ruff format --check ."
typecheck = "mypy --strict src tests"
_coverage-run = "coverage run -m pytest -n auto"
_coverage-report = "coverage report --fail-under=95"
coverage = { depends-on = ["_coverage-run", "_coverage-report"] }
build = "python -m build"
docs = "mkdocs build --strict"
schema = "worktree-sheriff-schema"
check = { depends-on = ["lint", "format-check", "typecheck", "test", "coverage", "build", "docs"] }

[tool.pytest.ini_options]
addopts = ["--strict-config", "--strict-markers"]
testpaths = ["tests"]

[tool.ruff]
line-length = 88
target-version = "py312"

[tool.ruff.lint]
select = ["ALL"]
ignore = ["COM812", "D203", "D213"]

[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = ["D100", "D101", "D102", "D103", "D104", "PLR2004", "S101"]

[tool.ruff.format]
docstring-code-format = true

[tool.mypy]
python_version = "3.12"
strict = true
packages = ["worktree_sheriff"]

[tool.coverage.run]
branch = true
source = ["worktree_sheriff"]

[tool.coverage.report]
show_missing = true
skip_covered = true

[tool.hatch.build.targets.wheel]
packages = ["src/worktree_sheriff"]

[tool.hatch.build.targets.sdist]
include = ["src", "tests", "docs", "mkdocs.yml", "pyproject.toml"]
```

Create an empty `src/worktree_sheriff/__init__.py`. Create `README.md` with one
sentence linking to the MkDocs site source:

```markdown
# Worktree Sheriff

Evidence-gated cleanup for merged Git worktrees; see `docs/index.md`.
```

Run: `pixi install`

Expected: PASS and create `pixi.lock` with Python 3.12 and Dulwich 1.2.12 or a
newer 1.2.x release below 1.3.

- [ ] **Step 2: Write the failing CLI smoke test**

```python
from typer.testing import CliRunner

from worktree_sheriff.cli import app


def test_root_help_names_the_audit_and_apply_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "audit" in result.stdout
    assert "apply" in result.stdout
```

- [ ] **Step 3: Run the test and verify red**

Run: `pixi run testmon tests/unit/test_cli_smoke.py`

Expected: FAIL with `ModuleNotFoundError: worktree_sheriff.cli`.

- [ ] **Step 4: Implement the minimal command group**

```python
"""Command-line interface for Worktree Sheriff."""

import typer

app = typer.Typer(
    help="Audit and remove only evidence-proven Git worktrees.",
    no_args_is_help=True,
)


@app.command()
def audit() -> None:
    """Audit registered linked worktrees without deleting them."""


@app.command()
def apply() -> None:
    """Revalidate a prior audit ledger without deleting by default."""
```

- [ ] **Step 5: Verify the focused gate**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_cli_smoke.py`

Run: `pixi run lint`

Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add README.md pyproject.toml pixi.lock src/worktree_sheriff tests/unit/test_cli_smoke.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "scaffold sheriff package"
```

### Task 2: Domain Identities, Evidence, and Errors

**Files:**
- Create: `src/worktree_sheriff/errors.py`
- Create: `src/worktree_sheriff/paths.py`
- Create: `src/worktree_sheriff/identities.py`
- Create: `src/worktree_sheriff/evidence.py`
- Create: `tests/unit/test_paths.py`
- Create: `tests/unit/test_identities.py`
- Create: `tests/unit/test_evidence.py`

**Interfaces:**
- Produces: `repository_root(path: Path) -> RepositoryRoot`
- Produces: `common_git_directory(path: Path) -> CommonGitDirectory`
- Produces: `worktree_root(path: Path) -> WorktreeRoot`
- Produces: `object_id(value: bytes | str) -> ObjectId`
- Produces: `ref_name(value: bytes | str) -> RefName`
- Produces: `content_digest(value: str) -> ContentDigest`
- Produces: frozen evidence models named in the approved specification
- Produces: named exceptions in `errors.py`

- [ ] **Step 1: Write failing identity and evidence tests**

```python
from pathlib import Path

import pytest
from pydantic import ValidationError

from worktree_sheriff.errors import InvalidObjectIdError
from worktree_sheriff.evidence import RepositorySnapshot
from worktree_sheriff.identities import object_id
from worktree_sheriff.paths import common_git_directory, repository_root


def test_repository_root_is_canonical(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()

    assert Path(repository_root(root / ".." / "repo")) == root.resolve()


def test_object_id_rejects_non_hex_data() -> None:
    with pytest.raises(InvalidObjectIdError):
        object_id("not-an-object-id")


def test_repository_snapshot_is_frozen_and_forbids_unknown_fields(
    tmp_path: Path,
) -> None:
    root = repository_root(tmp_path)
    common = common_git_directory(tmp_path)
    snapshot = RepositorySnapshot.build(
        root=root,
        common_git_directory=common,
        shallow=False,
    )

    with pytest.raises(ValidationError):
        RepositorySnapshot.model_validate(
            {
                **snapshot.model_dump(),
                "unknown": "value",
            }
        )
```

Add separate tests that accept 40- and 64-character lowercase hexadecimal
OIDs, normalize byte OIDs, reject relative refs, reject negative byte counts,
and reject non-absolute paths.

- [ ] **Step 2: Run the tests and verify red**

Run: `pixi run testmon tests/unit/test_paths.py tests/unit/test_identities.py tests/unit/test_evidence.py`

Expected: FAIL because the domain modules do not exist.

- [ ] **Step 3: Implement named failures and path identities**

`errors.py` defines one shallow base plus named leaves:

```python
"""Named failure modes for Worktree Sheriff."""


class SheriffError(RuntimeError):
    """Base class for operational failures."""


class InvalidPathIdentityError(SheriffError):
    """A path could not satisfy a domain identity."""


class InvalidObjectIdError(SheriffError):
    """A Git object ID was malformed."""


class InvalidRefNameError(SheriffError):
    """A Git ref name was malformed."""


class InvalidDigestError(SheriffError):
    """A content digest was malformed."""


class InvalidByteCountError(SheriffError):
    """A byte count was negative or malformed."""
```

Define every approved operational exception as a direct `SheriffError`
subclass: `RepositoryDiscoveryError`, `WorktreeRegistryError`,
`TargetResolutionError`, `RemoteAuthenticationError`, `RemoteTransportError`,
`MissingObjectError`, `UnsupportedRepositoryStateError`,
`EvidenceSchemaError`, `EvidenceDigestMismatchError`, `EvidenceDriftError`,
`ReferenceDriftError`, `RecoveryReceiptError`, `CacheBoundaryError`,
`WorktreeRemovalError`, `LocalReferenceDeletionError`,
`RemoteReferenceDeletionError`, and `ApplyResultWriteError`.

`paths.py` uses `NewType` and `pathlib` only:

```python
"""Validated filesystem identities."""

from pathlib import Path
from typing import NewType

from worktree_sheriff.errors import InvalidPathIdentityError

RepositoryRoot = NewType("RepositoryRoot", Path)
CommonGitDirectory = NewType("CommonGitDirectory", Path)
WorktreeRoot = NewType("WorktreeRoot", Path)


def _absolute_directory(path: Path) -> Path:
    try:
        resolved = path.expanduser().resolve(strict=True)
    except OSError as error:
        raise InvalidPathIdentityError(f"unresolvable directory: {path}") from error
    if not resolved.is_dir():
        raise InvalidPathIdentityError(f"expected directory, got: {resolved}")
    return resolved


def repository_root(path: Path) -> RepositoryRoot:
    """Build a canonical repository-root identity."""
    return RepositoryRoot(_absolute_directory(path))
```

Implement the analogous common-Git-directory and worktree-root factories with
the same helper.

- [ ] **Step 4: Implement Git identities**

Use Dulwich's `check_ref_format` rather than recreating Git ref syntax.

```python
"""Validated Git and artifact identities."""

from re import fullmatch
from typing import NewType

from dulwich.refs import check_ref_format

from worktree_sheriff.errors import (
    InvalidDigestError,
    InvalidObjectIdError,
    InvalidRefNameError,
)

SHA1_HEX_LENGTH = 40
SHA256_HEX_LENGTH = 64
HEX_PATTERN = r"[0-9a-f]+"

ObjectId = NewType("ObjectId", str)
RefName = NewType("RefName", str)
RemoteName = NewType("RemoteName", str)
CandidateId = NewType("CandidateId", str)
ContentDigest = NewType("ContentDigest", str)
SchemaVersion = NewType("SchemaVersion", str)
ByteCount = NewType("ByteCount", int)


def object_id(value: bytes | str) -> ObjectId:
    """Build a normalized hexadecimal Git object identity."""
    text = value.decode("ascii") if isinstance(value, bytes) else value
    if len(text) not in {SHA1_HEX_LENGTH, SHA256_HEX_LENGTH}:
        raise InvalidObjectIdError(f"unsupported object-id length: {len(text)}")
    if fullmatch(HEX_PATTERN, text) is None:
        raise InvalidObjectIdError(f"object id is not lowercase hex: {text!r}")
    return ObjectId(text)


def ref_name(value: bytes | str) -> RefName:
    """Build a validated full Git ref name."""
    raw = value if isinstance(value, bytes) else value.encode("utf-8")
    if not raw.startswith(b"refs/") or not check_ref_format(raw):
        raise InvalidRefNameError(f"invalid full ref name: {raw!r}")
    return RefName(raw.decode("utf-8"))
```

Implement `content_digest`, `candidate_id`, `remote_name`, `schema_version`,
and `byte_count` with explicit validation and named errors.

- [ ] **Step 5: Implement frozen evidence models**

Use one shared configuration value, not a class hierarchy:

```python
MODEL_CONFIG = ConfigDict(frozen=True, strict=True, extra="forbid")
Verdict = Literal["REMOVABLE", "BLOCKED", "NOT_A_CANDIDATE"]
EntryKind = Literal["file", "directory", "symlink"]
```

Implement these exact models and fields:

```text
BuildIdentity
  tool_version: str
  python_version: str
  dulwich_version: str
  schema_version: SchemaVersion
  policy_digest: ContentDigest
  input_digest: ContentDigest

RepositorySnapshot
  root: RepositoryRoot
  common_git_directory: CommonGitDirectory
  shallow: bool

TargetSnapshot
  remote: RemoteName
  ref: RefName
  advertised_oid: ObjectId
  fetched_oid: ObjectId

WorktreeSnapshot
  root: WorktreeRoot
  head_oid: ObjectId | None
  branch_ref: RefName | None
  primary: bool
  detached: bool
  locked: bool
  prunable: bool
  disk_bytes: ByteCount

RegisteredWorktree
  root: WorktreeRoot
  head_oid: ObjectId | None
  branch_ref: RefName | None
  primary: bool
  detached: bool
  locked: bool
  prunable: bool

IgnoredEntry
  relative_path: str
  kind: EntryKind
  byte_count: ByteCount
  allowlisted: bool
  env_file: bool

PayloadProof
  staged: tuple[str, ...]
  unstaged: tuple[str, ...]
  untracked: tuple[str, ...]
  ignored: tuple[IgnoredEntry, ...]
  gitlinks: tuple[str, ...]
  cache_inventory_digest: ContentDigest

PayloadScan
  proof: PayloadProof
  disk_bytes: ByteCount

LocalBranchProof
  ref: RefName
  tip: ObjectId
  ancestor_of_target: bool

RemoteBranchProof
  remote: RemoteName | None
  ref: RefName | None
  tip: ObjectId | None
  exists: bool
  ancestor_of_target: bool | None
  ambiguous: bool

CandidateDecision
  candidate_id: CandidateId
  verdict: Verdict
  blockers: tuple[str, ...]
```

Each model has a `build` classmethod for cross-field invariants. Examples:
`TargetSnapshot.build` requires advertised and fetched OIDs to match;
`RemoteBranchProof.build` requires all three remote/ref/tip values when
`exists=True` and requires all three to be `None` when `exists=False`.

- [ ] **Step 6: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_paths.py tests/unit/test_identities.py tests/unit/test_evidence.py`

Run: `pixi run typecheck`

Expected: all PASS.

```bash
git add src/worktree_sheriff/errors.py src/worktree_sheriff/paths.py src/worktree_sheriff/identities.py src/worktree_sheriff/evidence.py tests/unit/test_paths.py tests/unit/test_identities.py tests/unit/test_evidence.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add evidence identities"
```

### Task 3: Canonical Ledgers, Schemas, and Build Identity

**Files:**
- Create: `src/worktree_sheriff/ledger.py`
- Create: `src/worktree_sheriff/schemas/audit-v1.schema.json`
- Create: `src/worktree_sheriff/schemas/apply-result-v1.schema.json`
- Create: `tests/unit/test_ledger.py`
- Create: `tests/contract/test_json_schema.py`
- Modify: `src/worktree_sheriff/evidence.py`

**Interfaces:**
- Produces: `AuditLedger.build(unsigned: UnsignedAuditLedger) -> AuditLedger`
- Produces: `ApplyResultLedger.build(unsigned: UnsignedApplyResultLedger) -> ApplyResultLedger`
- Produces: `canonical_json(value: Mapping[str, object]) -> bytes`
- Produces: `read_audit_ledger(path: Path) -> AuditLedger`
- Produces: `write_audit_ledger(path: Path, ledger: AuditLedger) -> None`
- Produces: `write_bundled_schemas() -> None`

- [ ] **Step 1: Write failing round-trip and tamper tests**

```python
import json
from pathlib import Path

import pytest

from worktree_sheriff.errors import EvidenceDigestMismatchError
from worktree_sheriff.ledger import read_audit_ledger, write_audit_ledger


def test_audit_ledger_round_trips_through_json_and_schema(
    tmp_path: Path,
    complete_audit_ledger: AuditLedger,
) -> None:
    path = tmp_path / "audit.json"

    write_audit_ledger(path, complete_audit_ledger)

    assert json.loads(path.read_text(encoding="utf-8"))["complete"] is True
    assert read_audit_ledger(path) == complete_audit_ledger


def test_tampered_ledger_fails_digest_validation(
    tmp_path: Path,
    complete_audit_ledger: AuditLedger,
) -> None:
    path = tmp_path / "audit.json"
    write_audit_ledger(path, complete_audit_ledger)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["complete"] = False
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(EvidenceDigestMismatchError):
        read_audit_ledger(path)
```

Add exact tests for unknown-field rejection, unsupported schema version,
existing-output refusal, malformed JSON, schema mismatch, deterministic
ordering, and policy-digest mismatch.

- [ ] **Step 2: Run the tests and verify red**

Run: `pixi run testmon tests/unit/test_ledger.py tests/contract/test_json_schema.py`

Expected: FAIL because ledger aggregates and serialization do not exist.

- [ ] **Step 3: Add aggregate evidence models**

Add:

```text
CandidateEvidence
  repository: RepositorySnapshot
  target: TargetSnapshot
  worktree: WorktreeSnapshot
  payload: PayloadProof
  local_branch: LocalBranchProof | None
  remote_branch: RemoteBranchProof
  decision: CandidateDecision

RepositoryAudit
  repository: RepositorySnapshot
  target: TargetSnapshot | None
  candidates: tuple[CandidateEvidence, ...]
  failures: tuple[str, ...]

UnsignedAuditLedger
  schema_version: SchemaVersion
  build_identity: BuildIdentity
  audited_at: datetime
  roots: tuple[RepositoryRoot, ...]
  complete: bool
  repositories: tuple[RepositoryAudit, ...]

AuditLedger
  all UnsignedAuditLedger fields
  content_digest: ContentDigest

RecoveryReceipt
  ref: RefName
  tip: ObjectId
  role: Literal["local", "remote"]

CandidateApplyResult
  candidate_id: CandidateId
  receipts: tuple[RecoveryReceipt, ...]
  completed_steps: tuple[str, ...]
  pending_steps: tuple[str, ...]
  failure: str | None

UnsignedApplyResultLedger
  schema_version: SchemaVersion
  audit_digest: ContentDigest
  applied_at: datetime
  execute: bool
  complete: bool
  candidates: tuple[CandidateApplyResult, ...]

ApplyResultLedger
  all UnsignedApplyResultLedger fields
  content_digest: ContentDigest
```

- [ ] **Step 4: Implement canonical serialization**

```python
def canonical_json(value: Mapping[str, object]) -> bytes:
    """Encode a mapping with the report's canonical JSON contract."""
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def digest_model(model: BaseModel, *, excluded_field: str) -> ContentDigest:
    """Digest a model after removing its self-referential digest field."""
    payload = model.model_dump(mode="json", exclude={excluded_field})
    return content_digest(sha256(canonical_json(payload)).hexdigest())
```

`AuditLedger.build` and `ApplyResultLedger.build` construct unsigned models,
calculate the digest, and then construct the signed model. `BuildIdentity.build`
records package versions through `importlib.metadata.version`, the exact
schema version, a SHA-256 digest of the cache/blocker policy, and a SHA-256
digest of normalized roots plus target selection.

- [ ] **Step 5: Implement strict read/write and checked-in schemas**

`read_audit_ledger` performs this order:

```text
Path.read_text(encoding="utf-8")
-> json.loads
-> jsonschema.validate with bundled audit-v1 schema
-> AuditLedger.model_validate
-> recompute content digest
-> compare schema and policy versions
```

Open outputs with mode `"x"` so evidence is immutable. Translate JSON,
schema, Pydantic, and I/O failures into the exact named evidence exception.

`write_bundled_schemas` writes
`AuditLedger.model_json_schema()` and
`ApplyResultLedger.model_json_schema()` with sorted, indented JSON and a final
newline. Run it through the Pixi `schema` task.

- [ ] **Step 6: Verify and commit**

Run: `pixi run schema`

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_ledger.py tests/contract/test_json_schema.py`

Run: `pixi run typecheck`

Expected: all PASS; `git diff --exit-code -- src/worktree_sheriff/schemas`
after a second `pixi run schema` proves schema generation is deterministic.

```bash
git add src/worktree_sheriff/evidence.py src/worktree_sheriff/ledger.py src/worktree_sheriff/schemas tests/unit/test_ledger.py tests/contract/test_json_schema.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add evidence ledgers"
```

### Task 4: Fail-Closed Removal Policy

**Files:**
- Create: `src/worktree_sheriff/blockers.py`
- Create: `src/worktree_sheriff/policy.py`
- Create: `tests/unit/test_policy.py`

**Interfaces:**
- Produces: `candidate_id_for(repository, worktree, branch) -> CandidateId`
- Produces: `decide_candidate` with the exact keyword-only signature shown in Step 4
- Consumes: typed snapshots and proofs from Tasks 2 and 3

- [ ] **Step 1: Write table-driven and property-based failing tests**

Define a complete removable fixture and parameterize every blocker:

```python
@pytest.mark.parametrize(
    ("mutation", "expected_code"),
    [
        (replace_worktree(primary=True), PRIMARY_WORKTREE),
        (replace_worktree(detached=True), DETACHED_HEAD),
        (replace_worktree(locked=True), LOCKED_WORKTREE),
        (replace_payload(staged=("a.py",)), STAGED_CHANGES),
        (replace_payload(unstaged=("a.py",)), UNSTAGED_CHANGES),
        (replace_payload(untracked=("notes.txt",)), UNTRACKED_PAYLOAD),
        (replace_payload(gitlinks=("vendor/lib",)), SUBMODULE_PRESENT),
        (replace_local(ancestor_of_target=False), LOCAL_TIP_NOT_ANCESTOR),
        (replace_remote(ancestor_of_target=False), REMOTE_TIP_NOT_ANCESTOR),
        (replace_remote(ambiguous=True), AMBIGUOUS_REMOTE),
    ],
)
def test_each_failed_proof_blocks_removal(
    mutation: ProofMutation,
    expected_code: str,
) -> None:
    decision = decide_candidate(**mutation.apply(removable_proofs()))

    assert decision.verdict != "REMOVABLE"
    assert expected_code in decision.blockers
```

Use Hypothesis booleans for staged, unstaged, untracked, ignored,
gitlinks, locked, local ancestry, remote ancestry, ambiguity, shallow, and
complete evidence:

```python
@given(proof_flags())
def test_removable_implies_every_required_proof(flags: ProofFlags) -> None:
    decision = decide_candidate(**proofs_from_flags(flags))

    if decision.verdict == "REMOVABLE":
        assert flags.every_required_proof
```

- [ ] **Step 2: Run the tests and verify red**

Run: `pixi run testmon tests/unit/test_policy.py`

Expected: FAIL because blocker vocabulary and policy do not exist.

- [ ] **Step 3: Implement stable blockers without enums**

Define string constants and one `BlockerCode` `Literal` containing:

```text
UNREGISTERED_WORKTREE
PRIMARY_WORKTREE
DETACHED_HEAD
LOCKED_WORKTREE
TARGET_BRANCH
STAGED_CHANGES
UNSTAGED_CHANGES
UNTRACKED_PAYLOAD
UNKNOWN_IGNORED_PAYLOAD
ENV_FILE_PRESENT
SUBMODULE_PRESENT
LOCAL_BRANCH_MISSING
LOCAL_TIP_NOT_ANCESTOR
REMOTE_TIP_NOT_ANCESTOR
AMBIGUOUS_REMOTE
SHALLOW_REPOSITORY
MISSING_OBJECT
INCOMPLETE_EVIDENCE
```

`NOT_A_CANDIDATE` applies to primary, detached, unregistered, and target-branch
worktrees. All other failures are `BLOCKED`. Only an empty blocker tuple is
`REMOVABLE`.

- [ ] **Step 4: Implement the pure decision**

```python
def decide_candidate(
    *,
    registered: bool,
    repository: RepositorySnapshot,
    target: TargetSnapshot,
    worktree: WorktreeSnapshot,
    payload: PayloadProof,
    local_branch: LocalBranchProof | None,
    remote_branch: RemoteBranchProof,
    evidence_complete: bool,
) -> CandidateDecision:
    """Decide removability from immutable evidence without I/O."""
    blockers = collect_blockers(
        registered=registered,
        repository=repository,
        target=target,
        worktree=worktree,
        payload=payload,
        local_branch=local_branch,
        remote_branch=remote_branch,
        evidence_complete=evidence_complete,
    )
    verdict = verdict_for(blockers)
    return CandidateDecision.build(
        candidate_id=candidate_id_for(
            repository.common_git_directory,
            worktree.root,
            worktree.branch_ref,
        ),
        verdict=verdict,
        blockers=blockers,
    )
```

Sort blocker codes by the fixed order in `blockers.py`; never derive order from
a set.

- [ ] **Step 5: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_policy.py`

Run: `pixi run typecheck`

Expected: all PASS and Hypothesis finds no removable state with a failed proof.

```bash
git add src/worktree_sheriff/blockers.py src/worktree_sheriff/policy.py tests/unit/test_policy.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add fail closed policy"
```

### Task 5: Dulwich Boundary and Repository Discovery

**Files:**
- Create: `src/worktree_sheriff/dulwich_adapter.py`
- Create: `src/worktree_sheriff/discovery.py`
- Create: `tests/support/git.py`
- Create: `tests/support/cgit_oracle.py`
- Create: `tests/integration/test_discovery.py`
- Create: `tests/integration/test_dulwich_contract.py`

**Interfaces:**
- Produces: `open_repository(root: RepositoryRoot) -> Repo`
- Produces: `repository_snapshot(repo: Repo) -> RepositorySnapshot`
- Produces: `registered_worktrees(repo: Repo) -> tuple[RegisteredWorktree, ...]`
- Produces: `discover_repositories(roots: tuple[Path, ...]) -> tuple[RepositorySnapshot, ...]`
- Produces: test-only `GitFixture` and C Git oracle functions

- [ ] **Step 1: Write failing real-repository tests**

Use `tests/support/git.py` to build repositories with explicit subprocess
argument arrays, no shell, and Jelle's test identity. The fixture supports:

```text
GitFixture.create(root: Path) -> GitFixture
fixture.commit(filename: str, content: str, message: str) -> str
fixture.branch(name: str) -> None
fixture.worktree(path: Path, branch: str) -> None
fixture.lock_worktree(path: Path, reason: str) -> None
fixture.run(*args: str) -> CompletedProcess[str]
```

Write tests proving:

```python
def test_collection_discovery_is_one_level_and_deduplicates_common_dirs(
    tmp_path: Path,
) -> None:
    first = GitFixture.create(tmp_path / "first")
    second = GitFixture.create(tmp_path / "second")
    nested = GitFixture.create(tmp_path / "container" / "nested")
    linked = tmp_path / "linked"
    first.worktree(linked, "feature")

    snapshots = discover_repositories((tmp_path,))

    assert {snapshot.root for snapshot in snapshots} == {
        repository_root(first.root),
    }
    assert repository_root(second.root) not in {
        snapshot.root for snapshot in snapshots
    }
    assert nested.root not in {Path(snapshot.root) for snapshot in snapshots}
```

Add tests for a repository passed directly, a linked worktree passed directly,
locked/detached/prunable metadata, primary checkout classification, shallow
repository detection, missing path, and unreadable registration.

- [ ] **Step 2: Run integration tests and verify red**

Run: `pixi run testmon tests/integration/test_discovery.py tests/integration/test_dulwich_contract.py`

Expected: FAIL because discovery and adapter functions do not exist.

- [ ] **Step 3: Implement the bounded Dulwich adapter**

Use only public APIs:

```python
from dulwich.repo import Repo
from dulwich.worktree import list_worktrees, prune_worktrees


def open_repository(root: RepositoryRoot) -> Repo:
    """Open exactly the requested repository or linked worktree."""
    try:
        return Repo(Path(root))
    except (OSError, NotGitRepository) as error:
        raise RepositoryDiscoveryError(f"not a Git repository: {root}") from error


def registered_worktrees(repo: Repo) -> tuple[RegisteredWorktree, ...]:
    """Translate Dulwich worktree registrations into domain snapshots."""
    primary_root = Path(repo.path).resolve()
    snapshots = tuple(
        registered_worktree_from_info(info, primary_root=primary_root)
        for info in list_worktrees(repo)
    )
    return tuple(sorted(snapshots, key=lambda item: str(item.root)))
```

`repository_snapshot` uses `Path(repo.commondir())`, `repo.get_shallow()`, and
validated factories. The final `WorktreeSnapshot` is built after Task 6
supplies disk size. Translate malformed or unreadable worktree metadata into
`WorktreeRegistryError`.

- [ ] **Step 4: Implement one-level discovery and common-dir deduplication**

For each input:

1. Try to open it exactly.
2. If it is a repository, normalize to the primary worktree snapshot.
3. Otherwise iterate `root.iterdir()` directories only.
4. Try `Repo(child)` exactly; never call `Repo.discover(child)`.
5. Key results by `CommonGitDirectory`.
6. Prefer the registration marked `primary=True` as `RepositoryRoot`.
7. For collection inputs, retain only repositories with at least one linked
   registration; a repository passed directly remains a valid empty audit.
8. Return sorted snapshots.

Catch only expected `NotGitRepository`, `OSError`, and domain exceptions.
An input root that is neither a repository nor a readable collection raises
`RepositoryDiscoveryError`.

- [ ] **Step 5: Add independent C Git contracts**

`tests/support/cgit_oracle.py` parses test-only outputs from:

```text
git worktree list --porcelain
git status --porcelain=v1 --untracked-files=all --ignored=matching
git merge-base --is-ancestor <ancestor> <descendant>
```

Contract tests compare Dulwich registrations, lock/detached state, and common
directory with C Git fixtures. Production modules never import the oracle.

- [ ] **Step 6: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/integration/test_discovery.py tests/integration/test_dulwich_contract.py`

Run: `pixi run typecheck`

Expected: all PASS on real linked worktrees.

```bash
git add src/worktree_sheriff/dulwich_adapter.py src/worktree_sheriff/discovery.py tests/support tests/integration/test_discovery.py tests/integration/test_dulwich_contract.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add repository discovery"
```

### Task 6: Payload, Cache, and Submodule Evidence

**Files:**
- Create: `src/worktree_sheriff/payloads.py`
- Create: `tests/unit/test_payloads.py`
- Create: `tests/integration/test_payload_scan.py`

**Interfaces:**
- Produces: `scan_payload(worktree: WorktreeRoot) -> PayloadScan`
- Produces: `scan_ignored_entry(root, relative_path) -> tuple[IgnoredEntry, ...]`
- Consumes: Dulwich `porcelain.status` with explicit `ignored` and
  `untracked_files="all"` arguments

- [ ] **Step 1: Write failing cache-policy unit tests**

Parameterize exact classifications:

```python
@pytest.mark.parametrize(
    ("relative_path", "allowed"),
    [
        (".pixi/", True),
        (".pytest_cache/", True),
        (".ruff_cache/", True),
        (".mypy_cache/", True),
        (".hypothesis/", True),
        (".testmondata", True),
        ("pkg/__pycache__/", True),
        ("pkg/module.pyc", True),
        ("pkg/module.pyo", True),
        (".venv/", False),
        ("build/", False),
        ("dist/", False),
        ("node_modules/", False),
        (".cache/", False),
        ("outputs/", False),
        ("results/", False),
        ("pkg/.pytest_cache/", False),
    ],
)
def test_cache_allowlist_is_exact(relative_path: str, allowed: bool) -> None:
    assert is_allowlisted_cache(PurePosixPath(relative_path)) is allowed
```

Add tests that `.env` is detected at any depth, symlinks are inventoried but
never followed, byte counts reject negative values, and inventory digests are
stable under directory iteration order. A traversal-counter test requires one
filesystem traversal per worktree for disk size and ignored inventory together.

- [ ] **Step 2: Write failing real-status tests**

Create one linked worktree per case and assert distinct evidence for staged,
unstaged, untracked, allowlisted ignored, unknown ignored, and gitlink states.
For ignored separation, verify:

```python
scan = scan_payload(worktree_root(linked))
proof = scan.proof

assert proof.untracked == ("notes.txt",)
assert {entry.relative_path for entry in proof.ignored} == {
    ".pytest_cache/",
    "research-output/",
}
```

- [ ] **Step 3: Run tests and verify red**

Run: `pixi run testmon tests/unit/test_payloads.py tests/integration/test_payload_scan.py`

Expected: FAIL because payload scanning does not exist.

- [ ] **Step 4: Implement status separation and gitlink detection**

Call Dulwich status twice:

```python
clean_ignored = porcelain.status(
    repo=Path(worktree),
    ignored=False,
    untracked_files="all",
)
with_ignored = porcelain.status(
    repo=Path(worktree),
    ignored=True,
    untracked_files="all",
)
untracked = normalize_paths(clean_ignored.untracked)
ignored_roots = tuple(
    sorted(set(normalize_paths(with_ignored.untracked)) - set(untracked))
)
```

Flatten staged categories in stable key/path order. Use
`dulwich.objects.S_ISGITLINK(entry.mode)` on every index entry; any gitlink is
reported regardless of initialization state.

- [ ] **Step 5: Implement no-follow inventory and classification**

Use `Path.iterdir`, `Path.lstat`, `Path.is_symlink`, and explicit recursion.
Check `is_symlink()` before `is_dir()`. Convert every child to a relative
`PurePosixPath`; reject `..`, absolute paths, and resolved paths outside the
worktree with `CacheBoundaryError`.

The inventory digest includes sorted relative path plus entry kind, not cache
content. Byte counts use `lstat().st_size`; directories contribute their own
metadata size plus descendants. Any basename equal to `.env` sets
`env_file=True`. Descendants of an allowlisted ignored root inherit its
allowlisted classification; `.env` remains a hard blocker. Unknown ignored
roots are recorded as one non-allowlisted root entry; their descendants
contribute only to the disk total. One no-follow filesystem traversal collects
total worktree bytes and the allowlisted ignored inventory; `PayloadScan`
returns both so the audit never performs duplicate full-tree walks.

- [ ] **Step 6: Verify against the C Git status oracle**

For staged, unstaged, untracked, ignored-root, and clean fixtures, compare
normalized path sets with the test-only porcelain parser. Do not require C Git
to enumerate descendants of an ignored directory; sheriff owns that
allowlisted inventory.

- [ ] **Step 7: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_payloads.py tests/integration/test_payload_scan.py tests/integration/test_dulwich_contract.py`

Run: `pixi run typecheck`

Expected: all PASS.

```bash
git add src/worktree_sheriff/payloads.py tests/unit/test_payloads.py tests/integration/test_payload_scan.py tests/integration/test_dulwich_contract.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add payload proofs"
```

### Task 7: Credentials, Targets, and Branch Proofs

**Files:**
- Create: `src/worktree_sheriff/credentials.py`
- Create: `src/worktree_sheriff/targets.py`
- Create: `src/worktree_sheriff/branches.py`
- Create: `tests/unit/test_credentials.py`
- Create: `tests/unit/test_branches.py`
- Create: `tests/integration/test_target_fetch.py`

**Interfaces:**
- Produces: `https_credentials(url: str) -> HttpCredentials`
- Produces: `remote_session(repo: Repo, remote: RemoteName, operation: Literal["pull", "push"]) -> RemoteSession`
- Produces: `resolve_target(repo, requested: str | None) -> TargetSnapshot`
- Produces: `prove_local_branch(repo, ref, target) -> LocalBranchProof`
- Produces: `resolve_remote_branch(repo, local_ref, target) -> RemoteBranchProof`
- Produces: `is_ancestor(repo, ancestor, descendant) -> bool`

- [ ] **Step 1: Write failing credential tests**

Patch only `subprocess.run` and assert the exact credential protocol:

```python
def test_https_credentials_use_git_credential_fill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completed = subprocess.CompletedProcess(
        args=["git", "credential", "fill"],
        returncode=0,
        stdout="username=jelle\npassword=secret\n\n",
        stderr="",
    )
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: completed)

    credentials = https_credentials("https://github.com/jf---/repo.git")

    assert credentials.username == "jelle"
    assert credentials.password.get_secret_value() == "secret"
    assert "secret" not in repr(credentials)
```

Add tests for nonzero exit, missing username, missing password, unsupported URL
scheme, embedded HTTPS userinfo redaction, and proof that exception messages
and `RemoteSession` representations never contain the password.

- [ ] **Step 2: Write failing target and branch tests**

Use a local bare remote with live `HEAD` symref:

```python
def test_default_target_uses_live_remote_head(
    repository_with_bare_remote: RemoteFixture,
) -> None:
    target = resolve_target(repository_with_bare_remote.repo, requested=None)

    assert target.remote == remote_name("origin")
    assert target.ref == ref_name("refs/heads/trunk")
    assert target.advertised_oid == target.fetched_oid
```

Add explicit `upstream/trunk`, missing `origin/HEAD`, moving target during
fetch, shallow repository, missing objects, local ancestor/divergence, remote
absence, same-name association, configured upstream association, and two-live-
remote ambiguity cases.

- [ ] **Step 3: Run tests and verify red**

Run: `pixi run testmon tests/unit/test_credentials.py tests/unit/test_branches.py tests/integration/test_target_fetch.py`

Expected: FAIL because credential, target, and branch modules do not exist.

- [ ] **Step 4: Implement secret-safe HTTPS credentials**

Use:

```python
class HttpCredentials(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    username: str
    password: SecretStr
```

Resolve `git` with `shutil.which`, execute
`[git_path, "credential", "fill"]` without a shell, send
`url=<url>\n\n`, parse only `username=` and `password=`, and translate all
failures to `RemoteAuthenticationError`. Never log stdout or include it in an
exception.

- [ ] **Step 5: Implement remote session and authoritative target**

`RemoteSession` is a frozen dataclass carrying the Dulwich `GitClient`, remote
path, credential-free display URL, and remote name. Mark the client field
`repr=False`. Build it through
`dulwich.client.get_transport_and_path` with the remote URL, repository config,
and explicit operation. HTTPS passes the explicit username/password; SSH passes
no credential fallback. Local paths and `file://` URLs use Dulwich's local
transport without credentials. Strip userinfo from the display URL and reject
other schemes.

Default target resolution:

1. Read remote `origin` URL from config.
2. Call `client.get_refs(path)`.
3. Require `result.symrefs[b"HEAD"]`.
4. Require the symref target in `result.refs`.
5. Fetch exactly that OID into the repository object store.
6. Re-advertise and require the same ref/OID.

Explicit target resolution parses exactly one `<remote>/<branch>` split,
resolves `refs/heads/<branch>`, and performs the same advertise/fetch/recheck.

- [ ] **Step 6: Implement exact ancestry and remote association**

Use `dulwich.graph.can_fast_forward(repo, ancestor_bytes, descendant_bytes)`.
Translate missing objects into `MissingObjectError`.

Inspect both:

```text
branch.<short-name>.remote + branch.<short-name>.merge
<target-remote>/refs/heads/<short-name>
```

Advertise both remotes live. Select one live ref, merge identical associations,
block two distinct live refs, and record explicit absence. Fetch a live remote
tip before ancestry proof when target fetch did not supply the object.

- [ ] **Step 7: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_credentials.py tests/unit/test_branches.py tests/integration/test_target_fetch.py`

Run: `pixi run typecheck`

Expected: all PASS; no test output contains `secret`.

```bash
git add src/worktree_sheriff/credentials.py src/worktree_sheriff/targets.py src/worktree_sheriff/branches.py tests/unit/test_credentials.py tests/unit/test_branches.py tests/integration/test_target_fetch.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add branch proofs"
```

### Task 8: End-to-End Audit and Human Rendering

**Files:**
- Create: `src/worktree_sheriff/audit.py`
- Create: `src/worktree_sheriff/rendering.py`
- Create: `tests/integration/test_audit_pipeline.py`
- Create: `tests/contract/test_cli.py`
- Modify: `src/worktree_sheriff/cli.py`

**Interfaces:**
- Produces: `AuditRequest.build(roots, target) -> AuditRequest`
- Produces: `audit_repository(snapshot, requested_target) -> RepositoryAudit`
- Produces: `audit_roots(request) -> AuditLedger`
- Produces: `render_audit(ledger, console) -> None`
- Produces: CLI `audit ROOT... --output PATH [--target REMOTE/BRANCH]`

- [ ] **Step 1: Write failing pipeline and CLI tests**

Build a collection containing one removable linked worktree, one dirty linked
worktree, and one repository with an invalid remote:

```python
def test_collection_audit_writes_complete_evidence_and_blockers(
    audit_collection: AuditCollection,
    tmp_path: Path,
) -> None:
    output = tmp_path / "audit.json"
    result = CliRunner().invoke(
        app,
        ["audit", str(audit_collection.root), "--output", str(output)],
    )

    assert result.exit_code == 3
    ledger = read_audit_ledger(output)
    assert ledger.complete is False
    assert any(
        candidate.decision.verdict == "REMOVABLE"
        for repo in ledger.repositories
        for candidate in repo.candidates
    )
    assert "UNTRACKED_PAYLOAD" in result.stdout
```

Add a fully valid collection expecting exit `0`; output-refusal, explicit
target, stable candidate ordering, disk size, abbreviated OIDs in the table,
failure redaction, and detached linked-worktree `NOT_A_CANDIDATE` tests. The
primary registration is used for ownership but is not rendered as a cleanup
candidate.

- [ ] **Step 2: Run tests and verify red**

Run: `pixi run testmon tests/integration/test_audit_pipeline.py tests/contract/test_cli.py`

Expected: FAIL because audit orchestration and real CLI arguments do not exist.

- [ ] **Step 3: Implement the typed audit pipeline**

`AuditRequest` is a frozen strict model with normalized roots and optional
target text. `audit_repository` performs:

```text
registered worktrees
-> return an empty audit without contacting a remote when no linked worktree exists
-> authoritative target
-> one payload scan per linked worktree
-> WorktreeSnapshot from registration plus scanned disk bytes
-> PayloadProof from the same scan
-> local branch proof
-> remote branch proof
-> pure candidate decision
-> CandidateEvidence
```

Catch only named `SheriffError` instances at the per-repository orchestration
boundary. Record the failure type plus redacted message and set ledger
`complete=False`. Unexpected exceptions propagate and terminate the command.

Build identity uses the normalized audit request and policy constants. Sort
repositories by common Git directory and candidates by worktree path.

- [ ] **Step 4: Implement Rich rendering from evidence only**

Columns are:

```text
Repository | Worktree | Branch | Size | Local | Remote | Target | Verdict | Blockers | Candidate
```

Use a pure `audit_rows(ledger) -> tuple[AuditRow, ...]` transformation and one
`render_audit` consumer. OIDs display 12 hex characters; JSON retains full
OIDs. Size formatting uses integer byte thresholds with named constants.

- [ ] **Step 5: Implement the audit command**

```python
@app.command()
def audit(
    roots: Annotated[list[Path], typer.Argument(exists=True, readable=True)],
    output: Annotated[Path, typer.Option("--output")],
    target: Annotated[str | None, typer.Option("--target")] = None,
) -> None:
    """Audit registered linked worktrees and write immutable evidence."""
    ledger = audit_roots(AuditRequest.build(tuple(roots), target=target))
    write_audit_ledger(output, ledger)
    render_audit(ledger, Console())
    if not ledger.complete:
        raise typer.Exit(code=3)
```

Map usage errors to `2` and evidence/incomplete failures to `3`. Do not catch
operational exceptions inside individual proof functions.

- [ ] **Step 6: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/integration/test_audit_pipeline.py tests/contract/test_cli.py`

Run: `pixi run typecheck`

Expected: all PASS.

```bash
git add src/worktree_sheriff/audit.py src/worktree_sheriff/rendering.py src/worktree_sheriff/cli.py tests/integration/test_audit_pipeline.py tests/contract/test_cli.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add audit pipeline"
```

### Task 9: Apply Selection and Exact Revalidation

**Files:**
- Create: `src/worktree_sheriff/apply.py`
- Create: `tests/unit/test_apply_selection.py`
- Create: `tests/integration/test_apply_preflight.py`
- Modify: `src/worktree_sheriff/cli.py`

**Interfaces:**
- Produces: `select_candidates(ledger: AuditLedger, candidate_ids: tuple[CandidateId, ...], all_removable: bool) -> tuple[CandidateEvidence, ...]`
- Produces: `preflight(ledger: AuditLedger, selected: tuple[CandidateEvidence, ...]) -> tuple[CandidateEvidence, ...]`
- Produces: `revalidate_candidate(audited: CandidateEvidence) -> CandidateEvidence`
- Produces: `apply_result_path(report: Path, audit_digest: ContentDigest) -> Path`
- Produces: CLI dry apply selection with no mutation

- [ ] **Step 1: Write failing selection tests**

Test exactly one mode, stable ordering, unknown IDs, blocked ID rejection,
incomplete ledger rejection, duplicate ID rejection, and all-removable:

```python
def test_apply_requires_exactly_one_selection_mode(
    complete_audit_ledger: AuditLedger,
) -> None:
    with pytest.raises(EvidenceSchemaError):
        select_candidates(
            complete_audit_ledger,
            candidate_ids=(),
            all_removable=False,
        )
```

- [ ] **Step 2: Write failing drift tests**

After audit, independently mutate each of:

```text
target OID
local branch OID
remote branch OID
worktree branch attachment
worktree lock state
staged payload
unstaged payload
untracked payload
ignored cache inventory
repository common directory
policy digest
```

Each test calls dry apply and expects exit `4`, no removed worktree, no deleted
local ref, no deleted remote ref, and no receipt ref.

- [ ] **Step 3: Run tests and verify red**

Run: `pixi run testmon tests/unit/test_apply_selection.py tests/integration/test_apply_preflight.py`

Expected: FAIL because apply selection and preflight do not exist.

- [ ] **Step 4: Implement selection**

Require `ledger.complete is True`. Build an index by `CandidateId`. Reject any
selected decision not equal to `REMOVABLE`. `--all-removable` selects exactly
the report's removable candidates. Sort by repository common directory and
worktree root.

- [ ] **Step 5: Implement whole-set and just-in-time revalidation**

`revalidate_candidate` reruns the same repository audit pipeline with the exact
audited target remote/ref. Compare strict model equality for repository,
target, worktree, payload, local branch, remote branch, decision, and policy
identity. Ignore only audit timestamp and ledger content digest.

`preflight` revalidates every selected candidate before returning any. Apply
calls `revalidate_candidate` again immediately before each candidate mutation.
Any mismatch raises `EvidenceDriftError` with candidate ID and changed
component names.

- [ ] **Step 6: Implement dry apply CLI**

```python
@app.command(name="apply")
def apply_command(
    report: Annotated[Path, typer.Argument(exists=True, readable=True)],
    candidate: Annotated[list[str] | None, typer.Option("--candidate")] = None,
    all_removable: Annotated[bool, typer.Option("--all-removable")] = False,
    execute: Annotated[bool, typer.Option("--execute")] = False,
) -> None:
    """Revalidate selected audit evidence and optionally execute cleanup."""
    ledger = read_audit_ledger(report)
    selected = select_candidates(
        ledger,
        candidate_ids=tuple(
            candidate_id(value) for value in candidate or ()
        ),
        all_removable=all_removable,
    )
    revalidated = preflight(ledger, selected)
    if execute:
        execute_apply(
            ledger,
            revalidated,
            result_path=apply_result_path(report, ledger.content_digest),
        )
```

For this task, `execute_apply` raises a named `UnsupportedRepositoryStateError`
stating execution is unavailable until the mutation task. The dry path must
pass and perform no mutation.

- [ ] **Step 7: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_apply_selection.py tests/integration/test_apply_preflight.py tests/contract/test_cli.py`

Run: `pixi run typecheck`

Expected: all dry-run and drift tests PASS.

```bash
git add src/worktree_sheriff/apply.py src/worktree_sheriff/cli.py tests/unit/test_apply_selection.py tests/integration/test_apply_preflight.py tests/contract/test_cli.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add apply preflight"
```

### Task 10: Recovery Receipts and Cache Removal

**Files:**
- Create: `src/worktree_sheriff/receipts.py`
- Create: `tests/unit/test_receipts.py`
- Modify: `src/worktree_sheriff/payloads.py`
- Modify: `tests/unit/test_payloads.py`
- Create: `tests/integration/test_apply_execution.py`

**Interfaces:**
- Produces: `receipt_ref(audit_digest, candidate_id, role) -> RefName`
- Produces: `create_receipts(repo, audit_digest, candidate) -> tuple[RecoveryReceipt, ...]`
- Produces: `remove_allowlisted_cache(root, audited_payload, live_payload) -> None`
- Consumes: exact OIDs from candidate evidence

- [ ] **Step 1: Write failing receipt tests**

```python
def test_receipt_creation_is_idempotent_for_the_same_oid(
    repository: Repo,
    removable_candidate: CandidateEvidence,
    audit_digest: ContentDigest,
) -> None:
    first = create_receipts(
        repository,
        audit_digest=audit_digest,
        candidate=removable_candidate,
    )
    second = create_receipts(
        repository,
        audit_digest=audit_digest,
        candidate=removable_candidate,
    )

    assert first == second
    assert repository.refs[first[0].ref.encode()] == first[0].tip.encode()
```

Add local-only, local-plus-remote, conflicting existing receipt, missing object,
and exact ref-name tests.

- [ ] **Step 2: Write failing cache-removal tests**

Test:

```text
allowlisted file removed
allowlisted directory removed leaf first
symlink itself removed without touching its target
changed path set rejected
changed entry kind rejected
new unknown file rejected
.env rejected
boundary escape rejected
non-allowlisted path rejected
```

- [ ] **Step 3: Run tests and verify red**

Run: `pixi run testmon tests/unit/test_receipts.py tests/unit/test_payloads.py tests/integration/test_apply_execution.py`

Expected: FAIL because receipts and removal do not exist.

- [ ] **Step 4: Implement append-only receipt refs**

Build refs exactly:

```python
def receipt_ref(
    audit_digest: ContentDigest,
    candidate_id: CandidateId,
    role: Literal["local", "remote"],
) -> RefName:
    """Build a content-addressed recovery ref."""
    return ref_name(
        f"refs/worktree-sheriff/receipts/{audit_digest}/{candidate_id}/{role}"
    )
```

For each intended tip:

1. Ensure the object exists in `repo.object_store`.
2. Read the receipt ref.
3. If absent, call `repo.refs.add_if_new(ref_bytes, oid_bytes)`.
4. If the add loses a race, reread.
5. Accept only the exact intended OID.
6. Raise `RecoveryReceiptError` on conflict.

- [ ] **Step 5: Implement exact cache removal with pathlib**

Require `audited_payload.cache_inventory_digest ==
live_payload.cache_inventory_digest` and exact ignored-entry tuples.
Reject any entry not allowlisted or marked as `.env`.

Sort inventory paths by descending path-part count. For each path:

1. Join under `WorktreeRoot` with `Path`.
2. Verify lexical containment.
3. Call `lstat`.
4. Require the audited entry kind.
5. For symlinks, require the resolved parent inside the worktree and do not
   resolve the link target.
6. For files and directories, require the resolved path inside the worktree.
7. Use `unlink()` for files and symlinks.
8. Use `rmdir()` for now-empty directories.

Do not use `shutil.rmtree`; the inventory is the deletion authority.

- [ ] **Step 6: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/unit/test_receipts.py tests/unit/test_payloads.py tests/integration/test_apply_execution.py`

Run: `pixi run typecheck`

Expected: all PASS; the symlink target remains untouched.

```bash
git add src/worktree_sheriff/receipts.py src/worktree_sheriff/payloads.py tests/unit/test_receipts.py tests/unit/test_payloads.py tests/integration/test_apply_execution.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add recovery receipts"
```

### Task 11: Guarded Worktree and Ref Mutation

**Files:**
- Modify: `src/worktree_sheriff/dulwich_adapter.py`
- Modify: `src/worktree_sheriff/apply.py`
- Modify: `src/worktree_sheriff/ledger.py`
- Modify: `src/worktree_sheriff/cli.py`
- Modify: `tests/integration/test_apply_execution.py`
- Create: `tests/integration/test_remote_ref_race.py`

**Interfaces:**
- Produces: `remove_worktree_exact(repo, candidate) -> None`
- Produces: `delete_local_ref_exact(repo, ref, expected_oid) -> None`
- Produces: `delete_remote_ref_exact(session, repo, ref, expected_oid) -> None`
- Produces: `execute_apply(ledger, selected, result_path) -> ApplyResultLedger`
- Produces: apply-result output beside audit ledger

- [ ] **Step 1: Write failing successful-cleanup test**

```python
def test_execute_removes_clean_merged_worktree_and_visible_refs(
    executable_candidate: ExecutableCandidate,
) -> None:
    result = executable_candidate.run_apply()

    assert result.complete is True
    assert not executable_candidate.worktree.exists()
    assert executable_candidate.local_ref not in executable_candidate.repo.refs
    assert executable_candidate.remote_ref not in executable_candidate.remote.refs
    assert executable_candidate.local_receipt in executable_candidate.repo.refs
    assert executable_candidate.remote_receipt in executable_candidate.repo.refs
```

Assert the completed step order:

```text
receipts
cache
worktree
local-ref
remote-ref
prune
re-audit
```

- [ ] **Step 2: Write failing partial-failure tests**

Inject failures at local delete, remote delete, prune, re-audit, and result
write boundaries. Assert execution stops immediately, completed/pending steps
are exact, receipts remain, and no unrelated candidate starts.

- [ ] **Step 3: Write failing remote race tests**

For a local bare remote:

1. Audit candidate remote ref at OID A.
2. Enter Dulwich `send_pack`.
3. In `update_refs`, advance the bare remote ref to OID B before returning.
4. Return deletion only for advertised A.
5. Require server rejection of the stale old OID.
6. Assert remote ref remains B and `RemoteReferenceDeletionError` is raised.

Also force-move the integration target after receipt creation and prove both
candidate tip OIDs remain reachable through receipt refs after visible branch
cleanup.

- [ ] **Step 4: Run tests and verify red**

Run: `pixi run testmon tests/integration/test_apply_execution.py tests/integration/test_remote_ref_race.py`

Expected: FAIL because mutation and result orchestration are incomplete.

- [ ] **Step 5: Implement exact local mutations**

`remove_worktree_exact` receives only a just-in-time revalidated candidate and
calls:

```python
try:
    remove_worktree(repo, Path(candidate.worktree.root), force=False)
except (OSError, ValueError) as error:
    raise WorktreeRemovalError(
        f"worktree removal failed: {candidate.worktree.root}"
    ) from error
```

The call's `force=False` is mandatory. Sheriff's just-completed payload proof,
not Dulwich's internal implementation, is the authoritative dirty-state gate.

Local ref deletion uses:

```python
deleted = repo.refs.remove_if_equals(
    ref.encode("utf-8"),
    expected_oid.encode("ascii"),
)
if not deleted:
    raise ReferenceDriftError(f"local ref changed: {ref}")
```

- [ ] **Step 6: Implement remote compare-and-delete**

```python
def updates(
    server_refs: dict[Ref, ObjectID],
) -> dict[Ref, ObjectID]:
    current = server_refs.get(ref_bytes)
    if current != expected_bytes:
        raise ReferenceDriftError(
            f"remote ref changed: {ref}; expected {expected_oid}"
        )
    return {ref_bytes: ZERO_SHA}


result = session.client.send_pack(
    session.path,
    updates,
    repo.generate_pack_data,
    atomic=True,
)
```

Require no error for the ref in `result.ref_status`. Translate protocol,
transport, authentication, and server rejections into their named exceptions.
The Git receive-pack command carries the server-advertised old OID, so a change
after advertisement is rejected server-side.

- [ ] **Step 7: Implement monotonic apply and result ledger**

After whole-set preflight, for each candidate:

1. Just-in-time revalidate.
2. Create receipts.
3. Remove exact allowlisted cache.
4. Scan payload again and require no staged, unstaged, untracked, ignored, or
   gitlink state.
5. Remove worktree.
6. Exact-delete local ref.
7. Exact-delete associated remote ref when present.
8. Call `prune_worktrees(repo, dry_run=False)`.
9. Re-audit repository.
10. Append candidate result.

Stop on first failure. Write an immutable apply-result ledger even for partial
failure. If the result write itself fails, raise `ApplyResultWriteError` while
leaving receipts as the recovery source.

Default result path is:

```text
<audit-stem>.apply-<audit-digest-prefix>.json
```

Refuse to overwrite it.

- [ ] **Step 8: Complete CLI exit mapping**

Map:

```text
0 completed dry revalidation or execute
2 invalid selection/usage
3 invalid or incomplete ledger
4 evidence/ref drift before candidate mutation
5 failure after candidate execution begins
```

Render completed/pending steps and receipt refs without secrets.

- [ ] **Step 9: Verify and commit**

Run: `pixi run format`

Run: `pixi run testmon tests/integration/test_apply_execution.py tests/integration/test_remote_ref_race.py tests/integration/test_apply_preflight.py tests/contract/test_cli.py`

Run: `pixi run typecheck`

Expected: all PASS, including the server-side stale-OID rejection.

```bash
git add src/worktree_sheriff/dulwich_adapter.py src/worktree_sheriff/apply.py src/worktree_sheriff/ledger.py src/worktree_sheriff/cli.py tests/integration/test_apply_execution.py tests/integration/test_remote_ref_race.py
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "add guarded cleanup"
```

### Task 12: MkDocs, Wheel Contract, CI, and Live Audit

**Files:**
- Create: `mkdocs.yml`
- Create: `docs/index.md`
- Create: `docs/architecture.md`
- Create: `docs/safety.md`
- Create: `docs/evidence.md`
- Create: `docs/cli.md`
- Create: `docs/failures.md`
- Create: `docs/examples.md`
- Create: `docs/development.md`
- Create: `docs/api.md`
- Create: `tests/contract/test_wheel.py`
- Create: `.github/workflows/ci.yml`
- Modify: `docs/superpowers/specs/2026-07-26-worktree-sheriff-design.md`

**Interfaces:**
- Produces: strict MkDocs Material site
- Produces: built-wheel contract for CLI, schemas, and package data
- Produces: Linux/macOS CI with concurrency cancellation
- Produces: read-only live CADCAM audit evidence
- Produces: private `jf---/worktree-sheriff` GitHub repository

- [ ] **Step 1: Write the failing wheel contract**

Build the wheel in the test and inspect it as the import source:

```python
def test_built_wheel_exposes_cli_and_schemas(tmp_path: Path) -> None:
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(tmp_path)],
        check=True,
    )
    wheel = next(tmp_path.glob("worktree_sheriff-*.whl"))
    with ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert "worktree_sheriff/schemas/audit-v1.schema.json" in names
        assert "worktree_sheriff/schemas/apply-result-v1.schema.json" in names
        entry_points = next(
            name for name in names if name.endswith(".dist-info/entry_points.txt")
        )
        assert (
            "worktree-sheriff = worktree_sheriff.cli:app"
            in archive.read(entry_points).decode("utf-8")
        )
```

Add a subprocess using the current Pixi Python with the wheel path inserted
first in `sys.path`; import `worktree_sheriff.cli`, invoke `app --help`, and
validate both bundled schemas through `json.loads`.

- [ ] **Step 2: Run the wheel test and verify red**

Run: `pixi run testmon tests/contract/test_wheel.py`

Expected: FAIL because schemas are not yet declared as package data.

- [ ] **Step 3: Configure package data and strict MkDocs**

Add to `pyproject.toml`:

```toml
[tool.hatch.build.targets.wheel.force-include]
"src/worktree_sheriff/schemas" = "worktree_sheriff/schemas"
```

Create minimal `mkdocs.yml`:

```yaml
site_name: Worktree Sheriff
theme:
  name: material
plugins:
  - search
  - mkdocstrings:
      handlers:
        python:
          options:
            docstring_style: google
nav:
  - Home: index.md
  - Architecture: architecture.md
  - Safety: safety.md
  - Evidence: evidence.md
  - CLI: cli.md
  - Failures: failures.md
  - Examples: examples.md
  - Development: development.md
  - API: api.md
```

- [ ] **Step 4: Write ETH-quality documentation**

Every page starts with a one-paragraph BLUF. Required content:

```text
index.md
  safety promise, false-negative policy, first audit, no execute in quickstart

architecture.md
  typed transformation diagram, module boundaries, Dulwich adapter, lifecycle

safety.md
  ten safety propositions, threat model, concurrency limits, recovery receipts,
  explicit statement that sheriff revalidation is the cleanliness gate

evidence.md
  schema versions, canonical JSON, BuildIdentity, policy digest, candidate IDs,
  audit and apply-result examples

cli.md
  every command, selection exclusivity, exit codes, immutable outputs

failures.md
  every blocker and named exception, cause, evidence, recovery action

examples.md
  clean merged, dirty, untracked, unknown ignored, .env, submodule, divergent,
  missing remote, ambiguous remote, target race, candidate-ref race

development.md
  Pixi tasks, TDD loop, C Git oracle boundary, coverage and release gates

api.md
  mkdocstrings directives for public audit, ledger, policy, and apply APIs
```

Use Material admonitions for destructive-operation warnings. Use Google-style
docstrings and fenced blocks with language names.

- [ ] **Step 5: Add CI with concurrency cancellation**

```yaml
name: CI

on:
  push:
  pull_request:

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

jobs:
  check:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, macos-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: prefix-dev/setup-pixi@v0.9.1
        with:
          cache: true
      - run: pixi run check
```

- [ ] **Step 6: Run the full local release gate**

Run: `pixi run format`

Run: `pixi run schema`

Run: `git diff --exit-code src/worktree_sheriff/schemas`

Run: `pixi run lint`

Run: `pixi run format-check`

Run: `pixi run typecheck`

Run: `pixi run test`

Run: `pixi run coverage`

Run: `pixi run build`

Run: `pixi run docs`

Expected: every command PASS; coverage is at least 95%; no skip or xfail appears
in pytest output.

- [ ] **Step 7: Run the ETH-prof audit and close every critical finding**

Score the implementation against:

```text
contract precision
public boundary control without __all__
strict type completeness
Google docstring completeness
named error specificity
round-trip and malformed-input coverage
module responsibility
immutability
secret redaction
concurrency and recovery evidence
```

Record the audit in `docs/development.md` under `Release audit`. The release
verdict must be `PASS`; critical and important counts must be zero. Notes may
remain only when the rationale is documented.

- [ ] **Step 8: Run a read-only live CADCAM audit**

Run:

```bash
SHERIFF_AUDIT_DIR=$(mktemp -d)
/usr/bin/time -p pixi run sheriff audit ~/Code/CADCAM --output "$SHERIFF_AUDIT_DIR/audit.json"
```

Expected: no worktree or branch deletion. Validate:

```bash
pixi run sheriff apply "$SHERIFF_AUDIT_DIR/audit.json" --all-removable
```

Expected: exit `0` if the collection remained unchanged, or exit `4` with
explicit drift if any repository advanced. An incomplete audit returns `3` and
cannot be applied. Do not add `--execute`.

- [ ] **Step 9: Update approved design status and commit**

Set design status to `Implemented; verification pending publication` only after
all gates pass.

```bash
git add pyproject.toml pixi.lock mkdocs.yml docs tests/contract/test_wheel.py .github/workflows/ci.yml
GIT_AUTHOR_NAME="Jelle Feringa" GIT_AUTHOR_EMAIL="jelleferinga@gmail.com" GIT_COMMITTER_NAME="Jelle Feringa" GIT_COMMITTER_EMAIL="jelleferinga@gmail.com" git commit -m "document sheriff release"
```

- [ ] **Step 10: Publish privately and verify**

Create `jf---/worktree-sheriff` as a private GitHub repository through the
GitHub connector. Add the returned HTTPS URL as `origin`.

Before any later push to this branch, list in-progress Actions runs for
`feature/worktree-sheriff-v1` in `jf---/worktree-sheriff` and cancel them.

Run:

```bash
git push -u origin feature/worktree-sheriff-v1
gh repo view --repo jf---/worktree-sheriff --json isPrivate,url
git ls-remote --heads origin feature/worktree-sheriff-v1
```

Expected: `isPrivate` is `true`; remote branch OID equals local `HEAD`; the
reported URL names `jf---/worktree-sheriff`.

- [ ] **Step 11: Final evidence report**

Report:

```text
local branch and exact SHA
private GitHub URL
remote branch SHA
Ruff result
mypy strict result
parallel pytest count
coverage percentage
wheel contract result
strict MkDocs result
Linux/macOS CI status
live CADCAM audit digest
live audit elapsed wall time
number of removable, blocked, and not-candidate worktrees
explicit statement that no live cleanup was executed
```

Do not describe the tool as complete until local gates, remote SHA, private
visibility, and CI are verified current.
