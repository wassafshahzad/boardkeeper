"""Boardkeeper's own issue and comment types.

The GitHub reader converts githubkit's models into these types, so the rest of Boardkeeper never
depends on GitHub's JSON or on githubkit. Titles, bodies and comments are written by anyone who
can open an issue: treat them as untrusted.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class Issue(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int
    title: str
    body: str | None
    state: str
    labels: tuple[str, ...]
    assignees: tuple[str, ...]
    author: str | None
    author_is_bot: bool
    is_pull_request: bool
    comment_count: int
    reaction_count: int
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    url: str


class Comment(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    body: str | None
    author: str | None
    author_is_bot: bool
    author_association: str | None
    created_at: datetime
    updated_at: datetime
    url: str


class IssueSearchResult(BaseModel):
    """One page of search results. ``total_count`` counts every match, not only ``issues``."""

    model_config = ConfigDict(frozen=True)

    total_count: int
    incomplete: bool
    issues: tuple[Issue, ...]


class Labels(BaseModel):
    """The repository's label names. ``truncated`` is true if more exist than were read."""

    model_config = ConfigDict(frozen=True)

    names: tuple[str, ...]
    truncated: bool


class Comments(BaseModel):
    """An issue's comments, oldest first. ``truncated`` is true if more exist than were read."""

    model_config = ConfigDict(frozen=True)

    items: tuple[Comment, ...]
    truncated: bool
