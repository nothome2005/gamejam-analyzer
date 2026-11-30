"""Public catalog query and filtering service (REQ-F-010, REQ-F-011)."""

from src.submissions.models import Submission


class CatalogService:
    """Provides paginated and filterable access to public jam submissions."""

    def __init__(self, submissions: list[Submission] | None = None):
        self._submissions = submissions or []

    def get_public_catalog(
        self,
        engine: str | None = None,
        genre: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Query the public catalog with pagination, engine, and genre filters (AC-F-010, AC-F-011.4).

        Args:
            engine: Optional case-insensitive game engine filter.
            genre: Optional case-insensitive genre filter.
            page: 1-based page number.
            page_size: Maximum number of items per page.

        Returns:
            Dictionary with keys ``total``, ``page``, ``page_size``, and ``items``.
        """
        items = self._submissions
        if engine:
            items = [s for s in items if s.engine.lower() == engine.lower()]
        if genre:
            genre_lower = genre.lower()
            items = [
                s for s in items if any(g.lower() == genre_lower for g in getattr(s, "genres", []))
            ]

        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        paginated_items = items[start_idx:end_idx]

        return {"total": len(items), "page": page, "page_size": page_size, "items": paginated_items}
