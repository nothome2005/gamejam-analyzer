"""
Genre Analytics Module (REQ-F-011, AC-F-011.5, Addendum 02).
"""

from dataclasses import dataclass

from src.submissions.models import Submission


@dataclass
class GenreStat:
    """Aggregated usage statistics for a single game genre.

    Attributes:
        genre: Standardized genre name from ``ALLOWED_GENRES``.
        count: Number of submissions tagged with this genre.
        percentage: Share of total unique submissions in percent (rounded to 2 decimals).
    """

    genre: str
    count: int
    percentage: float


def aggregate_genre_stats(submissions: list[Submission]) -> list[GenreStat]:
    """Compute distribution and percentage of genres across submitted projects.

    Args:
        submissions: Collection of project submissions to analyze.

    Returns:
        List of ``GenreStat`` items sorted by ``count`` descending.
    """
    if not submissions:
        return []

    counts: dict[str, int] = {}
    for sub in submissions:
        sub_genres = getattr(sub, "genres", []) or []
        for g in sub_genres:
            g_clean = g.strip()
            counts[g_clean] = counts.get(g_clean, 0) + 1

    total_submissions = len(submissions)
    stats = []
    for genre, count in counts.items():
        pct = round((count / total_submissions) * 100.0, 2)
        stats.append(GenreStat(genre=genre, count=count, percentage=pct))

    stats.sort(key=lambda s: s.count, reverse=True)
    return stats
