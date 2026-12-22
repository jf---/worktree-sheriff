# Worktree Sheriff

Worktree Sheriff finds linked Git worktrees whose work is already in a known
integration target: by ancestry, or because merging them would change nothing,
as after a squash or rebase merge. It reports preservation hazards, including
ignored files that may be irreplaceable, and removes only candidates that pass
the same proof again immediately before mutation.

The default operation is read-only:

```bash
pixi run sheriff audit ~/Code/CADCAM
```

No target name is guessed. Without `--target`, each repository must have a
symbolic `refs/remotes/origin/HEAD`. Collection discovery is deliberately
non-recursive and retains only immediate child repositories that own at least
one linked worktree.

!!! warning

    An audit is evidence, not permission. Mutation requires a sealed ledger,
    explicit candidate IDs, and `--execute`. There is no force option.

## Preservation contract

A candidate is removable only when all of these statements are currently true:

1. the linked worktree has a branch and commit identity;
2. its local branch still names exactly that commit;
3. the commit is an exact ancestor of the resolved target commit, or merging
   it into the target would change nothing (squash and rebase merges);
4. staged, unstaged, and untracked sets are empty;
5. ignored payload contains only the documented cache allowlist;
6. the worktree is neither detached nor locked;
7. it is not the target branch and contains no gitlinks.

See [Safety proof](safety.md) for mutation order and recovery.

[Dupes](dupes.md) reports identical files across a repository's checkouts and
the space cloning would reclaim. It changes nothing.

[Sizes](sizes.md) stores a scan of bytes per directory and shows what grew
since the previous scan, which is the first question when a disk fills.
