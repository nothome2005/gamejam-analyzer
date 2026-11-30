"""Git hosting provider adapter interfaces and mock implementations (AC-NF-006)."""

from abc import ABC, abstractmethod


class GitProviderAdapter(ABC):
    """Abstract adapter interface for external Git hosting services (AC-NF-006)."""

    @abstractmethod
    def verify_commit_exists(self, repo_url: str, commit_hash: str) -> bool:
        """Verify that a commit hash exists in the target repository.

        Args:
            repo_url: Public URL of the Git repository.
            commit_hash: Full SHA-1 (40 hex chars) or SHA-256 (64 hex chars) commit hash.

        Returns:
            True if the commit exists and is reachable, False otherwise.
        """

    @abstractmethod
    def fetch_archive_hash(self, repo_url: str, commit_hash: str) -> str:
        """Compute or retrieve the SHA-256 checksum of the release archive at a commit.

        Args:
            repo_url: Public URL of the Git repository.
            commit_hash: Target commit hash.

        Returns:
            64-character lowercase hexadecimal SHA-256 checksum string.
        """


class MockGitHubAdapter(GitProviderAdapter):
    """In-memory mock adapter simulating GitHub repository verification."""

    def verify_commit_exists(self, repo_url: str, commit_hash: str) -> bool:
        """Validate commit hash length for GitHub (40 or 64 characters)."""
        return len(commit_hash) in (40, 64)

    def fetch_archive_hash(self, repo_url: str, commit_hash: str) -> str:
        """Return a deterministic mock SHA-256 archive checksum."""
        return "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


class MockGitLabAdapter(GitProviderAdapter):
    """In-memory mock adapter simulating GitLab repository verification."""

    def verify_commit_exists(self, repo_url: str, commit_hash: str) -> bool:
        """Validate commit hash length for GitLab (40 or 64 characters)."""
        return len(commit_hash) in (40, 64)

    def fetch_archive_hash(self, repo_url: str, commit_hash: str) -> str:
        """Return a deterministic mock SHA-256 archive checksum."""
        return "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
