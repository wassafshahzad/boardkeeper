"""GitHubConnector tests. A mock transport answers every request, so nothing reaches GitHub."""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from boardkeeper.github.errors import (
    GitHubAuthError,
    GitHubRequestError,
    IssueNotFoundError,
)
from boardkeeper.github.filters import IssueFilter
from boardkeeper.github.main import GitHubConnector, build_client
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

    comments = _connector(handler, per_page=2, max_comment_pages=1).get_comments(1)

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
