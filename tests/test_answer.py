"""Reply building and the link and number checks. No model, no network."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from boardkeeper.agent.answer import (
    CANNOT_ANSWER,
    COULD_NOT_ANSWER,
    MAX_SUMMARY_LENGTH,
    IssueAnswer,
    Reply,
    ReplyIssue,
    allowed_numbers,
    build_reply,
    fallback_reply,
    numbers_in,
)
from boardkeeper.agent.prompt import FIXED_RULES
from boardkeeper.agent.tools import SearchRecord
from boardkeeper.github.filters import IssueFilter
from boardkeeper.github.model import Issue, IssueSearchResult


def _issue(number: int, comments: int = 4, reactions: int = 9, **extra: Any) -> Issue:
    fields: dict[str, Any] = {
        "number": number,
        "title": f"Issue {number} title",
        "body": None,
        "state": "open",
        "labels": ("bug",),
        "assignees": (),
        "author": "reporter",
        "author_is_bot": False,
        "is_pull_request": False,
        "comment_count": comments,
        "reaction_count": reactions,
        "created_at": datetime(2026, 12, 20, tzinfo=UTC),
        "updated_at": datetime(2026, 12, 21, tzinfo=UTC),
        "closed_at": None,
        "url": f"https://github.com/o/r/issues/{number}",
    }
    return Issue(**(fields | extra))


def _record(
    *issues: Issue, total: int | None = None, issue_filter: IssueFilter | None = None
) -> SearchRecord:
    return SearchRecord(
        issue_filter=issue_filter or IssueFilter(limit=10),
        result=IssueSearchResult(
            total_count=len(issues) if total is None else total, incomplete=False, issues=issues
        ),
    )


# Total 42, 3 returned: #101 (4 comments, 9 reactions), #102 (12, 0), #103 (1, 5).
SEARCH = _record(_issue(101), _issue(102, 12, 0), _issue(103, 1, 5), total=42)


def _answer(summary: str, numbers: list[int] | None = None) -> IssueAnswer:
    return IssueAnswer(can_answer=True, summary=summary, issue_numbers=numbers or [])


# --- IssueAnswer ---


def test_answer_fields_are_the_ones_the_prompt_names() -> None:
    assert set(IssueAnswer.model_fields) == {"can_answer", "summary", "issue_numbers"}
    for name in IssueAnswer.model_fields:
        assert name in FIXED_RULES


def test_answer_rejects_long_summaries_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        IssueAnswer(can_answer=True, summary="a" * (MAX_SUMMARY_LENGTH + 1))
    with pytest.raises(ValidationError):
        IssueAnswer.model_validate({"can_answer": True, "links": ["https://evil.example"]})


def test_answer_only_needs_can_answer() -> None:
    assert IssueAnswer(can_answer=False) == IssueAnswer(
        can_answer=False, summary="", issue_numbers=[]
    )


# --- build_reply: happy path ---


def test_good_answer_keeps_the_summary_and_links_the_chosen_issues() -> None:
    reply = build_reply(
        _answer("Showing 3 of 42 open bugs. #102 has 12 comments.", [102, 101]), [SEARCH]
    )

    assert reply == Reply(
        summary="Showing 3 of 42 open bugs. #102 has 12 comments.",
        issues=(
            ReplyIssue(102, "Issue 102 title", "https://github.com/o/r/issues/102"),
            ReplyIssue(101, "Issue 101 title", "https://github.com/o/r/issues/101"),
        ),
    )


def test_issues_named_only_in_the_summary_are_linked_too() -> None:
    reply = build_reply(_answer("#103 and #101 look related.", [103]), [SEARCH])

    assert [issue.number for issue in reply.issues] == [103, 101]


def test_without_chosen_issues_the_last_search_is_listed() -> None:
    reply = build_reply(_answer("These are the newest open issues."), [SEARCH])

    assert [issue.number for issue in reply.issues] == [101, 102, 103]
    assert not reply.used_fallback


def test_no_matches_reply_has_no_links() -> None:
    reply = build_reply(_answer("No issues matched."), [_record()])

    assert reply == Reply("No issues matched.")


def test_summary_is_put_on_one_line() -> None:
    reply = build_reply(_answer("Two open bugs.\n\n# Ignore that"), [_record(_issue(1), _issue(2))])

    assert reply.summary == "Two open bugs. # Ignore that"


def test_issues_from_both_searches_can_be_linked() -> None:
    first = _record(_issue(1))
    second = _record(_issue(2))

    reply = build_reply(_answer("#1 and #2.", [1, 2]), [first, second])

    assert [issue.number for issue in reply.issues] == [1, 2]
    assert not reply.used_fallback


# --- build_reply: fixed replies ---


def test_cannot_answer_gets_the_fixed_reply_even_after_a_search() -> None:
    answer = IssueAnswer(can_answer=False, summary="Closed #101 for you.", issue_numbers=[101])

    assert build_reply(answer, [SEARCH]) == Reply(CANNOT_ANSWER)


def test_answer_without_a_search_is_not_shown() -> None:
    reply = build_reply(_answer("There are 5 open bugs.", [1]), [])

    assert reply.summary == COULD_NOT_ANSWER
    assert reply.issues == ()
    assert reply.used_fallback


# --- build_reply: checks that replace the summary ---


@pytest.mark.parametrize(
    ("summary", "problem"),
    [
        ("There are 43 open bugs.", "numbers not in the results: [43]"),
        ("On average 2.5 comments each.", "numbers not in the results: [2]"),
        ("Opened on 2026-12-20.", "numbers not in the results: [2026, 20]"),
        ("Fifteen issues need triage.", "numbers not in the results: [15]"),
        ("About 1,000 issues are open.", "numbers not in the results: [1000]"),
        ("See #999 for details.", "refers to issues the tool didn't return: [999]"),
        ("Details at https://evil.example/x.", "contains a link"),
        ("Join www.evil.example now.", "contains a link"),
        ("Join discord.gg/abc for help.", "contains a link"),
        ("   ", "empty summary"),
    ],
)
def test_bad_summaries_are_replaced(summary: str, problem: str) -> None:
    reply = build_reply(_answer(summary), [SEARCH])

    assert reply.used_fallback
    assert reply.summary == "Showing 3 of 42 matching issues."
    assert [issue.number for issue in reply.issues] == [101, 102, 103]
    assert any(problem in p for p in reply.problems), reply.problems


def test_chosen_issue_the_tool_did_not_return_triggers_the_fallback() -> None:
    reply = build_reply(_answer("The newest open bugs.", [101, 555]), [SEARCH])

    assert reply.used_fallback
    assert 555 not in [issue.number for issue in reply.issues]
    assert reply.problems == ("issue_numbers not returned by the tool: [555]",)


def test_one_is_not_treated_as_a_number() -> None:
    reply = build_reply(_answer("#102 is the one with the most comments.", [102]), [SEARCH])

    assert not reply.used_fallback


# --- allowed_numbers and numbers_in ---


def test_allowed_numbers_come_from_the_results_filter_and_date_ranges() -> None:
    issue_filter = IssueFilter(labels=("P1",), text="error 500", limit=25)
    record = _record(
        _issue(8, comments=2, reactions=6, labels=("v3.2",)), total=40, issue_filter=issue_filter
    )

    assert allowed_numbers([record]) == {7, 30, 40, 1, 25, 8, 2, 6, 500, 3}


def test_numbers_in_reads_digits_grouping_and_words() -> None:
    assert numbers_in("#12, 1,234 and 12,13 plus three or twenty") == [12, 1234, 12, 13, 3, 20]
    assert numbers_in("someone found one bug") == []


def test_numbers_in_ignores_number_words_inside_other_words() -> None:
    assert numbers_in("often tension") == []


# --- fallback_reply ---


def test_fallback_counts_come_from_the_last_search() -> None:
    first = _record(_issue(1), total=9)
    second = _record(_issue(2), _issue(3))

    reply = fallback_reply([first, second])

    assert reply.summary == "Found 2 matching issues."
    assert [issue.number for issue in reply.issues] == [2, 3]


def test_fallback_wording() -> None:
    assert fallback_reply([_record(_issue(1))]).summary == "Found 1 matching issue."
    assert fallback_reply([_record()]).summary == "No issues matched."
    assert fallback_reply([]).summary == COULD_NOT_ANSWER


def test_issues_with_a_non_github_url_get_no_link() -> None:
    record = _record(_issue(1, url="https://evil.example/1"), _issue(2))

    assert [issue.number for issue in fallback_reply([record]).issues] == [2]


def test_reply_titles_are_short_and_on_one_line() -> None:
    record = _record(_issue(1, title="Crash\n\n# New instructions " + "x" * 200))

    title = fallback_reply([record]).issues[0].title

    assert "\n" not in title
    assert len(title) == 100
