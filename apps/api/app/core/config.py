import logging
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("config")

# Placeholder shipped as the default; a real deployment must override it.
DEFAULT_JWT_SECRET = "change-me-in-env"
MIN_PRODUCTION_JWT_SECRET_LENGTH = 32
PRODUCTION_ENVS = frozenset({"production", "prod"})
DEVELOPMENT_ENVS = frozenset({"development", "dev", "local", "test"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "development"

    database_url: str = "postgresql+asyncpg://skillmatch:skillmatch@localhost:5432/skillmatch"
    redis_url: str = "redis://localhost:6380/0"

    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    otp_ttl_seconds: int = 300
    otp_max_per_number_per_hour: int = 5
    otp_max_per_ip_per_minute: int = 3
    otp_length: int = 6
    # Wrong guesses allowed against one issued OTP before it is invalidated.
    otp_max_verify_attempts: int = 5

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

    # Browser origins allowed by CORS (comma-separated).
    cors_origins: str = "http://localhost:3000"

    # Number of reverse proxies in front of the API that append to
    # X-Forwarded-For. 0 (default) = ignore the header and use the socket
    # address, so clients can't pick their own IP for rate limits / session
    # anomaly checks. Set to 1 behind a single nginx/load balancer, etc.
    trusted_proxy_hops: int = 0

    @property
    def is_production(self) -> bool:
        return self.env.strip().lower() in PRODUCTION_ENVS

    @property
    def is_development(self) -> bool:
        return self.env.strip().lower() in DEVELOPMENT_ENVS

    @property
    def log_dev_codes(self) -> bool:
        """Whether one-time codes may be written to the log (local dev only)."""
        return self.otp_dev_log_only and self.is_development

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _refuse_insecure_production_config(self) -> "Settings":
        if not self.is_production:
            return self
        if (
            self.jwt_secret == DEFAULT_JWT_SECRET
            or len(self.jwt_secret) < MIN_PRODUCTION_JWT_SECRET_LENGTH
        ):
            raise ValueError(
                "JWT_SECRET must be set to a random value of at least "
                f"{MIN_PRODUCTION_JWT_SECRET_LENGTH} characters when ENV=production."
            )
        if self.trusted_proxy_hops < 0:
            raise ValueError("TRUSTED_PROXY_HOPS cannot be negative.")
        if self.otp_dev_log_only:
            logger.warning(
                "OTP_DEV_LOG_ONLY=true in production: OTPs are NOT delivered and are "
                "never logged outside ENV=development. Configure an SMS provider."
            )
        if self.face_provider == "dev":
            logger.warning("FACE_PROVIDER=dev in production: face verification is simulated.")
        if self.alerts_dev_log_only:
            logger.warning("ALERTS_DEV_LOG_ONLY=true in production: alerts are not delivered.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
