"""Rendering replies for the terminal and Discord."""

from boardkeeper.agent.answer import Reply, ReplyIssue
from boardkeeper.agent.render import DISCORD_MAX_LENGTH, render_discord, render_text


def _issue(number: int, title: str = "Crash on start") -> ReplyIssue:
    return ReplyIssue(number, title, f"https://github.com/o/r/issues/{number}")


REPLY = Reply("Two open bugs.", (_issue(1), _issue(2, "Docs typo")))


def test_text_lists_each_issue_with_its_link() -> None:
    assert render_text(REPLY) == (
        "Two open bugs.\n"
        "\n"
        "#1  Crash on start\n"
        "    https://github.com/o/r/issues/1\n"
        "#2  Docs typo\n"
        "    https://github.com/o/r/issues/2"
    )


def test_text_without_issues_is_only_the_summary() -> None:
    assert render_text(Reply("I can only search issues.")) == "I can only search issues."


def test_text_removes_terminal_escapes_and_bidi_overrides() -> None:
    reply = Reply("ok", (_issue(1, "\x1b[31mred\x1b[0m \u202eevil"),))

    assert "#1  [31mred[0m evil" in render_text(reply)
    assert "\x1b" not in render_text(reply)
    assert "\u202e" not in render_text(reply)


def test_discord_puts_titles_in_code_and_links_without_previews() -> None:
    assert render_discord(REPLY) == (
        "Two open bugs.\n"
        "- #1 `Crash on start` <https://github.com/o/r/issues/1>\n"
        "- #2 `Docs typo` <https://github.com/o/r/issues/2>"
    )


def test_discord_titles_cannot_close_the_code_span() -> None:
    reply = Reply("ok", (_issue(1, "a` @everyone [x](https://evil.example) `b"),))

    line = render_discord(reply).splitlines()[1]

    assert (
        line == "- #1 `a' @everyone [x](https://evil.example) 'b` <https://github.com/o/r/issues/1>"
    )


def test_discord_empty_title_gets_a_placeholder() -> None:
    assert "`(no title)`" in render_discord(Reply("ok", (_issue(1, "\x00"),)))


def test_discord_shortens_titles() -> None:
    line = render_discord(Reply("ok", (_issue(1, "x" * 200),))).splitlines()[1]

    assert line.count("x") == 79
    assert "…`" in line


def test_discord_escapes_markdown_and_breaks_mentions_in_the_summary() -> None:
    reply = Reply("**Bold** _it_ ~~s~~ `c` ||spoiler|| [x](y) <@123> @everyone \\")

    assert render_discord(reply) == (
        "\\*\\*Bold\\*\\* \\_it\\_ \\~\\~s\\~\\~ \\`c\\` \\|\\|spoiler\\|\\| \\[x\\](y) "
        "\\<@\u200b123\\> @\u200beveryone \\\\"
    )


def test_discord_escapes_line_start_formatting() -> None:
    assert render_discord(Reply("# Heading")) == "\\# Heading"
    assert render_discord(Reply("- item")) == "\\- item"
    assert render_discord(Reply("> quote")) == "\\> quote"
    assert render_discord(Reply("12. item")) == "12\\. item"
    assert render_discord(Reply("#12 has 4 comments.")) == "\\#12 has 4 comments."


def test_discord_summary_is_one_line() -> None:
    assert render_discord(Reply("one\n# two\n> three")) == "one # two \\> three"


def test_discord_stays_under_the_length_limit_and_says_how_many_are_left() -> None:
    issues = tuple(_issue(n, "t" * 80) for n in range(1, 26))

    text = render_discord(Reply("s" * 700, issues))

    assert len(text) <= DISCORD_MAX_LENGTH
    shown = sum(1 for line in text.splitlines() if line.startswith("- #"))
    assert 0 < shown < 25
    assert text.splitlines()[-1] == f"…and {25 - shown} more"


def test_discord_all_issues_fit_without_a_more_line() -> None:
    issues = tuple(_issue(n) for n in range(1, 26))

    text = render_discord(Reply("ok", issues))

    assert "more" not in text
    assert len(text.splitlines()) == 26


def test_discord_small_limit_is_respected() -> None:
    assert len(render_discord(REPLY, max_length=20)) <= 20
