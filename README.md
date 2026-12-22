# Boardkeeper

A small, read-only agent that answers questions about a GitHub repository's issues, in Discord or
the terminal.

> "top 10 issues opened last week" → a short summary, with a link to each issue.

**Status: in progress, not usable end to end yet.** The GitHub reader works. The agent (prompt,
search tool and reply checks) is in progress; the runner, CLI and Discord bot are still to come.
See the [roadmap](#roadmap).

## Why

Boards and issue lists stay useful only while someone keeps an eye on them: what's new, what's
stale, what nobody has picked up, what's getting attention. Boardkeeper answers those questions
on demand, and later will post a daily digest so nobody has to remember to look.

## What it will do (v1)

- Answer questions with `/issues <question>` in Discord or `boardkeeper ask "<question>"` in the
  terminal.
- Filter by state, labels, assignee or unassigned, pull requests included or not, when issues were
  opened (today, last 7 days, last 30 days) and up to 5 keywords (matched in titles, descriptions
  and comments); sort by newest, recently updated, comments, reactions or overall activity; return
  1 to 25 issues.
- Reply with 2 to 4 sentences plus a linked list of issues.
- Follow-up questions in the same Discord thread ("which of those has the most comments?").
- Reply "I can only search issues" to anything else, such as "close #5" or another repository.

## How it works

The model is only trusted with the parts that need language. Everything else is code:

- **Read-only.** The agent has one tool, `search_issues`, and a read-only GitHub token it never
  sees. It has no write tool.
- **A fixed form, not a query.** The model fills typed fields (state, labels, sort, ...). Code
  validates them and builds the GitHub search query, so the model can't add search syntax or
  reach another repository.
- **Numbers and links come from code.** Links are built from the search results the tool recorded.
  Every number in the summary must come from those results; if one doesn't, code replaces the
  summary with its own.
- **Issue text is untrusted.** The model sees one-line, shortened titles and no descriptions.
  Replies escape markdown and can't ping anyone in Discord.
- **Measured.** Evals for the agent's behaviour, and tokens, cost and latency logged for every
  run. A small, cheap model by default (Claude Haiku on Amazon Bedrock).

Built with Python 3.12, [Strands Agents](https://strandsagents.com),
[githubkit](https://github.com/yanyongyu/githubkit) and Amazon Bedrock.

## Roadmap

- [x] **M0 Setup**: project, linting, strict typing, tests, CI.
- [x] **M1 GitHub reader**: typed, validated issue search, labels and comments; retries and rate
  limits handled; Boardkeeper's own types instead of GitHub's JSON. One check against a real
  repository is left.
- [ ] **M2 Agent and CLI** (in progress)
  - [x] System prompt, with a snapshot test
  - [x] `search_issues` tool: label checks, a cap of 2 searches, error text written in code
  - [x] Reply building: link and number checks, safe output for the terminal and Discord
  - [ ] Runner: one agent per question, limits, failures turned into clear replies
  - [ ] Tokens, cost and latency logged per run
  - [ ] Conversation history per Discord thread
  - [ ] `boardkeeper ask` command
  - [ ] Tests with a scripted fake model
- [ ] **M3 Discord bot**: `/issues` slash command, deferred replies, friendly errors.
- [ ] **M4 Evals**: 20 to 30 questions with expected filters, out-of-scope questions, link and
  number checks; offline in CI with recorded model responses.
- [ ] **M5 Write-up**: design decisions, eval results, how to self-host.

**Later**

- Daily digest: new issues without a reply, stale and unassigned issues, issues getting attention.
- Proposed changes with human approval and an audit log.
- GitHub Projects, GitHub App authentication, several repositories.
- Deployment on AWS.

## Development

Requires [uv](https://docs.astral.sh/uv/), which installs Python 3.12 if it is missing.

```sh
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

Tests use fakes and mock transports: they never call GitHub or Bedrock and never read `.env`.

Copy `.env.example` to `.env` for local settings (`.env` is gitignored). You need a fine-grained
GitHub token with read-only access to Issues on one repository, and access to a Claude model on
Amazon Bedrock. Settings use the `BOARDKEEPER_GITHUB_` and `BOARDKEEPER_BEDROCK_` prefixes, not
`GITHUB_TOKEN`.

Design decisions are recorded in [docs/decisions](docs/decisions/README.md).

## Credit

Inspired by AutoScout24's
[Nex](https://tech.autoscout24.com/blog/posts/ai-teammates-nex-and-fyn/). This is an independent
learning project. It is not a clone and is not affiliated with AutoScout24.

## License

Not chosen yet ([ADR 14](docs/decisions/README.md)).
