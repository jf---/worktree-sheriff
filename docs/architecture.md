# Architecture

The implementation separates observations, policy, persistence, and mutation.

```text
audit root
  -> repository discovery
  -> repository audits in parallel (--jobs)
  -> per repository: fetch, then worktree observations in parallel
  -> one traversal per worktree: Dulwich index, ignore rules, payload bytes
  -> immutable candidate evidence
  -> pure blocker policy
  -> canonical sealed ledger

sealed ledger + explicit IDs
  -> digest verification
  -> full live re-audit
  -> exact evidence comparison
  -> recovery ref
  -> worktree removal
  -> compare-and-delete local ref
```

`dulwich_adapter.py` is the only module that interprets Dulwich repository,
worktree, status, graph, and fetch APIs. `policy.py` is pure and testable without
a repository. `apply.py` owns the monotonic mutation sequence.

## One traversal per worktree

Each worktree is walked once with `os.scandir`. Tracked membership comes from
the Dulwich index, ignore decisions from Dulwich's `IgnoreFilterManager`
(nested `.gitignore`, `info/exclude`, `core.excludesFile`), staged changes from
the index against `HEAD`, and unstaged changes from Dulwich's
`get_unstaged_changes` with the repository's blob normalizer, so `filter=lfs`
and line-ending rules apply and unchanged stat data short-circuits hashing.

During the walk:

- an ignored directory becomes one entry and is walked only to count bytes;
- a submodule checkout (a gitlink in the index) is counted, not classified;
  the gitlink itself blocks;
- an untracked nested repository is one untracked entry, as Git reports it;
- symbolic links are measured as links and never followed or resolved, so a
  link loop is an ordinary file entry.

Dulwich's `porcelain.status` is not used for this. It walks the tree once per
call and Sheriff needed two calls; it resolves every path with `realpath`; and
it descends into the subdirectories of submodule checkouts, reporting their
files as untracked. On a repository with 22 worktrees and vcpkg trees an audit
ran for more than half an hour.

## Concurrency

Worktree observations open their own Dulwich `Repo` and run on a thread pool.
Ancestry, refs, and the fetch use the primary repository on one thread.
Collection audits run several repositories at once; output keeps discovery
order.

SSH remotes are fetched non-interactively: unless `GIT_SSH_COMMAND`, `GIT_SSH`
or `core.sshCommand` chooses otherwise, Sheriff runs
`ssh -o BatchMode=yes -o ConnectTimeout=15`. A key that would prompt fails at
once and the repository reports `target-unresolved` instead of waiting.

## Deliberate version 1 boundaries

- immediate-child collection discovery only;
- primary worktrees are never candidates;
- submodules and gitlinks block;
- no patch-equivalence reasoning;
- no receipt pruning;
- no force, stash, reset, repair, or fallback target;
- no cleanup is performed by an audit command.
