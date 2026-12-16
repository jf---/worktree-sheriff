# Envs

With `detached-environments = true`, pixi installs every project's environments
below its cache directory instead of in the project. A worktree then holds only
a `.pixi/envs` link, and removing the worktree leaves the environments behind.
`envs` reports them, and removes the ones nothing needs.

```bash
pixi run sheriff envs                            # report; orphans are clearable
pixi run sheriff envs --idle-days 14             # also those unused for 14 days
pixi run sheriff envs --idle-days 14 --execute
```

Without `--execute` nothing is deleted. `--json` writes the full report.

`apply` and `park` remove the environments installed for manifests inside the
worktree, nested projects included, after the worktree itself. Both refuse
before changing anything when a process uses one of those environments.

## What deletion really frees

Pixi clones package files from its cache into each environment, so `du` counts
the same blocks once per environment. `envs` identifies blocks by their first
device offset, as [Dupes](dupes.md) does, and prints for each environment the
bytes only that environment holds, next to its `du` size. The last line is what
all clearable environments free together, including blocks only they share.

Files below 16 KiB are not counted. Storage shared with files outside pixi's
cache directory is not recognised. Where the system does not reveal offsets,
only hard links count as shared and the figure is an upper bound.

## What is kept

| Code | Why |
|---|---|
| `live` | its project exists and no `--idle-days` was given |
| `recently-used` | used within `--idle-days` |
| `no-lockfile` | no `pixi.lock` beside the manifest, so the same environment could not be reinstalled |
| `no-metadata` | pixi's `conda-meta/pixi` is missing; the owner is unknown |
| `volume-unmounted` | the manifest is on a `/Volumes` disk that is not mounted |

An environment whose manifest no longer exists is an orphan and always
clearable. One with an open file, a mapped library, or a working directory of a
running process is never deleted.

*Last used* is the newest of: installation, a cached pixi task, and the access
time of any executable in the environment. Running a program updates its access
time on APFS; on a volume mounted `noatime` only the first two remain.

Clearing a live environment keeps the worktree. The next `pixi run` reinstalls
it from the lockfile. Anything installed into it by hand is lost, and packages
built locally are built again.

## Why it renames first

Pixi decides from a fingerprint file whether an environment is installed. With
`lib/` deleted and the fingerprint left, pixi 0.85 still reports it as
installed. Sheriff therefore renames the directory to `*.sheriff-removing` and
deletes that: an interrupted removal leaves an orphan that the next run reports,
never a broken environment.
