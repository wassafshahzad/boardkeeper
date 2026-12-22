"""The model's final answer and the reply code builds from it.

The model writes only the summary text and picks issue numbers. Everything else the user sees is
built here from the searches the tool recorded:

- Links come from the recorded results, never from the model. A number the tool didn't return
  gets no link.
- Every number in the summary must come from the recorded results (or be 7 or 30, the date
  ranges). Any other number, an ``#issue`` the tool didn't return, or anything that looks like a
  link, and the summary is replaced by one written in code.

Rendering for the terminal or Discord is in ``render.py``.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from boardkeeper.agent.tools import MAX_LIMIT, SearchRecord, short_title
from boardkeeper.github.model import Issue

MAX_SUMMARY_LENGTH = 800

CANNOT_ANSWER = "I can only search issues."
COULD_NOT_ANSWER = "I couldn't answer that."

# The prompt allows these for "last 7 days" and "last 30 days".
_DATE_RANGE_NUMBERS = frozenset({7, 30})
_GITHUB_URL = "https://github.com/"

# "1,234" is one number; "12,13" is two.
_DIGITS = re.compile(r"\d{1,3}(?:,\d{3})+(?!\d)|\d+")
_ISSUE_REFERENCE = re.compile(r"#(\d+)")
# Spelled-out numbers are checked too. "one" is left out: it is mostly a pronoun ("the one with
# the most comments").
_NUMBER_WORDS = {
    word: value
    for value, word in enumerate(
        "zero _ two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
    if word != "_"
} | {
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
    "thousand": 1000,
    "dozen": 12,
}
_WORD = re.compile(r"[a-z]+")
_LINK = re.compile(r"://|\bwww\.|discord\.gg/|discord(?:app)?\.com/invite", re.IGNORECASE)


class IssueAnswer(BaseModel):
    """The model's final answer. Code checks it and builds the reply; the model never writes
    links or the issue list itself."""

    model_config = ConfigDict(extra="forbid")

    can_answer: bool = Field(
        description="True if you searched and are answering; false for questions you can't answer."
    )
    summary: str = Field(
        default="",
        max_length=MAX_SUMMARY_LENGTH,
        description="2 to 4 plain sentences about the results. No links, URLs, markdown or "
        "@mentions.",
    )
    issue_numbers: list[int] = Field(
        default_factory=list,
        max_length=MAX_LIMIT,
        description="The issues the summary talks about, in the order of the results.",
    )


@dataclass(frozen=True)
class ReplyIssue:
    number: int
    title: str
    url: str


@dataclass(frozen=True)
class Reply:
    """What the user gets, before rendering.

    ``used_fallback`` is true when the model's summary was replaced by one written in code;
    ``problems`` says why (for logs and evals, never shown to the user).
    """

    summary: str
    issues: tuple[ReplyIssue, ...] = ()
    used_fallback: bool = False
    problems: tuple[str, ...] = ()


def build_reply(answer: IssueAnswer, searches: Sequence[SearchRecord]) -> Reply:
    """The reply for a finished run: the model's answer checked against the recorded searches."""
    if not answer.can_answer:
        return Reply(CANNOT_ANSWER)
    if not searches:
        # The model says it can answer but never searched: nothing it wrote can be checked.
        return Reply(COULD_NOT_ANSWER, used_fallback=True, problems=("answered without searching",))

    issues = _issues_by_number(searches)
    problems = summary_problems(answer.summary, searches)
    unknown = [number for number in answer.issue_numbers if number not in issues]
    if unknown:
        problems.append(f"issue_numbers not returned by the tool: {unknown}")

    if problems:
        fallback = fallback_reply(searches)
        return Reply(
            fallback.summary, fallback.issues, used_fallback=True, problems=tuple(problems)
        )

    chosen = _unique(
        [number for number in answer.issue_numbers if number in issues]
        + [int(n) for n in _ISSUE_REFERENCE.findall(answer.summary)]
    )
    if not chosen:
        chosen = [issue.number for issue in searches[-1].result.issues]
    return Reply(_one_line(answer.summary), _reply_issues(issues[number] for number in chosen))


def fallback_reply(searches: Sequence[SearchRecord]) -> Reply:
    """A reply written entirely in code from the last search, for when the model's summary can't
    be used (or there is none)."""
    if not searches:
        return Reply(COULD_NOT_ANSWER, used_fallback=True)
    result = searches[-1].result
    returned = len(result.issues)
    if returned == 0:
        summary = "No issues matched."
    elif result.total_count > returned:
        summary = f"Showing {returned} of {result.total_count} matching issues."
    else:
        summary = f"Found {returned} matching issue{'s' if returned != 1 else ''}."
    return Reply(summary, _reply_issues(result.issues), used_fallback=True)


def summary_problems(summary: str, searches: Sequence[SearchRecord]) -> list[str]:
    """Why ``summary`` can't be shown, or an empty list if it can."""
    problems: list[str] = []
    if not summary.strip():
        problems.append("empty summary")
    if _LINK.search(summary):
        problems.append("summary contains a link")
    issues = _issues_by_number(searches)
    references = _unique(int(n) for n in _ISSUE_REFERENCE.findall(summary))
    unknown_references = [number for number in references if number not in issues]
    if unknown_references:
        problems.append(f"summary refers to issues the tool didn't return: {unknown_references}")
    allowed = allowed_numbers(searches)
    not_allowed = _unique(number for number in numbers_in(summary) if number not in allowed)
    if not_allowed:
        problems.append(f"summary has numbers not in the results: {not_allowed}")
    return problems


def allowed_numbers(searches: Iterable[SearchRecord]) -> set[int]:
    """Numbers the summary may contain: counts and issue numbers from the results, the limit,
    digits that are part of a label or keyword, and the date-range numbers."""
    allowed = set(_DATE_RANGE_NUMBERS)
    for record in searches:
        result, issue_filter = record.result, record.issue_filter
        allowed |= {result.total_count, len(result.issues), issue_filter.limit}
        allowed.update(_digits_in([*issue_filter.labels, issue_filter.text or ""]))
        for issue in result.issues:
            allowed |= {issue.number, issue.comment_count, issue.reaction_count}
            allowed.update(_digits_in(issue.labels))
    return allowed


def numbers_in(text: str) -> list[int]:
    """Every number in ``text``: digits (``1,234`` counts as one) and spelled-out numbers."""
    numbers = [int(match.replace(",", "")) for match in _DIGITS.findall(text)]
    numbers += [_NUMBER_WORDS[w] for w in _WORD.findall(text.lower()) if w in _NUMBER_WORDS]
    return numbers


def _digits_in(texts: Iterable[str]) -> list[int]:
    return [int(match.replace(",", "")) for text in texts for match in _DIGITS.findall(text)]


def _issues_by_number(searches: Iterable[SearchRecord]) -> dict[int, Issue]:
    issues: dict[int, Issue] = {}
    for record in searches:
        for issue in record.result.issues:
            issues.setdefault(issue.number, issue)
    return issues


def _reply_issues(issues: Iterable[Issue]) -> tuple[ReplyIssue, ...]:
    # The URL comes from GitHub's response; anything that isn't a github.com link is dropped.
    return tuple(
        ReplyIssue(issue.number, short_title(issue.title), issue.url)
        for issue in issues
        if issue.url.startswith(_GITHUB_URL)
    )[:MAX_LIMIT]


def _unique(numbers: Iterable[int]) -> list[int]:
    return list(dict.fromkeys(numbers))


def _one_line(text: str) -> str:
    return " ".join(text.split())
