"""GitHubConnector tests. A mock transport answers every request, so nothing reaches GitHub."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from boardkeeper.github.errors import (
    GitHubAuthError,
    GitHubRequestError,
    GitHubUnavailableError,
    IssueNotFoundError,
    RateLimitedError,
)
from boardkeeper.github.filters import IssueFilter
from boardkeeper.github.main import API_VERSION, GitHubConnector, build_client
from boardkeeper.settings import GitHubSettings

API = "https://api.github.com"
CREATED = "2026-12-01T09:00:00Z"
UPDATED = "2026-12-02T10:00:00Z"


def _user(login: str, kind: str = "User") -> dict[str, Any]:
    url = f"{API}/users/{login}"
    return {
        "login": login,
        "id": 1,
        "node_id": "U_1",
        "avatar_url": "https://avatars.example/1",
        "gravatar_id": None,
        "url": url,
        "html_url": f"https://github.com/{login}",
        "followers_url": f"{url}/followers",
        "following_url": f"{url}/following",
        "gists_url": f"{url}/gists",
        "starred_url": f"{url}/starred",
        "subscriptions_url": f"{url}/subscriptions",
        "organizations_url": f"{url}/orgs",
        "repos_url": f"{url}/repos",
        "events_url": f"{url}/events",
        "received_events_url": f"{url}/received_events",
        "type": kind,
        "site_admin": False,
    }


def _issue(number: int, **extra: Any) -> dict[str, Any]:
    url = f"{API}/repos/o/r/issues/{number}"
    return {
        "id": number,
        "node_id": f"I_{number}",
        "url": url,
        "repository_url": f"{API}/repos/o/r",
        "labels_url": f"{url}/labels{{/name}}",
        "comments_url": f"{url}/comments",
        "events_url": f"{url}/events",
        "html_url": f"https://github.com/o/r/issues/{number}",
        "number": number,
        "state": "open",
        "title": f"Issue {number}",
        "body": "Steps to reproduce",
        "user": _user("reporter"),
        "labels": [{"id": 1, "name": "bug"}, {"id": 2, "name": "needs triage"}],
        "assignees": [_user("maintainer")],
        "milestone": None,
        "locked": False,
        "comments": 3,
        "closed_at": None,
        "created_at": CREATED,
        "updated_at": UPDATED,
        "author_association": "NONE",
        **extra,
    }


def _comment(comment_id: int, author: str = "helper", kind: str = "User") -> dict[str, Any]:
    return {
        "id": comment_id,
        "node_id": f"C_{comment_id}",
        "url": f"{API}/repos/o/r/issues/comments/{comment_id}",
        "body": f"Comment {comment_id}",
        "html_url": f"https://github.com/o/r/issues/1#issuecomment-{comment_id}",
        "user": _user(author, kind),
        "created_at": CREATED,
        "updated_at": UPDATED,
        "issue_url": f"{API}/repos/o/r/issues/1",
        "author_association": "CONTRIBUTOR",
    }


def _comments_handler(
    comments: list[dict[str, Any]],
) -> Callable[[httpx2.Request], httpx2.Response]:
    """Answers the issue check that get_comments makes first, then the comments."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/repos/o/r/issues/1":
            return httpx2.Response(200, json=_issue(1))
        assert request.url.path == "/repos/o/r/issues/1/comments"
        return httpx2.Response(200, json=comments)

    return handler


def _connector(
    handler: Callable[[httpx2.Request], httpx2.Response], **settings_overrides: Any
) -> GitHubConnector:
    # Validated like real settings, but without reading the environment or .env.
    settings = GitHubSettings(
        _env_file=None,  # type: ignore[call-arg]
        token=SecretStr("test-token"),
        owner="o",
        repository="r",
        **settings_overrides,
    )
    client = build_client(settings, transport=httpx2.MockTransport(handler))
    return GitHubConnector(settings, client=client)


