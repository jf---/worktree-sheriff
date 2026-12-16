# Safety proof

Sheriff treats deletion as a proof obligation. A branch is merged when one of
two statements about the object graph holds:

1. **Ancestry.** The candidate commit is reachable from the resolved target
   commit.
2. **Content.** Merging the candidate into the target would leave the target's
   tree unchanged: everything the branch committed is already there. This is
   what a squash or rebase merge leaves behind.

Branch names, pull-request state, and remote branch presence are not
substitutes for either.

## The content proof

The merge is simulated with Dulwich's three-way merge, the same machinery as
`git merge`. It runs on an overlay object store that reads the repository and
keeps every new object in memory, so an audit writes nothing to `.git`.

The proof is accepted only when all of these hold:

- the branch and the target have exactly one merge base; criss-cross histories
  with several are not proven;
- the merge has no conflicts;
- the merged tree is the target's tree, object for object.

The merge is attempted only for a candidate it could free: one with no other
blocker. Elsewhere the evidence records it as not evaluated.

A content-proven branch loses its commits, not its content. Apply keeps the tip
reachable through the receipt ref before deleting the branch, exactly as for
an ancestor. The remote branch is deleted only when its own tip is an
ancestor of the target; a content proof never reaches the server.

## Dirty state is an unconditional blocker

The audit records staged, unstaged, and untracked paths separately. Ignored
paths are also inspected because research output, generated geometry, and local
datasets are often intentionally ignored while still irreplaceable.

Only these ignored paths are regenerable in version 1:

- root `.pixi/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`,
  `.hypothesis/`, and `.testmondata`;
- `__pycache__/` at any depth;
- `*.pyc` and `*.pyo`.

Everything else blocks. In particular, `.env` always blocks.

## Time-of-check versus time-of-use

Apply does not trust an old green verdict. It:

1. verifies the ledger digest;
2. resolves each explicit candidate ID;
3. repeats the complete candidate and target audit;
4. compares live immutable evidence with audited evidence;
5. repeats that comparison immediately before each mutation.

Any difference fails the operation.

## Mutation order

For a selected candidate, Sheriff creates
`refs/worktree-sheriff/receipts/<ledger>/<candidate>/local` before removing the
worktree. It then asks Dulwich to remove the registered worktree with
`force=False` and deletes the branch only if the branch still equals the
audited object ID.

!!! note

    Sheriff’s just-in-time status proof is the authoritative cleanliness gate.
    Dulwich 1.2.12 currently does not independently repeat that proof inside its
    worktree remover. The documentation states this explicitly rather than
    presenting a placeholder check as defense in depth.

Last, it deletes the detached pixi environments installed for that worktree;
see [Envs](envs.md).

## Recovery

The receipt keeps the former branch tip reachable:

```bash
git show-ref refs/worktree-sheriff/receipts/
git branch recovered/<name> <receipt-ref>
```

Version 1 never prunes receipts.
