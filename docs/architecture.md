# Architecture

The implementation separates observations, policy, persistence, and mutation.

```text
audit root
  -> repository discovery
  -> Dulwich observations + one payload traversal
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

The scanner walks a worktree once to collect byte count and ignored-payload
classification. Symbolic links are measured as links and never followed.

## Deliberate version 1 boundaries

- immediate-child collection discovery only;
- primary worktrees are never candidates;
- submodules and gitlinks block;
- no patch-equivalence reasoning;
- no receipt pruning;
- no force, stash, reset, repair, or fallback target;
- no cleanup is performed by an audit command.
