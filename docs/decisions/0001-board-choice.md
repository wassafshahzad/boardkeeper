# 1. Start with GitHub Issues, then add Projects

- Status: Accepted
- Date: 2026-11-30

This replaces an earlier draft, never committed, that chose organization-owned GitHub Projects.

## Context

Boardkeeper started as a board tool for one team. It is now intended to be an open source tool that
helps maintainers keep track of their projects. It should be easy to try with tools they already
use.

The first versions only read from GitHub and post a digest to Discord. Changes to GitHub come later
and always need approval. `digest` must never be able to make changes; only `apply` may do that.
Code and AWS IAM can control who has a token, but not what the token can do. The token's own
permissions therefore matter.

On public repositories, anyone can write issue text, so it must be treated as untrusted.

## Options considered

### GitHub Issues

- Maintainers don't need to set up a project board. The assumption is that many possible users
  already track work in Issues. This still needs to be checked with maintainers.
- [Fine-grained tokens][pat] have separate read and write levels for Issues. They work with
  repositories owned by personal accounts or organizations, and can be limited to chosen
  repositories.
- Issues don't have a project's Status or iteration fields, so metrics can't depend on them.

### GitHub Projects

- Adds planning details such as status and iterations, but not every project uses it. How many
  possible users do has not been checked.
- Fine-grained tokens have separate read and write levels for organization Projects, but
  [can't access projects owned by a personal account][pat].
- Classic tokens have [`read:project`][classic], but reading issues in private repositories needs
  `repo`, which also allows writes.

### Jira Cloud Free

- Closest to Nex, the project that inspired Boardkeeper.
- [API tokens can have scopes][jira-token], including separate scopes for reading and writing Jira
  work. The read-only setup was not tested.
- [Permissions can't be customized on the Free plan][jira-free]. On sites that have always been on
  Free, everyone with Jira access is an admin, so token scopes would be the main protection.
- Open source projects that don't already use Jira would have to adopt it.

## Decision

Work in this order:

1. **GitHub Issues first.** M0 to M4 only use Issues, starting with one repository.
2. **GitHub Projects later.** Projects support is not part of M0 to M4.

Jira and other issue trackers are not planned. Being easy for open source maintainers to try matters
more than being close to Nex, and Issues need less setup than Projects.

Start with fine-grained tokens, limited to one repository where possible:

| Component | Access to GitHub |
|---|---|
| `digest` | Read-only access to Issues |
| `apply` (later) | Write access to Issues, using a separate token that `digest` can never read |

GitHub Apps will be considered before other people use the write feature. If they are used,
`digest` and `apply` need separate apps. An app's [tokens expire after one hour][app-token], but
anyone with its private key can request all of the permissions the app was given. `digest` must
never have the private key for an app that can write.

## Consequences

- Boardkeeper should work with repositories owned by personal accounts, without an organization. #2
  must confirm this with a read-only token and a private repository. All fine-grained tokens
  [can read public repositories][pat], so a public one would not prove the Issues permission works.
- A separate test on a test repository must show that the read-only token can't add a label or
  comment. It must not be part of the #2 script, which never writes.
- GitHub's [issue list][issues] can include pull requests, and `since` uses the last-updated time.
  Boardkeeper must leave out pull requests and use the creation date to find today's new issues.
- The first metrics cover new, top 10, stale, unlabelled and unassigned issues. Decisions are still
  needed on what counts as "top", "today" and "stale".
- [Write access to Issues][pat-perms] covers more than labels. For example, it also allows
  comments. No label-only permission was found in the docs checked, so `apply` must limit its
  actions in code. Its token still needs the same protection as any other write token.
- Fine-grained tokens work with one owner at a time. They [can't be used to contribute][pat] to
  repositories where the token's owner is only an outside or repository collaborator. Some
  maintainers may need a GitHub App or another option before they can use approved changes.
- The docs checked don't describe conditional updates or idempotency keys for issue changes.
  `apply` must check the issue again before making a change, but someone could still edit it
  between the check and the change. #17 must cover this gap and retries.
- GitHub code will sit behind small interfaces, with reading and writing kept separate. Only the
  read side is needed at first. Adding Projects later will still affect permissions, setup and
  metrics.

Reconsider this decision if the read-only test fails, if Issues can't provide the data needed for
a useful digest, or if maintainers say Issues are not where they need help.

[pat]: https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens
[pat-perms]: https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens
[app-token]: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app
[classic]: https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps
[issues]: https://docs.github.com/en/rest/issues/issues
[jira-token]: https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/
[jira-free]: https://support.atlassian.com/jira-cloud-administration/docs/what-is-the-free-jira-cloud-plan/
