# CLI

## Audit a collection

```bash
pixi run sheriff audit ~/Code/CADCAM
```

This fetches `origin`, prunes stale remote-tracking refs, and resolves the
symbolic remote default.

!!! note

    Pruning keeps `refs/remotes/origin/HEAD`, as `git fetch --prune` does.
    Dulwich 1.2.12's own `prune=True` deletes it, because `HEAD` is never among
    the advertised branches, so Sheriff fetches without it and prunes itself.

Use an explicit target for a repository without `origin/HEAD`:

```bash
pixi run sheriff audit /path/to/repo --target refs/heads/integration
```

Write a sealed ledger for one direct repository:

```bash
pixi run sheriff audit /path/to/repo \
  --target origin/main \
  --output audit.json
```

Use `--no-fetch` only for controlled offline evidence; apply still rejects any
state that differs.

Collections are audited several repositories at a time:

```bash
pixi run sheriff audit ~/Code/CADCAM --jobs 8
```

## Preflight an apply

Omitting `--execute` is a dry preflight:

```bash
pixi run sheriff apply audit.json \
  --candidate 71d261c90e7e49ea53f0
```

## Execute

```bash
pixi run sheriff apply audit.json \
  --candidate 71d261c90e7e49ea53f0 \
  --execute
```

Candidate IDs are copied from audit output. Unknown, duplicate, blocked, or
drifted selections fail.

## Park unmerged worktrees

See [Park](park.md): snapshot, push to an owned remote, then remove.

## Report duplicate files

See [Dupes](dupes.md): read-only, never changes a file.

```bash
pixi run sheriff dupes ~/Code/CADCAM
```

## Report and clear pixi environments

See [Envs](envs.md): dry unless `--execute`.

```bash
pixi run sheriff envs --idle-days 14
```
