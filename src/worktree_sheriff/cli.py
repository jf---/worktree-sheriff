"""Command-line interface for Worktree Sheriff."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated

import typer

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository
from worktree_sheriff.discovery import discover_repositories
from worktree_sheriff.dupes import DupesReport, report_duplicates
from worktree_sheriff.env_removal import clear_env
from worktree_sheriff.env_storage import measure
from worktree_sheriff.envs import (
    locate_store,
    observe_envs,
    pixi_cache_dir,
    require_store,
)
from worktree_sheriff.errors import EnvBlockedError, EnvInUseError
from worktree_sheriff.evidence import AuditLedger
from worktree_sheriff.growth import GrowthRow, compare
from worktree_sheriff.identities import ByteCount
from worktree_sheriff.ledger import read, write
from worktree_sheriff.park import park_one
from worktree_sheriff.park_evidence import ParkOptions
from worktree_sheriff.park_observe import observe_repository
from worktree_sheriff.scan_store import ScanStore, default_store
from worktree_sheriff.size_walk import measure_tree

app = typer.Typer(
    help="Audit, remove or park only evidence-proven Git worktrees.",
    no_args_is_help=True,
)


@app.command()
def audit(
    repository: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    target: Annotated[str | None, typer.Option("--target")] = None,
    output: Annotated[Path | None, typer.Option("--output")] = None,
    fetch: Annotated[bool, typer.Option("--fetch/--no-fetch")] = True,
    jobs: Annotated[int, typer.Option("--jobs", min=1)] = 4,
) -> None:
    """Audit linked worktrees without mutation."""
    repositories = discover_repositories(repository)
    if output and len(repositories) != 1:
        raise typer.BadParameter("--output requires one direct repository")
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        ledgers = pool.map(
            lambda repo_path: audit_repository(repo_path, target=target, fetch=fetch),
            repositories,
        )
        for ledger in ledgers:
            _echo_ledger(ledger, output)


def _echo_ledger(ledger: AuditLedger, output: Path | None) -> None:
    if output:
        write(ledger, output)
    for candidate in ledger.candidates:
        verdict = "REMOVE" if candidate.removable else "KEEP"
        typer.echo(
            f"{verdict:6} {candidate.candidate_id} "
            f"{candidate.worktree_path} {','.join(candidate.blockers)}"
        )


@app.command()
def apply(
    ledger_path: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True),
    ],
    candidate: Annotated[list[str], typer.Option("--candidate")],
    execute: Annotated[bool, typer.Option("--execute")] = False,
) -> None:
    """Revalidate a ledger selection; mutate only with ``--execute``."""
    completed = apply_ledger(
        read(ledger_path),
        tuple(candidate),
        execute=execute,
        pixi=locate_store(),
    )
    action = "removed" if execute else "validated"
    typer.echo(f"{action}: {', '.join(completed)}")


# Seconds per hour, for the ``--idle-hours`` option.
SECONDS_PER_HOUR = 3600


@app.command()
def park(
    root: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    owner: Annotated[str, typer.Option("--owner")],
    idle_hours: Annotated[float, typer.Option("--idle-hours", min=0)] = 24.0,
    execute: Annotated[bool, typer.Option("--execute")] = False,
) -> None:
    """Snapshot, push and remove worktrees; branches stay. Dry unless ``--execute``."""
    options = ParkOptions.build(
        owner=owner, idle_seconds=int(idle_hours * SECONDS_PER_HOUR)
    )
    pixi = locate_store()
    for repo_path in discover_repositories(root):
        for evidence in observe_repository(repo_path, options):
            if not evidence.parkable:
                detail = evidence.observation_error or ""
                typer.echo(
                    f"KEEP   {evidence.worktree_path} "
                    f"{','.join(evidence.blockers)} {detail}".rstrip()
                )
                continue
            if not execute:
                typer.echo(f"PARK   {evidence.worktree_path} -> {evidence.remote_name}")
                continue
            outcome = park_one(repo_path, evidence, options, pixi=pixi)
            typer.echo(
                f"PARKED {outcome.worktree_path} {outcome.remote_name} "
                f"{outcome.receipt_ref} {outcome.receipt_oid}"
            )


def _gib(size: int) -> str:
    return f"{size / 2**30:.1f} GiB"


def _echo_dupes(report: DupesReport, top: int) -> None:
    bound = "" if report.sharing_known else " (upper bound: sharing unknown)"
    typer.echo(
        f"{report.repository}: reclaimable {_gib(report.reclaimable_bytes)}{bound}, "
        f"already shared {_gib(report.shared_bytes)}, "
        f"duplicate copies {_gib(report.redundant_bytes)}"
    )
    for share in report.per_checkout:
        typer.echo(f"  {_gib(share.reclaimable):>10}  {share.checkout}")
    for group in report.groups[:top]:
        if not group.reclaimable:
            break
        typer.echo(
            f"  group {_gib(group.reclaimable):>10}  "
            f"{len(group.paths)} x {group.size} B  {group.canonical}"
        )


@app.command()
def dupes(
    root: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    min_size: Annotated[str, typer.Option("--min-size")] = "64KiB",
    top: Annotated[int, typer.Option("--top", min=0)] = 5,
    json_output: Annotated[Path | None, typer.Option("--json")] = None,
) -> None:
    """Report identical files across each repository's checkouts. Read-only."""
    reports: list[DupesReport] = []
    for repo_path in discover_repositories(root):
        report = report_duplicates(repo_path, min_size=min_size)
        _echo_dupes(report, top)
        reports.append(report)
    if json_output:
        json_output.write_text(
            "[" + ",".join(report.model_dump_json() for report in reports) + "]\n"
        )


