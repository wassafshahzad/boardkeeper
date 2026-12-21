"""Read-only GitHub Issues reader: a thin wrapper around githubkit.

It returns Boardkeeper's own types from ``boardkeeper.github.model``, never githubkit models.
Searches only accept an ``IssueFilter``, so callers can't send their own query text. Issue
titles, bodies and comments come from anyone who can open an issue: treat them as untrusted.
Errors are defined in ``boardkeeper.github.errors``.
"""

from collections.abc import Iterable, Sequence
from contextlib import ExitStack
from datetime import timedelta
from itertools import islice
from types import TracebackType
from typing import Any, Final, Self

import httpx2
from githubkit import GitHub
from githubkit.exception import GitHubException, RateLimitExceeded, RequestTimeout
from githubkit.retry import RetryChainDecision, RetryDecisionFunc, RetryOption, RetryServerError
from githubkit_schemas.v2026_03_10.models import Issue as GitHubIssue
from githubkit_schemas.v2026_03_10.models import IssueComment as GitHubComment
from githubkit_schemas.v2026_03_10.models import IssueSearchResultItem as GitHubSearchItem
from githubkit_schemas.v2026_03_10.models import Label as GitHubLabel
from githubkit_schemas.v2026_03_10.models import SimpleUser

from boardkeeper.github.errors import IssueNotFoundError, translate_errors
from boardkeeper.github.filters import IssueFilter
from boardkeeper.github.model import Comment, Comments, Issue, IssueSearchResult, Labels
from boardkeeper.settings import GitHubSettings

API_VERSION: Final = "2026-03-10"
_MAX_PER_PAGE = 100


def _retry_briefly(max_rate_limit_wait: timedelta) -> RetryDecisionFunc:
    """Retry once on a timeout, and once on a rate limit that lifts within the given time."""

    def decide(exc: GitHubException, retry_count: int) -> RetryOption:
        if retry_count >= 1:
            return RetryOption(False)
        if isinstance(exc, RequestTimeout):
            return RetryOption(True, timedelta(seconds=1))
        if isinstance(exc, RateLimitExceeded) and exc.retry_after <= max_rate_limit_wait:
            return RetryOption(True, exc.retry_after)
        return RetryOption(False)

    return decide


def build_client(
    settings: GitHubSettings, transport: httpx2.BaseTransport | None = None
) -> GitHub[Any]:
    """A githubkit client with the timeout and retry rules from settings.

    ``transport`` is for tests.
    """
    return GitHub(
        settings.token.get_secret_value(),
        timeout=settings.timeout_seconds,
        auto_retry=RetryChainDecision(
            _retry_briefly(timedelta(seconds=settings.max_rate_limit_wait_seconds)),
            RetryServerError(max_retry=settings.server_error_retries),
        ),
        transport=transport,
    )


def _text(value: object) -> str | None:
    """githubkit marks missing fields as UNSET; treat those like None."""
    return value if isinstance(value, str) else None


def _login(user: SimpleUser | None) -> str | None:
    return user.login if user is not None else None


def _is_bot(user: SimpleUser | None) -> bool:
    # GitHub sets the account type to "Bot" for bot accounts.
    return user is not None and user.type == "Bot"


def _label_names(labels: Sequence[object]) -> tuple[str, ...]:
    """Labels can be plain names or objects with a ``name``; skip any without a name."""
    names: list[str] = []
    for label in labels:
        name = label if isinstance(label, str) else _text(getattr(label, "name", None))
        if name:
            names.append(name)
    return tuple(names)


def _to_issue(item: GitHubIssue | GitHubSearchItem) -> Issue:
    assignees = item.assignees if isinstance(item.assignees, list) else []
    return Issue(
        number=item.number,
        title=item.title,
        body=_text(item.body),
        state=item.state,
        labels=_label_names(item.labels),
        assignees=tuple(user.login for user in assignees),
        author=_login(item.user),
        author_is_bot=_is_bot(item.user),
        is_pull_request=bool(item.pull_request),
        comment_count=item.comments,
        reaction_count=item.reactions.total_count if item.reactions else 0,
        created_at=item.created_at,
        updated_at=item.updated_at,
        closed_at=item.closed_at,
        url=item.html_url,
    )


