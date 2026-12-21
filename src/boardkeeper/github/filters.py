"""Issue filters. Built by our code, never by the model.

A filter doesn't fetch anything; ``GitHubConnector.search_issues`` takes one and adds the
``repo:`` qualifier itself.
"""

import re
from datetime import UTC, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SearchSort = Literal["created", "updated", "comments", "reactions", "interactions"]
_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")

_WORD = re.compile(r"^[^\W_](?:[\w.'-]*[^\W_])?$")
_OPERATORS = frozenset({"AND", "OR", "NOT"})
MAX_TEXT_WORDS = 5
MAX_TEXT_LENGTH = 100


class IssueFilter(BaseModel):
    """Which issues to return, as a GitHub search query. Issues must have all ``labels``."""

    model_config = ConfigDict(frozen=True)

    state: Literal["open", "closed", "all"] = "open"
    labels: tuple[str, ...] = ()
    assignee: str | None = None
    unassigned: bool = False
    include_pull_requests: bool = False
    created_after: datetime | None = None
    # Keywords matched against the title, body and comments (GitHub's keyword search).
    text: str | None = None
    sort: SearchSort = "created"  # always highest or newest first
    limit: int = Field(default=10, ge=1, le=100)

    @field_validator("labels")
    @classmethod
    def _check_labels(cls, labels: tuple[str, ...]) -> tuple[str, ...]:
        for label in labels:
            if not label.strip() or any(c in label for c in '"\n\r'):
                raise ValueError(f"invalid label: {label!r}")
        return labels

    @field_validator("assignee")
    @classmethod
    def _check_assignee(cls, assignee: str | None) -> str | None:
        if assignee is not None and not _LOGIN.match(assignee):
            raise ValueError(f"invalid GitHub login: {assignee!r}")
        return assignee

    @field_validator("created_after")
    @classmethod
    def _check_created_after(cls, created_after: datetime | None) -> datetime | None:
        if created_after is None:
            return None
        if created_after.tzinfo is None or created_after.utcoffset() is None:
            raise ValueError("created_after needs a time zone (use UTC)")
        return created_after.astimezone(UTC)

    @field_validator("text")
    @classmethod
    def _check_text(cls, text: str | None) -> str | None:
        if text is None:
            return None
        words = text.split()
        if not words:
            return None
        if len(words) > MAX_TEXT_WORDS or len(text) > MAX_TEXT_LENGTH:
            raise ValueError(
                f"text: at most {MAX_TEXT_WORDS} words and {MAX_TEXT_LENGTH} characters"
            )
        for word in words:
            if word in _OPERATORS or not _WORD.match(word):
                raise ValueError(f"text: only plain words are allowed, not {word!r}")
        return " ".join(words)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.assignee is not None and self.unassigned:
            raise ValueError("use either assignee or unassigned, not both")
        return self

    def to_query(self) -> str:
        """The search qualifiers, without ``repo:`` (the connector adds it)."""
        parts: list[str] = []
        if not self.include_pull_requests:
            parts.append("is:issue")
        if self.state != "all":
            parts.append(f"is:{self.state}")
        parts.extend(f'label:"{label}"' for label in self.labels)
        if self.unassigned:
            parts.append("no:assignee")
        elif self.assignee is not None:
            parts.append(f"assignee:{self.assignee}")
        if self.created_after is not None:
            parts.append(f"created:>={self.created_after:%Y-%m-%dT%H:%M:%SZ}")
        if self.text is not None:
            parts.append(self.text)
        return " ".join(parts)