MIB = 2**20
# Default threshold: below 1 GiB a change is noise for a disk-full question.
DEFAULT_MIN_MIB = 1024.0
# Directory levels recorded below the root: ~/Code/CADCAM/repo/.worktrees/wt/x
# is level 5, deep enough to name the payload directory inside a worktree.
DEFAULT_SCAN_DEPTH = 5


def _signed_gib(size: int) -> str:
    return f"{size / 2**30:+.1f} GiB"


def _echo_growth(rows: tuple[GrowthRow, ...], json_output: Path | None) -> None:
    for row in rows:
        typer.echo(
            f"{_signed_gib(row.delta):>11}  {_gib(row.after):>10}  "
            f"{'  ' * row.level}{row.path or '.'}"
        )
    if json_output:
        report = [row.model_dump(mode="json") | {"delta": row.delta} for row in rows]
        json_output.write_text(json.dumps(report, indent=2) + "\n")


StoreOption = Annotated[Path | None, typer.Option("--store", file_okay=False)]
MinMibOption = Annotated[float, typer.Option("--min-mib", min=0)]
JsonOption = Annotated[Path | None, typer.Option("--json")]


def _echo_pixi_cache(scans: ScanStore) -> None:
    """Report pixi's cache, usually the largest single consumer, and keep the scan."""
    cache = pixi_cache_dir()
    if cache is None:
        return
    snapshot = measure_tree(cache, depth=1)
    scans.save(snapshot)
    typer.echo(
        f"pixi cache {snapshot.root}: {_gib(snapshot.nodes[''])} "
        "as du counts it (clones count per copy; `envs` shows what deleting frees)"
    )
    children = [(size, name) for name, size in snapshot.nodes.items() if name]
    for size, name in sorted(children, reverse=True):
        typer.echo(f"  {_gib(size):>10}  {name}")
    for name in snapshot.unreadable:
        typer.echo(f"UNREADABLE {name}")


@app.command()
def sizes(
    root: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    depth: Annotated[int, typer.Option("--depth", min=1)] = DEFAULT_SCAN_DEPTH,
    store: StoreOption = None,
    min_mib: MinMibOption = DEFAULT_MIN_MIB,
    json_output: JsonOption = None,
) -> None:
    """Measure and store allocated bytes per directory; show growth since last scan.

    Pixi's cache is measured and reported first. Read-only below ``root`` and the
    cache; writes one scan file for each to the store.
    """
    scans = ScanStore(store or default_store())
    _echo_pixi_cache(scans)
    previous = scans.latest(root)
    snapshot = measure_tree(root, depth=depth)
    path = scans.save(snapshot)
    elapsed = (snapshot.finished - snapshot.started).total_seconds()
    typer.echo(
        f"scanned {snapshot.root}: {_gib(snapshot.nodes[''])} "
        f"in {elapsed:.0f} s -> {path}"
    )
    for name in snapshot.unreadable:
        typer.echo(f"UNREADABLE {name}")
    if previous is None:
        typer.echo("first scan of this root: run `sizes` again later for growth")
        return
    typer.echo(f"growth since {previous.finished:%Y-%m-%d %H:%M} UTC:")
    rows = compare(previous, snapshot, min_change=ByteCount(int(min_mib * MIB)))
    _echo_growth(rows, json_output)


@app.command()
def growth(
    root: Annotated[Path, typer.Argument(file_okay=False)],
    store: StoreOption = None,
    min_mib: MinMibOption = DEFAULT_MIN_MIB,
    json_output: JsonOption = None,
) -> None:
    """Show growth between the two latest stored scans of ``root``. No walk."""
    before, after = ScanStore(store or default_store()).latest_two(root)
    typer.echo(
        f"growth {before.finished:%Y-%m-%d %H:%M} -> "
        f"{after.finished:%Y-%m-%d %H:%M} UTC:"
    )
    rows = compare(before, after, min_change=ByteCount(int(min_mib * MIB)))
    _echo_growth(rows, json_output)


@app.command()
def envs(
    idle_days: Annotated[float | None, typer.Option("--idle-days", min=0)] = None,
    execute: Annotated[bool, typer.Option("--execute")] = False,
    json_output: Annotated[Path | None, typer.Option("--json")] = None,
) -> None:
    """Report detached pixi environments; delete clearable ones with ``--execute``.

    Orphans are always clearable. ``--idle-days`` adds environments unused for
    that long; pixi reinstalls them from the lockfile.
    """
    pixi = require_store()
    evidence = observe_envs(pixi, idle_days=idle_days)
    usage = measure(pixi)
    rows = sorted(
        ((usage.freed_by((env.name,)), env) for env in evidence),
        key=lambda row: (-row[0], row[1].name),
    )
    for freed, env in rows:
        verdict = "CLEAR" if env.clearable else "KEEP"
        typer.echo(
            f"{verdict:6} {_gib(freed):>9} of {_gib(usage.apparent[env.name]):>9}  "
            f"idle {env.idle_days:5.1f}d  {env.state:7}  {env.name}  "
            f"{','.join(env.blockers)}  {' '.join(env.manifests)}".rstrip()
        )
    selected = tuple(env.name for _, env in rows if env.clearable)
    typer.echo(
        f"clearable: {len(selected)} of {len(rows)} environments, "
        f"{_gib(usage.freed_by(selected))} together"
    )
    if json_output:
        report = [
            env.model_dump(mode="json")
            | {"freed_bytes": freed, "apparent_bytes": usage.apparent[env.name]}
            for freed, env in rows
        ]
        json_output.write_text(json.dumps(report, indent=2) + "\n")
    if execute:
        for name in selected:
            try:
                clear_env(pixi, name, idle_days=idle_days)
            except (EnvBlockedError, EnvInUseError) as error:
                typer.echo(f"KEPT    {error}")
            else:
                typer.echo(f"CLEARED {name}")
