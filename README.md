# Boardkeeper

A small agent that keeps a team's board honest before standup.

**Status:** M0 (setup) is in progress. There are no features yet.

The plan is to post a short board-health digest to Mattermost each weekday morning. The numbers
will be computed in code, and the model will only write the text around them. Any change to the
board will need human approval and will be recorded in an audit log.

Inspired by AutoScout24's
[Nex](https://tech.autoscout24.com/blog/posts/ai-teammates-nex-and-fyn/). This is an independent,
single-team learning project. It is not a clone and is not affiliated with AutoScout24.

## Development

Requires [uv](https://docs.astral.sh/uv/), which installs Python 3.12 if it is missing.

```sh
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

Copy `.env.example` to `.env` for local settings. `.env` is gitignored.

Design decisions are tracked in [docs/decisions](docs/decisions/README.md).
