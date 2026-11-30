"""Build distribution validation service (REQ-F-004, AC-F-004)."""


class DistributionError(ValueError):
    """Raised when build distribution URL or size violates jam regulations."""


def validate_build_distribution(build_url: str, build_size_mb: float) -> bool:
    """Validate distribution parameters and the 500 MB size limit (AC-F-004, BDD-SC-006).

    Args:
        build_url: External distribution URL (e.g., Itch.io, GameJolt, WebGL).
        build_size_mb: Declared build archive size in megabytes.

    Returns:
        True if distribution parameters satisfy jam limits.

    Raises:
        DistributionError: If ``build_url`` is empty or ``build_size_mb > 500.0``.
    """
    if not build_url or not isinstance(build_url, str):
        raise DistributionError("URL дистрибуції обов'язковий")

    if build_size_mb > 500.0:
        raise DistributionError(
            f"Розмір білда ({build_size_mb} МБ) перевищує допустимий ліміт джему (500 МБ)"
        )

    return True
