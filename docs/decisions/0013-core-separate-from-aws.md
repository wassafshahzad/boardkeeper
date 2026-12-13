# 13. Keep the core separate from where Boardkeeper runs

- Status: Accepted
- Date: 2026-12-04

## Context

AWS is the first place Boardkeeper runs, but other maintainers must be able to run it without AWS:
from the command line, on their own computer or in GitHub Actions. If digest logic depends on
Lambda, Secrets Manager or DynamoDB, it would be hard to separate later. The command line and
Lambda must also produce the same digest from the same data.

## Options considered

| Option | Pros | Cons |
|---|---|---|
| **One package with separate sections** | Simple, with one version to release; sections can be checked in CI | Everyone installs every dependency |
| Separate packages in one repo | Users install only what they need | More releases and setup to manage; too early |
| Separate repos | Fully separate | Hard to keep in sync; little benefit at this size |

## Decision

Use one Python package. The core is Boardkeeper's main API. The command line and the AWS Lambda
handler only set up the services they need and call functions defined in the core, such as
`run_digest()`. They contain no digest logic.

| Section | Contains | Must not contain |
|---|---|---|
| `core/` | Data types (`Issue`, `Snapshot`, `Metrics`, `Digest`, `RunRecord`), interfaces, metric and ranking rules, read-only agent tools, agent instructions, the number check and `run_digest()` | GitHub's JSON, Discord, AWS, choosing the AI provider, files or environment variables |
| `github/` | GitHub reader using githubkit; converts GitHub data to core types | Metric rules |
| `discord/` | Posting to Discord | Metric rules |
| `providers/` | Builds the Strands model from settings: Bedrock, Ollama, and optionally LiteLLM | Digest logic |
| `local/` | Local run history (SQLite or in memory) and secrets from environment variables | AWS code |
| `config.py` | Settings model and YAML loading | Secret values |
| `cli.py` | `boardkeeper digest` | Digest logic |
| `aws/` | Lambda handler, Secrets Manager, DynamoDB `runs` and CloudWatch | Digest logic |

Terraform lives in `infra/`, outside the Python package.

### Interfaces

The core defines these interfaces. Each place Boardkeeper runs passes in its own versions.

| Interface | Local version | AWS version |
|---|---|---|
| `IssueReader` | GitHub | GitHub |
| `Publisher` | Print, or post to Discord | Post to Discord |
| `RunStore` | SQLite or in memory | DynamoDB `runs` |
| `SecretSource` | Environment variables or `.env` | Secrets Manager |

The core also receives a ready-to-use Strands model and the current time. It never chooses the AI
provider or reads the system clock. `IssueWriter` is added in M4.

### How a digest runs

1. `IssueReader` fetches the repository's issues into a snapshot.
2. Code calculates the metrics.
3. The agent uses read-only tools that return data from the snapshot and metrics. The tools don't
   call GitHub, and the model never sees a token.
4. The agent writes the digest text.
5. Code checks every number, posts the digest and saves the run record.

## Consequences

- An import check in CI fails if `boardkeeper.core` imports `boardkeeper.aws`, `boto3` or
  `botocore`. #32 requires this check, but it can be added as soon as `core/` exists.
  [import-linter][import-linter] supports this and can be configured in `pyproject.toml`.
- Installing Strands also installs `boto3`, so the check stops the core importing AWS code but does
  not reduce what users install.
- Bedrock is an AI provider choice, not AWS deployment code. Command line users can choose it too.
- Because services and the model are passed in, tests use fakes and recorded model responses. CI
  never calls a real model and has no AWS, AI provider or GitHub credentials. Real models run only
  in live evals (#26) and real digest runs.
- The Lambda package must be measured in #31. Lambda allows [250 MB unzipped, but only 50 MB zipped
  for direct uploads][lambda-limits], so uploads may need S3 or a container image.
- If the sections stay separate, they can be split into separate packages later.

Reconsider this decision if the import rules become hard to keep, or if users need smaller installs.

[import-linter]: https://import-linter.readthedocs.io/en/stable/contract_types/forbidden/
[lambda-limits]: https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html
