# Dupes

`dupes` measures how much disk a repository's checkouts spend on identical
files: the primary checkout and every linked worktree, compared with each other.
It is a report. It never clones, links, renames, rewrites, or touches a file.

```bash
pixi run sheriff dupes ~/Code/CADCAM                 # every repo with worktrees
pixi run sheriff dupes ~/Code/repo --json dupes.json
```

## Read-only contract

The command opens files for reading only. It does not change modification or
change times, inodes, the index, or any ref, so a later `git status` and a
later audit see exactly what they saw before. Reading file content may advance
access time where the volume records it; Git never consults access time.

Deduplication itself is deliberately absent. Replacing a file with a clone of
an identical file keeps its path, bytes and modification time but gives it a
new inode and change time. Git caches both only for tracked files: it re-hashes
a tracked clone on the next `git status`, and a latent mismatch then surfaces
as a modification although no byte changed, typically a file committed as a raw
blob before a `filter=lfs` rule existed. Ignored files have no index entry and
are unaffected. Whether to clone, and what, is the owner's decision; the
README's *Duplicate payload* section lists what to leave out.

## How duplicates are found

[fclones](https://github.com/pkolaczk/fclones) groups files by size, prefix,
suffix and full content hash:

```bash
fclones group <primary> <worktrees outside the primary> \
  --hidden --no-ignore --exclude '**/.git/**' --min <size> --format json
```

- `--hidden` and `--no-ignore` include `.worktrees/`, `.pixi/`, build trees and
  other ignored payload: that is where duplicate data lives.
- Worktrees nested inside the primary checkout are reached through it. fclones
  reports one path per inode, so a file reached twice is not a duplicate.
- `.git` internals are excluded; object storage is already shared between
  worktrees.

## Already-shared copies

Copies that are already APFS clones of one another occupy their blocks once.
fclones cannot see this, so a second pass asks the file system. On macOS,
`fcntl(F_LOG2PHYS_EXT)` returns the device offset of each copy's first extent;
copies with the same offset share storage. Reclaimable bytes for a group are

```text
file size × (distinct first extents − 1)
```

Elsewhere the offset is unavailable, every copy counts as distinct, and the
report labels the figure an upper bound.

## Report

For each repository: total bytes in duplicate groups, bytes already shared, and
bytes reclaimable by cloning, attributed to the checkout holding each redundant
copy. A group's canonical copy is the one in the primary checkout, else the
first path in sorted order; every other copy that does not share its first
extent is reclaimable. `--json` writes every group with its paths, size, and
extent classes.
