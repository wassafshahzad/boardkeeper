import pytest

from boardkeeper.settings import GitHubSettings


def test_settings_use_boardkeeper_names_not_github_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "token-for-another-tool")
    monkeypatch.setenv("BOARDKEEPER_GITHUB_TOKEN", "boardkeeper-token")
    monkeypatch.setenv("BOARDKEEPER_GITHUB_OWNER", "octocat")
    monkeypatch.setenv("BOARDKEEPER_GITHUB_REPOSITORY", "hello-world")

    # _env_file=None: tests must never read the real .env, which holds a token.
    settings = GitHubSettings(_env_file=None)  # type: ignore[call-arg]

    assert settings.token.get_secret_value() == "boardkeeper-token"
    assert settings.owner == "octocat"
    assert settings.repository == "hello-world"


def test_token_is_hidden_when_settings_are_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOARDKEEPER_GITHUB_TOKEN", "boardkeeper-token")
    monkeypatch.setenv("BOARDKEEPER_GITHUB_OWNER", "octocat")
    monkeypatch.setenv("BOARDKEEPER_GITHUB_REPOSITORY", "hello-world")

    settings = GitHubSettings(_env_file=None)  # type: ignore[call-arg]

    assert "boardkeeper-token" not in repr(settings)
    assert "boardkeeper-token" not in str(settings)
