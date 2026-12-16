# Park

`park` reclaims the disk space of a worktree whether or not its branch is
merged. It saves everything the worktree holds that Git can restore,
pushes that to a remote you own, proves the remote holds it, and only then
removes the worktree. The branch is never touched.

```bash
pixi run sheriff park ~/Code/CADCAM --owner jf---            # dry run
pixi run sheriff park ~/Code/CADCAM --owner jf--- --execute
```

## Receipt

The receipt is a commit shaped like a `git stash` entry: its parents are
`HEAD` and a commit of the index, and its tree is the full worktree including
untracked files. A clean worktree's receipt is `HEAD` itself. It is stored
locally and on the remote at
`refs/worktree-sheriff/parked/<branch>/<oid12>`.

Restore:

```bash
git fetch origin 'refs/worktree-sheriff/parked/*:refs/worktree-sheriff/parked/*'
git worktree add ../work <branch>
git -C ../work stash apply --index <receipt-oid>
```

## Gates

A worktree is kept, with a blocker code, when any of these holds:

| Code | Why it would lose data or leak |
|---|---|
| `no-owned-remote` | no remote URL under `github.com/<owner>/`; receipts never go to upstream repositories |
| `secret-like` | a changed or untracked `.env`, key or credential file would be pushed |
| `oversize-file` | a file of 100 MiB or more; GitHub rejects it |
| `push-too-large` | changed and untracked files exceed GitHub's 2 GiB push limit |
| `embedded-repo` | an untracked nested repository would be reduced to a gitlink |
| `unknown-ignored` | an ignored path outside the regenerable list: `build/`, `.pixi/`, `__pycache__/`, tool caches, `*.egg-info`, `.DS_Store` at any depth; `dist/`, `wheelhouse/`, `target/`, `site/`, `node_modules/`, `.cache/` at the root. Logs, data files and scratch dirs block |
| `nested-worktree` | another registered worktree lives inside this one |
| `submodule-dirty` / `submodule-unpushed` / `submodule-ignored` | a linked worktree's submodule git-dirs are deleted with it, so submodule HEADs must be on a remote and their state clean |
| `observation-failed` | Git could not inspect the worktree (e.g. a symlinked submodule path); the error is printed |
| `unmerged` | conflicts cannot be represented in the receipt |
| `recently-active` | modified within `--idle-hours` (default 24); another session may be working there |
| `locked`, `missing-worktree`, `missing-head` | nothing to snapshot, or removal was explicitly refused |

## Order of operations

1. Observe (read-only; Git runs with `--no-optional-locks` so the index is not
   rewritten).
2. Snapshot into the receipt; create the local ref.
3. Push the receipt with `--no-verify` (repository `pre-push` hooks such as
   pre-commit would stash the primary checkout and run tests) and verify with `ls-remote` that the remote holds that OID.
4. Re-observe; any change since step 1 raises `ParkDriftError` and the
   worktree stays (the receipt remains, harmless).
5. Remove the worktree. Git refuses to remove worktrees with initialized
   submodules, so those are removed directly after the submodule proof.
6. Delete the detached pixi environments installed for it; see [Envs](envs.md).
