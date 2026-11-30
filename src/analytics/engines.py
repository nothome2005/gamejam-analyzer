"""Game engine analytics aggregation module (REQ-F-009, AC-F-009)."""

from dataclasses import dataclass

from src.submissions.models import Submission


@dataclass
class EngineStat:
    """Aggregated usage statistics for a single game engine.

    Attributes:
        engine: Normalized game engine name (e.g., ``Godot``, ``Unity``).
        count: Number of submissions built with this engine.
        percentage: Share of total submissions in percent (rounded to 2 decimals).
    """

    engine: str
    count: int
    percentage: float


def aggregate_engine_stats(submissions: list[Submission]) -> list[EngineStat]:
    """Compute distribution of game engines used in submissions (AC-F-009).

    Args:
        submissions: Collection of project submissions to aggregate.

    Returns:
        List of ``EngineStat`` items sorted by ``count`` descending. Returns ``[]``
        if ``submissions`` is empty.
    """
    if not submissions:
        return []

    counts: dict[str, int] = {}
    for sub in submissions:
        engine_name = sub.engine.strip() if sub.engine else "Unknown"
        counts[engine_name] = counts.get(engine_name, 0) + 1

    total = len(submissions)
    stats = []
    for eng, count in counts.items():
        pct = round((count / total) * 100.0, 2)
        stats.append(EngineStat(engine=eng, count=count, percentage=pct))

    stats.sort(key=lambda s: s.count, reverse=True)
    return stats
