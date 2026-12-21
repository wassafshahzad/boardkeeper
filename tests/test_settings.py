import pytest
from pydantic import ValidationError

from boardkeeper.settings import AmazonBedrockModelSettings, GitHubSettings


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


def _set_bedrock_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOARDKEEPER_BEDROCK_MODEL_ID", "test-model-id")
    monkeypatch.setenv("BOARDKEEPER_BEDROCK_REGION_NAME", "eu-central-1")


def test_bedrock_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_bedrock_env(monkeypatch)

    settings = AmazonBedrockModelSettings(_env_file=None)  # type: ignore[call-arg]

    assert settings.model_id == "test-model-id"
    assert settings.region_name == "eu-central-1"
    assert settings.effort == "low"
    assert settings.max_tokens == 2000


def test_bedrock_settings_ignore_unprefixed_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BEDROCK_MODEL_ID", "other-model")
    monkeypatch.setenv("BEDROCK_REGION_NAME", "us-east-1")

    with pytest.raises(ValidationError):
        AmazonBedrockModelSettings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize("effort", ["minimal", "none", "LOW"])
def test_bedrock_settings_reject_unknown_effort(
    monkeypatch: pytest.MonkeyPatch, effort: str
) -> None:
    _set_bedrock_env(monkeypatch)
    monkeypatch.setenv("BOARDKEEPER_BEDROCK_EFFORT", effort)

    with pytest.raises(ValidationError):
        AmazonBedrockModelSettings(_env_file=None)  # type: ignore[call-arg]
