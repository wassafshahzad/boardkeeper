"""IssueFilter tests: validation and the search qualifiers it builds."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from boardkeeper.github.filters import IssueFilter


def test_default_filter_searches_open_issues_only() -> None:
    assert IssueFilter().to_query() == "is:issue is:open"


@pytest.mark.parametrize(
    ("issue_filter", "query"),
    [
        (IssueFilter(state="closed"), "is:issue is:closed"),
        (IssueFilter(state="all"), "is:issue"),
        (IssueFilter(include_pull_requests=True), "is:open"),
        (IssueFilter(state="all", include_pull_requests=True), ""),
        (IssueFilter(unassigned=True), "is:issue is:open no:assignee"),
        (IssueFilter(assignee="octo-cat"), "is:issue is:open assignee:octo-cat"),
        (
            IssueFilter(labels=("bug", "good first issue")),
            'is:issue is:open label:"bug" label:"good first issue"',
        ),
    ],
)
def test_to_query(issue_filter: IssueFilter, query: str) -> None:
    assert issue_filter.to_query() == query


def test_created_after_is_sent_as_a_utc_time() -> None:
    created_after = datetime(2026, 12, 13, tzinfo=UTC)

    query = IssueFilter(created_after=created_after).to_query()

    assert query == "is:issue is:open created:>=2026-12-13T00:00:00Z"


def test_created_after_is_converted_to_utc() -> None:
    # 01:30 at UTC+2 is 23:30 UTC on the day before.
    created_after = datetime(2026, 12, 13, 1, 30, tzinfo=timezone(timedelta(hours=2)))

    issue_filter = IssueFilter(created_after=created_after)

    assert issue_filter.created_after == datetime(2026, 12, 12, 23, 30, tzinfo=UTC)
    assert "created:>=2026-12-12T23:30:00Z" in issue_filter.to_query()


def test_created_after_without_a_time_zone_is_rejected() -> None:
    with pytest.raises(ValidationError, match="time zone"):
        IssueFilter(created_after=datetime(2026, 12, 13))


def test_all_qualifiers_together() -> None:
    issue_filter = IssueFilter(
        state="closed",
        labels=("bug",),
        assignee="octocat",
        created_after=datetime(2026, 12, 1, tzinfo=UTC),
    )

    assert issue_filter.to_query() == (
        'is:issue is:closed label:"bug" assignee:octocat created:>=2026-12-01T00:00:00Z'
    )


@pytest.mark.parametrize("label", ["", "   ", 'say "hi"', "line\nbreak", "carriage\rreturn"])
def test_invalid_labels_are_rejected(label: str) -> None:
    with pytest.raises(ValidationError, match="invalid label"):
        IssueFilter(labels=(label,))


@pytest.mark.parametrize(
    "login",
    [
        "",
        "-octocat",
        "octocat-",
        "octo--cat",
        "octo cat",
        "octo_cat",
        "a" * 40,
        "octocat label:bug",
    ],
)
def test_invalid_logins_are_rejected(login: str) -> None:
    with pytest.raises(ValidationError, match="invalid GitHub login"):
        IssueFilter(assignee=login)


def test_a_39_character_login_is_accepted() -> None:
    assert IssueFilter(assignee="a" * 39).assignee == "a" * 39


def test_assignee_and_unassigned_together_are_rejected() -> None:
    with pytest.raises(ValidationError, match="either assignee or unassigned"):
        IssueFilter(assignee="octocat", unassigned=True)


@pytest.mark.parametrize("limit", [0, 101])
def test_limit_must_be_between_1_and_100(limit: int) -> None:
    with pytest.raises(ValidationError):
        IssueFilter(limit=limit)


def test_unknown_sort_is_rejected() -> None:
    with pytest.raises(ValidationError):
        IssueFilter(sort="stars")  # type: ignore[arg-type]


def test_filter_is_frozen() -> None:
    issue_filter = IssueFilter()

    with pytest.raises(ValidationError):
        issue_filter.limit = 50
