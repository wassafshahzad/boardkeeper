from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Effort levels Claude accepts (output_config.effort). There is no "minimal" for Claude.
type Effort = Literal["low", "medium", "high", "xhigh", "max"]


class GitHubSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BOARDKEEPER_GITHUB_", env_file=".env", extra="ignore"
    )
    token: SecretStr
    owner: str
    repository: str

    timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    max_rate_limit_wait_seconds: float = Field(default=10.0, ge=0, le=300)
    server_error_retries: int = Field(default=2, ge=0, le=5)
    comments_per_page: int = Field(default=100, ge=1, le=100)
    max_comment_pages: int = Field(default=5, ge=1, le=20)
    max_label_pages: int = Field(default=5, ge=1, le=20)


class AmazonBedrockModelSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BOARDKEEPER_BEDROCK_", env_file=".env", extra="ignore"
    )
    # Model or inference profile ID from the Bedrock console.
    model_id: str
    # Passed to BedrockModel(region_name=...), so AWS_REGION is not needed for Bedrock.
    region_name: str
    effort: Effort = "low"
    max_tokens: int = Field(default=2000, ge=256, le=8000)
