"""What changed between two size scans of one root, as a pruned tree."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from worktree_sheriff.identities import ByteCount
from worktree_sheriff.size_walk import SizeSnapshot


class GrowthRow(BaseModel):
    """One directory whose allocated bytes changed by at least the threshold."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    path: str
    level: int
    before: ByteCount
    after: ByteCount

    @property
    def delta(self) -> int:
        """Bytes gained; negative when the directory shrank."""
        return self.after - self.before


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def compare(
    before: SizeSnapshot, after: SizeSnapshot, *, min_change: ByteCount
) -> tuple[GrowthRow, ...]:
    """List directories that changed by ``min_change`` or more, depth first.

    Each such directory is listed with its ancestors, so the output reads as a
    path from the root to where the bytes went, also where gains and losses
    below a directory cancel out. Siblings are ordered by the size of their
    change, largest first. Paths new or gone count from zero.

    Raises:
        ValueError: The scans measure different roots.
    """
    if before.root != after.root:
        raise ValueError(f"scans of different roots: {before.root} vs {after.root}")
    depth = min(before.depth, after.depth)
    rows = {
        path: GrowthRow(
            path=path,
            level=level,
            before=before.nodes.get(path, ByteCount(0)),
            after=after.nodes.get(path, ByteCount(0)),
        )
        for path in before.nodes.keys() | after.nodes.keys()
        if (level := len(path.split("/")) if path else 0) <= depth
    }
    shown: set[str] = set()
    for path, row in rows.items():
        if abs(row.delta) < min_change:
            continue
        ancestor = path
        while ancestor not in shown:
            shown.add(ancestor)
            if not ancestor:
                break
            ancestor = _parent(ancestor)
    children: dict[str, list[GrowthRow]] = {}
    for path in shown - {""}:
        children.setdefault(_parent(path), []).append(rows[path])
    ordered: list[GrowthRow] = []
    pending = [rows[""]] if "" in shown else []
    while pending:
        row = pending.pop()
        ordered.append(row)
        below = sorted(
            children.get(row.path, []), key=lambda r: (-abs(r.delta), r.path)
        )
        pending.extend(reversed(below))
    return tuple(ordered)
