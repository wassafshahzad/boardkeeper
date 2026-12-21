# 15. Use a plain Strands `Agent`, not `strands-harness`

- Status: Accepted
- Date: 2026-12-20

## Context

Boardkeeper's agent answers one question at a time with one read-only tool, `search_issues`, and a
structured final answer. The model must never get a write tool, a token, or a way to reach anything
else. That is one of the things this project is meant to show.

Strands offers two ways to build the agent:

- `strands.Agent` from `strands-agents`, configured by hand.
- `create_harness()` from `strands-harness`, which returns a preconfigured `strands.Agent`.

## Options considered

### `strands-harness` 0.7.0

Read from the installed package. When an option is left out, `create_harness()` turns on:

- built-in tools: `shell`, `read`, `write`, `edit`, `web_fetch`, `web_search`,
  `programmatic_tool_caller` (runs model-written Python) and `subagent`
- long-term memory in `./.agent/memory`, with extra model calls to extract it
- saved sessions in `./.agent/sessions`, and skills from `./.agent/skills`
- the `environment` plugin, which adds the working directory and `AGENTS.md` to every turn
- background tasks and a context manager
- its own prompt contract before ours ("Keep working until the task is fully resolved...")
- Opus 5.5 as the model, which rejects the forced tool call Strands uses for structured output

It sends Bedrock Claude requests through the Anthropic SDK, not `BedrockModel` and Converse. It then
takes the region from boto3 or `AWS_REGION`, not from our settings. With our own `BedrockModel` it
ignores `effort`.

Every default can be turned off, but then it is a plain `Agent` with more dependencies
(`anthropic`, `pydantic-monty`, OpenTelemetry). A new harness version could also add a default
that is on.

### Plain `strands.Agent`

- No tools unless we pass them: `tools=[search.search_issues]` is the whole list.
- Strands 1.68 has what v1 needs: `structured_output_model=` and `limits=` per call,
  `BedrockModel(region_name=..., additional_request_fields=...)`, `BeforeToolCallEvent.cancel_tool`
  for a tool-call cap, and `SnapshotSessionManager` with `LocalFileStorage` or `S3Storage` for
  conversation history.
- We write a little more setup code ourselves.

## Decision

Use a plain `strands.Agent` with a `BedrockModel`. Do not depend on `strands-harness`.

## Consequences

- A test can assert that the agent has exactly one tool, `search_issues`.
- Model settings (`model_id`, `region_name`, `effort`, `max_tokens`) come only from
  `AmazonBedrockModelSettings`.
- Conversation history, if used, is set up by us with `SnapshotSessionManager`.
- Reconsider if Boardkeeper needs several general tools or delegation, and only with each default
  turned off explicitly and tested.