def test_get_issue_returns_boardkeeper_issue() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/repos/o/r/issues/1"
        # This endpoint can return labels as plain names as well as objects.
        labels = [{"id": 1, "name": "bug"}, "needs triage", {"id": 3, "name": None}]
        return httpx2.Response(200, json=_issue(1, user=_user("renovate", "Bot"), labels=labels))

    issue = _connector(handler).get_issue(1)

    assert issue.title == "Issue 1"
    assert issue.body == "Steps to reproduce"
    assert issue.labels == ("bug", "needs triage")
    assert issue.author_is_bot


def test_get_issue_treats_pull_requests_as_not_found() -> None:
    pull_request = {
        "url": f"{API}/repos/o/r/pulls/2",
        "html_url": "https://github.com/o/r/pull/2",
        "diff_url": "https://github.com/o/r/pull/2.diff",
        "patch_url": "https://github.com/o/r/pull/2.patch",
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=_issue(2, pull_request=pull_request))

    with pytest.raises(IssueNotFoundError):
        _connector(handler).get_issue(2)


def test_get_issue_raises_not_found_for_404() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not Found"})

    with pytest.raises(IssueNotFoundError):
        _connector(handler).get_issue(404)


def test_get_comments_converts_comments() -> None:
    handler = _comments_handler([_comment(1), _comment(2, "github-actions", "Bot")])

    comments = _connector(handler).get_comments(1)

    assert not comments.truncated
    assert [c.author for c in comments.items] == ["helper", "github-actions"]
    assert [c.author_is_bot for c in comments.items] == [False, True]
    assert comments.items[0].author_association == "CONTRIBUTOR"


def test_get_comments_reports_when_comments_were_cut_off() -> None:
    # Allow 2 comments, then return 3: the third shows there were more than the limit.
    handler = _comments_handler([_comment(1), _comment(2), _comment(3)])

    comments = _connector(handler, comments_per_page=2, max_comment_pages=1).get_comments(1)

    assert comments.truncated
    assert [c.id for c in comments.items] == [1, 2]


def test_get_issue_rejects_an_issue_moved_to_another_repository() -> None:
    # githubkit follows the 301 GitHub sends for a transferred issue.
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/repos/o/r/issues/7":
            location = f"{API}/repos/other/repo/issues/42"
            return httpx2.Response(301, headers={"location": location})
        return httpx2.Response(200, json=_issue(42, repository_url=f"{API}/repos/other/repo"))

    with pytest.raises(IssueNotFoundError, match="moved"):
        _connector(handler).get_issue(7)


def test_get_issue_accepts_owner_and_repository_in_any_case() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=_issue(1, repository_url=f"{API}/repos/O/R"))

    assert _connector(handler).get_issue(1).number == 1


def test_get_issue_reads_the_reaction_count() -> None:
    reactions = {"url": "", "total_count": 5, "+1": 4, "-1": 0, "laugh": 0, "confused": 0}
    reactions |= {"heart": 1, "hooray": 0, "eyes": 0, "rocket": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=_issue(1, reactions=reactions))

    assert _connector(handler).get_issue(1).reaction_count == 5


def test_get_comments_raises_not_found_for_a_missing_issue() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"message": "Not Found"})

    with pytest.raises(IssueNotFoundError):
        _connector(handler).get_comments(999)


def test_get_comments_refuses_pull_requests() -> None:
    pull_request = {"url": "", "html_url": "", "diff_url": "", "patch_url": ""}

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert not request.url.path.endswith("/comments"), "comments must not be fetched"
        return httpx2.Response(200, json=_issue(1, pull_request=pull_request))

    with pytest.raises(IssueNotFoundError, match="pull request"):
        _connector(handler).get_comments(1)


@pytest.mark.parametrize("status", [401, 403])
def test_auth_failures_raise_auth_error(status: int) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json={"message": "Bad credentials"})

    with pytest.raises(GitHubAuthError, match="Bad credentials"):
        _connector(handler).search_issues(IssueFilter())


