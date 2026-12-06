# Worktree Sheriff

Evidence-gated cleanup of Git worktrees, for repositories where an ignored
file can be the only copy of something.

**Status:** built for my own use and published as-is. Issues are read; fixes
are not promised.

Coding agents create worktrees faster than anyone removes them. `git worktree
remove` refuses a worktree with modified or untracked files, but deletes
ignored ones without a word, and ignored is where build trees, downloaded
datasets, experiment output, and agent scratch live. Sheriff treats that payload
as evidence: a worktree is removed only when everything in it is either already
in the integration branch or a documented regenerable cache.

## Who it is for

You run coding agents, or just many branches, across many repositories.
Worktrees pile up, and some of what sits in them is ignored on purpose: build
trees holding results, downloaded datasets, scratch from long runs. You want
the disk back without opening each worktree, and without trusting a check that
only looks at `git status`.

It is not a worktree manager. It does not create, switch, or merge worktrees;
[Worktrunk](https://github.com/max-sixty/worktrunk) and others do that well.
`park` works with GitHub remotes only. Windows is not supported.

## What it does

| Command | Effect |
|---|---|
| `audit` | Read-only. Lists every linked worktree with the reasons it must be kept. |
| `apply` | Removes worktrees selected from a sealed audit, after proving them again. |
| `park` | Snapshots an unmerged worktree, pushes the snapshot to your own GitHub fork, then removes it. The branch stays. |
| `dupes` | Read-only. Reports identical files across a repository's checkouts and what cloning them would reclaim. |

Analysis never writes: no timestamps, no index refresh, no objects in `.git`.

## Duplicate payload

A repository's checkouts hold the same files many times over: checked-out
data, vendored libraries, build products. `dupes` groups byte-identical files
across the primary checkout and its worktrees with
[fclones](https://github.com/pkolaczk/fclones), asks the file system which
copies already share storage, and reports per checkout what cloning the rest
would reclaim. It reads; it never clones.

Copy-on-write clones keep every file where it is, so nothing is rebuilt or
downloaded again. On one workstation that returned 28 GiB from five checkouts
of a vendored dataset, and 55 GiB of agent scratch in 22 seconds:

```bash
fclones group <dir> --hidden --no-ignore --one-fs -o groups.txt
fclones dedupe < groups.txt
```

Cloning changes inodes and change times, so Git re-hashes those files once,
and a file committed as a raw blob before a `filter=lfs` rule then shows as
modified. Clone ignored payload first.

Finding duplicates works wherever fclones runs. Recognising copies that are
already clones needs the file system to say so: on macOS (APFS) it does and the
figure is exact; elsewhere it is an upper bound. Cloning works on APFS, Btrfs
and XFS.

## Install

```bash
uv tool install git+https://github.com/jf---/worktree-sheriff
```

Requires Git. `gh` is used for HTTPS GitHub remotes and for `park`;
[fclones](https://github.com/pkolaczk/fclones) for `dupes`
(`brew install fclones`). Python 3.12 or newer; macOS and Linux.

## Use

```bash
worktree-sheriff audit ~/Code                      # every repo with worktrees
worktree-sheriff audit ~/Code/repo --output a.json # one repo, sealed ledger
worktree-sheriff apply a.json --candidate <id>     # preflight
worktree-sheriff apply a.json --candidate <id> --execute
worktree-sheriff dupes ~/Code
```

Typical audit output:

```text
REMOVE 65119f99cec430b2ccd9 /Users/me/Code/repo-fix-jacobian
KEEP   7f0197c45ac3a517383e /Users/me/Code/repo-solver not-merged
KEEP   a8d39cf7cb1042cd8f74 /Users/me/Code/repo-stress unstaged,untracked,unknown-ignored,submodules,not-merged
```

## When a worktree is merged

Either its commit is an ancestor of the target branch, or merging it into the
target would leave the target's tree unchanged, which is what a squash or rebase
merge leaves behind. The merge is simulated in memory with Dulwich; nothing is
written to the repository. Pull-request state and branch names never count.

## What it will not remove

A worktree is kept when any of these holds, and the audit names which:

- staged, unstaged, or untracked changes;
- ignored files outside a narrow cache list (`.pixi/`, `__pycache__/`,
  `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `.hypothesis/`, `*.pyc`);
  a `build/` directory holding results is not a cache;
- submodules, a detached or locked worktree, or the target branch itself;
- work not merged by either proof above.

There is no force option. Before deleting a branch, `apply` keeps its tip
reachable under `refs/worktree-sheriff/receipts/`.

## Documentation

`pixi run docs` builds the full documentation: the safety proof, evidence
format, architecture, and each command.

## Licence

GNU General Public License v3.0 or later; see `LICENSE`.
