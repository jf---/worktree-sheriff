"""Command-line interface for Worktree Sheriff."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated

import typer

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository
from worktree_sheriff.discovery import discover_repositories
from worktree_sheriff.dupes import DupesReport, report_duplicates
from worktree_sheriff.evidence import AuditLedger
from worktree_sheriff.ledger import read, write
from worktree_sheriff.park import park_one
from worktree_sheriff.park_evidence import ParkOptions
from worktree_sheriff.park_observe import observe_repository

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
            outcome = park_one(repo_path, evidence, options)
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
