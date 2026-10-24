"""Settings, loaded from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["local", "test", "dev", "staging", "production"] = "local"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://localhost/agentcontrol"
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # --- auth ---------------------------------------------------------------------
    auth_mode: Literal["dev", "firebase"] = "dev"
    allow_dev_auth_in_cloud: bool = False
    dev_auth_secret: str = "dev-only-insecure-secret-change-me-0123456789"
    firebase_project_id: str | None = None
    # pepper for HMAC of SDK keys; in GCP comes from Secret Manager
    key_pepper: str = "dev-only-pepper-change-me"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- pipeline -----------------------------------------------------------------
    event_bus: Literal["direct", "pubsub"] = "direct"
    pubsub_topic: str | None = None  # projects/<p>/topics/agent-events
    analytics_backend: Literal["postgres", "bigquery"] = "postgres"
    gcp_project_id: str | None = None
    bq_dataset: str = "agentcontrol_analytics"
    bq_table: str = "agent_events_v1"
    bq_location: str = "US"
    bq_max_bytes_billed: int = 1_000_000_000  # 1 GB per dashboard query

    # --- limits -------------------------------------------------------------------
    max_request_bytes: int = 1_000_000
    max_events_per_batch: int = 500
    max_attribute_bytes: int = 4096
    max_event_bytes: int = 16_384
    clock_skew_past_s: int = 7 * 24 * 3600
    clock_skew_future_s: int = 300
    max_lookback_days: int = 90
    max_page_size: int = 200
    sdk_rate_limit_per_s: float = 50.0  # requests per key per instance
    sdk_rate_limit_burst: int = 200
    key_cache_ttl_s: float = 10.0
    policy_decision_ttl_s: int = 60
    policy_decision_retention_days: int = 30
    # optional {"gemini-2.5-flash": [in_per_1m, out_per_1m]}
    model_pricing_usd_per_1m: dict[str, tuple[float, float]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _guard(self) -> Settings:
        cloud = self.app_env in ("staging", "production")
        if cloud and self.auth_mode == "dev" and not self.allow_dev_auth_in_cloud:
            raise ValueError("AUTH_MODE=dev is not allowed in staging/production")
        if cloud and ("dev-only" in self.key_pepper or "dev-only" in self.dev_auth_secret and self.auth_mode == "dev"):
            raise ValueError("KEY_PEPPER must be set from Secret Manager outside local/dev")
        if self.event_bus == "pubsub" and not self.pubsub_topic:
            raise ValueError("PUBSUB_TOPIC is required when EVENT_BUS=pubsub")
        if self.analytics_backend == "bigquery" and not self.gcp_project_id:
            raise ValueError("GCP_PROJECT_ID is required when ANALYTICS_BACKEND=bigquery")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