def test_other_rejected_requests_raise_request_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(422, json={"message": "Validation Failed"})

    with pytest.raises(GitHubRequestError) as caught:
        _connector(handler).search_issues(IssueFilter())

    assert caught.value.status_code == 422
    assert not isinstance(caught.value, GitHubAuthError)


# --- search_issues ---


def _search_item(number: int, **extra: Any) -> dict[str, Any]:
    return _issue(number, score=1.0, **extra)


def _search_response(*items: dict[str, Any], total: int | None = None) -> httpx2.Response:
    total_count = len(items) if total is None else total
    body = {
        "total_count": total_count,
        "incomplete_results": False,
        "items": list(items),
        "search_type": "lexical",
    }
    return httpx2.Response(200, json=body)


def test_search_sends_the_filter_as_one_query_for_this_repository() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return _search_response()

    issue_filter = IssueFilter(
        labels=("bug",),
        unassigned=True,
        created_after=datetime(2026, 12, 13, tzinfo=UTC),
        sort="reactions",
        limit=5,
    )
    _connector(handler).search_issues(issue_filter)

    [request] = requests
    assert request.url.path == "/search/issues"
    params = request.url.params
    assert params["q"] == (
        'repo:o/r is:issue is:open label:"bug" no:assignee created:>=2026-12-13T00:00:00Z'
    )
    assert params["sort"] == "reactions"
    assert params["order"] == "desc"
    assert params["per_page"] == "5"
    assert params["advanced_search"] == "true"
    assert request.headers["X-GitHub-Api-Version"] == API_VERSION


