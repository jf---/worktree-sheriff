# CLI

## Audit a collection

```bash
pixi run sheriff audit ~/Code/CADCAM
```

This fetches `origin`, prunes stale remote-tracking refs, and resolves the
symbolic remote default. Use an explicit target for a repository without
`origin/HEAD`:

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
