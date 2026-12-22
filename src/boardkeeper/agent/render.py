"""Turn a ``Reply`` into text for the terminal or for Discord.

Titles and the summary are untrusted (titles come from anyone who can open an issue, and the
summary was written by a model that read them), so both renderers remove control characters.
Discord also gets:

- titles inside inline code, so they can't format text, make links or look like mentions
- markdown escaped and ``@`` broken in the summary (the bot must still send with
  ``allowed_mentions`` set to none)
- links in ``<...>``, which stops Discord from adding a preview
- a length limit; lines that don't fit are replaced by "...and N more", counted in code
"""

import re
import unicodedata

from boardkeeper.agent.answer import Reply, ReplyIssue

DISCORD_MAX_LENGTH = 2000
DISCORD_TITLE_LENGTH = 80

_ZERO_WIDTH_SPACE = "\u200b"
# Characters Discord reads as formatting anywhere in a line.
_DISCORD_INLINE = re.compile(r"([\\*_~`|\[\]<>])")
# Formatting only at the start of a line: quote, heading, list, numbered list. Discord drops a
# backslash only before punctuation, so "12." becomes "12\." rather than "\12.".
_DISCORD_LINE_START = re.compile(r"^([>#-])")
_DISCORD_NUMBERED = re.compile(r"^(\d+)\.")


def render_text(reply: Reply) -> str:
    """Plain text for the terminal: the summary, then one issue per line with its link."""
    lines = [_clean(reply.summary)]
    if reply.issues:
        lines.append("")
        for issue in reply.issues:
            lines.append(f"#{issue.number}  {_clean(issue.title)}")
            lines.append(f"    {issue.url}")
    return "\n".join(lines)


def render_discord(reply: Reply, max_length: int = DISCORD_MAX_LENGTH) -> str:
    """A Discord message no longer than ``max_length`` characters."""
    summary = _escape_discord(_clean(reply.summary))
    lines = [summary[:max_length]]
    issue_lines = [_discord_issue_line(issue) for issue in reply.issues]
    for shown, line in enumerate(issue_lines):
        remaining = len(issue_lines) - shown - 1
        more = f"…and {remaining} more" if remaining else ""
        # Keep room for the "...and N more" line in case a later line doesn't fit.
        if _length([*lines, line, more]) > max_length:
            lines.append(f"…and {len(issue_lines) - shown} more")
            break
        lines.append(line)
    text = "\n".join(lines)
    return text if len(text) <= max_length else text[:max_length]


def _discord_issue_line(issue: ReplyIssue) -> str:
    # Inside inline code nothing is formatted or linked. A backtick would end the code span,
    # so it is replaced; an empty span would show the backticks, so it gets a placeholder.
    title = _clean(issue.title).replace("`", "'")
    if len(title) > DISCORD_TITLE_LENGTH:
        title = title[: DISCORD_TITLE_LENGTH - 1].rstrip() + "…"
    return f"- #{issue.number} `{title or '(no title)'}` <{issue.url}>"


def _escape_discord(text: str) -> str:
    text = _DISCORD_INLINE.sub(r"\\\1", text)
    text = _DISCORD_LINE_START.sub(r"\\\1", text)
    text = _DISCORD_NUMBERED.sub(r"\1\\.", text)
    return text.replace("@", "@" + _ZERO_WIDTH_SPACE)


def _clean(text: str) -> str:
    """One line with no control or format characters (terminal escapes, bidi overrides)."""
    kept = "".join(
        " " if char.isspace() else char
        for char in text
        if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf"}
    )
    return " ".join(kept.split())


def _length(lines: list[str]) -> int:
    present = [line for line in lines if line]
    return sum(len(line) for line in present) + len(present) - 1
