from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "development"

    database_url: str = "postgresql+asyncpg://skillmatch:skillmatch@localhost:5432/skillmatch"
    redis_url: str = "redis://localhost:6380/0"

    jwt_secret: str = "change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    otp_ttl_seconds: int = 300
    otp_max_per_number_per_hour: int = 5
    otp_max_per_ip_per_minute: int = 3
    otp_length: int = 6

    google_client_id: str = ""

    # Dev-only: when true, OTPs are logged instead of sent via an SMS provider.
    otp_dev_log_only: bool = True

    # P3 — identity verification (US-2.1/2.2)
    face_provider: str = "dev"
    face_embedding_dim: int = 128
    # Cosine DISTANCE below which two embeddings count as the same face
    # (0.10 distance ≈ 0.90 similarity).
    face_match_threshold: float = 0.10
    selfie_retention_days: int = 90

    # P3 — session & device limits (US-2.4)
    max_concurrent_sessions: int = 2
    max_devices_per_30d: int = 3
    session_anomaly_window_min: int = 15

    # P3 — alerts (US-6.3/6.4). Dev-only: when true, notifications are
    # logged instead of sent via real channels (mirror of otp_dev_log_only).
    alerts_dev_log_only: bool = True
    support_contact_email: str = "support@skillmatch.example"

    # Base URL of the frontend app — used to build deep links (e.g. job
    # detail pages) in notification templates (US-6.3 AC2).
    frontend_url: str = "http://localhost:3000"

    # Scheduler (app/scheduler.py) — how often the loop wakes up to check
    # whether any periodic job is due. Individual job intervals (daily,
    # weekly) are hardcoded in the scheduler itself; this is just the poll
    # granularity.
    scheduler_tick_seconds: int = 3600


@lru_cache
def get_settings() -> Settings:
    return Settings()
