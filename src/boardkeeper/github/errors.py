"""Errors raised by the GitHub reader, and the translation from githubkit's exceptions.

Every error the reader raises is a ``GitHubReaderError`` subclass, so callers (the Discord bot,
the CLI) have one exception family to handle.
"""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta

from githubkit.exception import RateLimitExceeded, RequestFailed, RequestTimeout


class GitHubReaderError(Exception):
    """Base class for everything the GitHub reader raises."""


class IssueNotFoundError(GitHubReaderError, LookupError):
    """The issue doesn't exist, isn't visible to the token, is a pull request, or was moved."""

    def __init__(self, number: int, reason: str = "not found") -> None:
        super().__init__(f"issue #{number}: {reason}")
        self.number = number
        self.reason = reason


class RateLimitedError(GitHubReaderError):
    """GitHub's rate limit was hit and won't lift soon."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(f"GitHub rate limit hit; try again in {retry_after}")
        self.retry_after = retry_after


class GitHubUnavailableError(GitHubReaderError):
    """GitHub timed out or kept failing after retries."""


class GitHubRequestError(GitHubReaderError):
    """GitHub rejected the request (a 4xx other than the cases below)."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"GitHub rejected the request ({status_code}): {message}")
        self.status_code = status_code


class GitHubAuthError(GitHubRequestError):
    """The token is missing, invalid or expired (401), or lacks permission (403)."""


@contextmanager
def translate_errors(issue_number: int | None = None) -> Generator[None]:
    """Turn githubkit's exceptions into ours. Runs after githubkit's retries gave up.

    Pass ``issue_number`` when the request is about one issue: a 404 or 410 then becomes
    ``IssueNotFoundError``.
    """
    try:
        yield
    except RateLimitExceeded as error:  # a RequestFailed subclass, so it must come first
        raise RateLimitedError(error.retry_after) from error
    except RequestTimeout as error:
        raise GitHubUnavailableError("GitHub timed out") from error
    except RequestFailed as error:
        status = error.response.status_code
        if status >= 500:
            raise GitHubUnavailableError(f"GitHub error {status}") from error
        if issue_number is not None and status in (404, 410):
            raise IssueNotFoundError(issue_number) from error
        if status in (401, 403):
            raise GitHubAuthError(status, _message(error)) from error
        raise GitHubRequestError(status, _message(error)) from error


def _message(error: RequestFailed) -> str:
    """GitHub's own error message, if the response has one."""
    try:
        body = error.response.json()
    except ValueError:
        return "no details"
    message = body.get("message") if isinstance(body, dict) else None
    return message if isinstance(message, str) else "no details"
