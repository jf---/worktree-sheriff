# Sizes

When a disk fills, the question is not what is big but what grew. `sizes`
measures a tree and keeps the result, so the next scan can answer that
directly. `growth` answers it again from the stored scans, without walking.

```bash
pixi run sheriff sizes ~/Code                  # measure, store, show growth
pixi run sheriff growth ~/Code                 # the last two scans, no walk
pixi run sheriff growth ~/Code --min-mib 100   # smaller changes too
```

Neither command writes below the root. `sizes` writes one scan file to the
store; `--json` writes the growth rows.

## Pixi's cache comes first

`sizes` opens with pixi's cache, wherever the root is: it usually sits outside
the tree being scanned and is often the largest single consumer of the disk. Each
of its directories is listed, largest first, and the scan is stored, so
`growth` on the cache directory works too.

The figures are `du` figures. Pixi clones files between `pkgs`, `cached-envs-v0`
and the detached `envs`, so `pixi clean cache --conda` can report many GiB
removed while free space barely moves. [Envs](envs.md) shows what deleting
environments really frees.

## What a scan holds

Every directory down to `--depth` levels below the root (default 5, which
reaches `CADCAM/repo/.worktrees/wt/_output` from `~/Code`), with the bytes
allocated below it at any depth. Bytes are allocated blocks (`st_blocks`), as
`du` counts them:

- an APFS clone counts at each of its paths, so the total matches `du`, not
  the free space it would return; [Dupes](dupes.md) and [Envs](envs.md) know
  which blocks are shared;
- a hard link counts once;
- symbolic links are not followed, and the walk stays on the root's device;
- a directory that cannot be listed is named in `unreadable` and printed as
  `UNREADABLE`, never silently dropped.

On a 680 GiB `~/Code` with about 130 worktrees, a scan takes about three minutes
and its file is about 3 MB.

## Growth

`growth` compares the two latest scans of a root and prints the directories
whose bytes changed by at least `--min-mib` (default 1 GiB), as a tree: a
directory is listed only below a listed parent, largest change first. Read it
from the top down to where the bytes went. Illustrative output, reconstructed
from the `du` figures of the 2026-12-22 disk-full investigation:

```console
growth 2026-12-16 09:10 -> 2026-12-22 19:56 UTC:
  +84.5 GiB   682.5 GiB  .
  +74.0 GiB   575.0 GiB    CADCAM
  +64.8 GiB   103.8 GiB      CADCAM/robot_parser
  ...
```

The `before` figures are `du` totals from the 2026-12-16 investigation, the
`after` figures a real scan; the levels below `robot_parser` had no earlier
measurement, which is the gap a stored scan closes.

Every directory that changed by the threshold is listed together with its
ancestors, even an ancestor whose own change is smaller: gains and losses
below a directory can cancel out.

A directory created or removed between the scans counts from zero. Scans of a
different `--depth` compare down to the shallower one.

## The store

Scans live in `$XDG_STATE_HOME/worktree-sheriff/scans`, by default
`~/.local/state/worktree-sheriff/scans`; `--store` names another directory.
Each root has its own folder, keyed by a digest of its canonical path, holding
one file per scan named by its UTC finish time. A scan is never overwritten.
A file that does not validate raises `ScanStoreError`; fewer than two scans of
a root raise `NoPreviousScanError`.