def _to_comment(comment: GitHubComment) -> Comment:
    return Comment(
        id=comment.id,
        body=_text(comment.body),
        author=_login(comment.user),
        author_is_bot=_is_bot(comment.user),
        author_association=_text(comment.author_association),
        created_at=comment.created_at,
        updated_at=comment.updated_at,
        url=comment.html_url,
    )


class GitHubConnector:
    """Reads one repository's issues.

    Use it as a context manager (``with connector:``) to reuse one HTTP connection for every
    request; without it, each request opens its own connection.
    """

    def __init__(self, settings: GitHubSettings, client: GitHub[Any] | None = None) -> None:
        self._owner = settings.owner
        self._repo = settings.repository
        self._comments_per_page = settings.comments_per_page
        self._max_comment_pages = settings.max_comment_pages
        self._max_label_pages = settings.max_label_pages
        self._client = client or build_client(settings)
        self._rest = self._client.rest(API_VERSION)
        self._connection = ExitStack()

    def __enter__(self) -> Self:
        self._connection.enter_context(self._client)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._connection.__exit__(exc_type, exc_value, traceback)

    def search_issues(self, issue_filter: IssueFilter) -> IssueSearchResult:
        """Search this repository, highest or newest first, in one request.

        Only takes an ``IssueFilter``, whose values are checked and escaped, so the query is
        always limited to this repository. ``total_count`` counts every match, not only the
        ``limit`` returned.
        """
        query = f"repo:{self._owner}/{self._repo} {issue_filter.to_query()}".strip()
        with translate_errors():
            result = self._rest.search.issues_and_pull_requests(
                q=query,
                sort=issue_filter.sort,
                order="desc",
                per_page=issue_filter.limit,
                advanced_search="true",
            ).parsed_data
        return IssueSearchResult(
            total_count=result.total_count,
            incomplete=result.incomplete_results,
            issues=tuple(_to_issue(item) for item in result.items),
        )

    def get_issue(self, number: int) -> Issue:
        """Return one issue from this repository, including its body.

        Raises ``IssueNotFoundError`` for pull requests and for issues moved to another
        repository (githubkit follows GitHub's redirect to the new location).
        """
        with translate_errors(issue_number=number):
            issue = self._rest.issues.get(self._owner, self._repo, number).parsed_data
        if issue.pull_request:
            raise IssueNotFoundError(number, "is a pull request")
        if issue.number != number or not self._is_this_repo(issue.repository_url):
            raise IssueNotFoundError(number, "moved to another repository")
        return _to_issue(issue)

    def _is_this_repo(self, repository_url: str) -> bool:
        # GitHub owner and repository names are case-insensitive.
        expected = f"/repos/{self._owner}/{self._repo}".lower()
        return repository_url.lower().endswith(expected)

    def get_comments(self, number: int) -> Comments:
        """Return an issue's comments, oldest first, up to a limit.

        Checks the issue first (one extra request), so missing issues, pull requests and moved
        issues raise ``IssueNotFoundError`` exactly as in ``get_issue``. ``truncated`` is true
        if the issue has more comments than were read, so callers never treat a partial list
        as complete.
        """
        self.get_issue(number)
        limit = self._max_comment_pages * self._comments_per_page
        pages: Iterable[GitHubComment] = self._client.rest.paginate(
            self._rest.issues.list_comments,
            owner=self._owner,
            repo=self._repo,
            issue_number=number,
            per_page=self._comments_per_page,
        )
        with translate_errors(issue_number=number):
            # Read one extra comment to find out whether there are more than the limit.
            read = list(islice(pages, limit + 1))
        return Comments(
            items=tuple(_to_comment(comment) for comment in read[:limit]),
            truncated=len(read) > limit,
        )

    def get_labels(self) -> Labels:
        """Return the repository's label names, in GitHub's order, up to a limit.

        ``truncated`` is true if the repository has more labels than were read.
        """
        limit = self._max_label_pages * _MAX_PER_PAGE
        pages: Iterable[GitHubLabel] = self._client.rest.paginate(
            self._rest.issues.list_labels_for_repo,
            owner=self._owner,
            repo=self._repo,
            per_page=_MAX_PER_PAGE,
        )
        with translate_errors():
            read = list(islice(pages, limit + 1))
        return Labels(
            names=tuple(label.name for label in read[:limit]),
            truncated=len(read) > limit,
        )