def test_search_returns_boardkeeper_issues_and_the_total_count() -> None:
    reactions = {"url": "", "total_count": 7, "+1": 7, "-1": 0, "laugh": 0, "confused": 0}
    reactions |= {"heart": 0, "hooray": 0, "eyes": 0, "rocket": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        items = (_search_item(3, reactions=reactions), _search_item(1))
        return _search_response(*items, total=42)

    result = _connector(handler).search_issues(IssueFilter(limit=2))

    assert result.total_count == 42
    assert not result.incomplete
    assert [issue.number for issue in result.issues] == [3, 1]
    assert result.issues[0].reaction_count == 7
    assert result.issues[0].labels == ("bug", "needs triage")
    assert result.issues[0].url == "https://github.com/o/r/issues/3"


# --- get_labels ---


def _label(label_id: int, name: str) -> dict[str, Any]:
    return {
        "id": label_id,
        "node_id": f"L_{label_id}",
        "url": f"{API}/repos/o/r/labels/{name}",
        "name": name,
        "description": None,
        "color": "ededed",
        "default": False,
        "archived_at": None,
        "archived_by": None,
    }


def _labels_handler(
    pages: list[list[dict[str, Any]]],
) -> Callable[[httpx2.Request], httpx2.Response]:
    """Serves ``pages`` one by one, with a Link header to the next page, like GitHub."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/repos/o/r/labels"
        page = int(request.url.params.get("page", "1"))
        headers = {}
        if page < len(pages):
            next_url = f"{API}/repos/o/r/labels?per_page=100&page={page + 1}"
            headers["link"] = f'<{next_url}>; rel="next"'
        return httpx2.Response(200, json=pages[page - 1], headers=headers)

    return handler


def test_get_labels_reads_every_page() -> None:
    handler = _labels_handler([[_label(1, "bug"), _label(2, "docs")], [_label(3, "help wanted")]])

    labels = _connector(handler).get_labels()

    assert labels.names == ("bug", "docs", "help wanted")
    assert not labels.truncated


def test_get_labels_reports_when_labels_were_cut_off() -> None:
    first_page = [_label(i, f"label-{i}") for i in range(100)]
    handler = _labels_handler([first_page, [_label(100, "one-too-many")]])

    labels = _connector(handler, max_label_pages=1).get_labels()

    assert len(labels.names) == 100
    assert "one-too-many" not in labels.names
    assert labels.truncated


# --- retries ---


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Records githubkit's waits between retries instead of sleeping."""
    recorded: list[float] = []
    monkeypatch.setattr("githubkit.core.time.sleep", recorded.append)
    return recorded


def _responses(
    *answers: httpx2.Response | type[Exception],
) -> tuple[Callable[[httpx2.Request], httpx2.Response], list[httpx2.Request]]:
    """A handler that gives ``answers`` in order (an exception class is raised)."""
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        answer = answers[len(requests)]
        requests.append(request)
        if isinstance(answer, httpx2.Response):
            return answer
        raise answer("simulated", request=request)  # type: ignore[call-arg]

    return handler, requests


def _rate_limited(retry_after_seconds: int) -> httpx2.Response:
    headers = {"retry-after": str(retry_after_seconds)}
    return httpx2.Response(403, headers=headers, json={"message": "You have exceeded a rate limit"})


def test_a_short_rate_limit_is_waited_out_once(waits: list[float]) -> None:
    handler, requests = _responses(_rate_limited(5), _search_response())

    result = _connector(handler).search_issues(IssueFilter())

    assert result.total_count == 0
    assert len(requests) == 2
    assert waits == [5]


def test_a_long_rate_limit_fails_fast(waits: list[float]) -> None:
    handler, requests = _responses(_rate_limited(3600))

    with pytest.raises(RateLimitedError) as caught:
        _connector(handler).search_issues(IssueFilter())

    assert caught.value.retry_after == timedelta(hours=1)
    assert len(requests) == 1
    assert waits == []


def test_a_rate_limit_is_waited_out_only_once(waits: list[float]) -> None:
    handler, requests = _responses(_rate_limited(5), _rate_limited(5))

    with pytest.raises(RateLimitedError):
        _connector(handler).search_issues(IssueFilter())

    assert len(requests) == 2


def test_rate_limit_wait_follows_the_setting(waits: list[float]) -> None:
    handler, requests = _responses(_rate_limited(5))

    with pytest.raises(RateLimitedError):
        _connector(handler, max_rate_limit_wait_seconds=0).search_issues(IssueFilter())

    assert len(requests) == 1


def test_server_errors_are_retried(waits: list[float]) -> None:
    handler, requests = _responses(httpx2.Response(502), httpx2.Response(503), _search_response())

    result = _connector(handler).search_issues(IssueFilter())

    assert result.total_count == 0
    assert len(requests) == 3


def test_server_errors_give_up_after_the_configured_retries(waits: list[float]) -> None:
    handler, requests = _responses(*[httpx2.Response(500)] * 3)

    with pytest.raises(GitHubUnavailableError, match="500"):
        _connector(handler, server_error_retries=2).search_issues(IssueFilter())

    assert len(requests) == 3


def test_a_timeout_is_retried_once(waits: list[float]) -> None:
    handler, requests = _responses(httpx2.ReadTimeout, _search_response())

    result = _connector(handler).search_issues(IssueFilter())

    assert result.total_count == 0
    assert len(requests) == 2
    assert waits == [1]


def test_a_second_timeout_fails(waits: list[float]) -> None:
    handler, requests = _responses(httpx2.ReadTimeout, httpx2.ReadTimeout)

    with pytest.raises(GitHubUnavailableError, match="timed out"):
        _connector(handler).search_issues(IssueFilter())

    assert len(requests) == 2


def test_client_errors_are_not_retried(waits: list[float]) -> None:
    handler, requests = _responses(httpx2.Response(422, json={"message": "Validation Failed"}))

    with pytest.raises(GitHubRequestError):
        _connector(handler).search_issues(IssueFilter())

    assert len(requests) == 1
    assert waits == []
