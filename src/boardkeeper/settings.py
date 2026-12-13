from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class GitHubSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BOARDKEEPER_GITHUB_", env_file=".env", extra="ignore"
    )
    token: SecretStr
    owner: str
    repository: str

    # Per request, in seconds.
    timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    # Wait for a rate limit only if it lifts within this many seconds; otherwise fail fast.
    max_rate_limit_wait_seconds: float = Field(default=10.0, ge=0, le=300)
    server_error_retries: int = Field(default=2, ge=0, le=5)
    # GitHub returns at most 100 items per page.
    per_page: int = Field(default=100, ge=1, le=100)
    max_comment_pages: int = Field(default=5, ge=1, le=20)
