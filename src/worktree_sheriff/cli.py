"""Command-line interface for Worktree Sheriff."""

from pathlib import Path
from typing import Annotated

import typer

from worktree_sheriff.apply import apply_ledger
from worktree_sheriff.audit import audit_repository
from worktree_sheriff.discovery import discover_repositories
from worktree_sheriff.ledger import read, write

app = typer.Typer(
    help="Audit and remove only evidence-proven Git worktrees.",
    no_args_is_help=True,
)


@app.command()
def audit(
    repository: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    target: Annotated[str | None, typer.Option("--target")] = None,
    output: Annotated[Path | None, typer.Option("--output")] = None,
    fetch: Annotated[bool, typer.Option("--fetch/--no-fetch")] = True,
) -> None:
    """Audit linked worktrees without mutation."""
    repositories = discover_repositories(repository)
    if output and len(repositories) != 1:
        raise typer.BadParameter("--output requires one direct repository")
    for repo_path in repositories:
        ledger = audit_repository(repo_path, target=target, fetch=fetch)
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
