import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_JWT_SECRET, Settings
from app.core.deps import resolve_client_ip

STRONG_SECRET = "x" * 48


def test_production_refuses_default_jwt_secret():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(env="production", jwt_secret=DEFAULT_JWT_SECRET)


def test_production_refuses_short_jwt_secret():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(env="production", jwt_secret="short-secret")


def test_production_accepts_strong_secret():
    settings = Settings(env="production", jwt_secret=STRONG_SECRET)
    assert settings.is_production
    assert settings.log_dev_codes is False


def test_development_keeps_working_with_defaults(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    settings = Settings(env="development", _env_file=None)
    assert settings.jwt_secret == DEFAULT_JWT_SECRET
    assert settings.log_dev_codes is True


def test_cors_origins_are_configurable():
    settings = Settings(cors_origins="https://app.example.com/, https://admin.example.com")
    assert settings.cors_origin_list == ["https://app.example.com", "https://admin.example.com"]


def test_client_ip_ignores_forwarded_for_without_trusted_proxies():
    assert resolve_client_ip("10.0.0.5", "1.1.1.1", 0) == "10.0.0.5"


def test_client_ip_uses_entry_added_by_trusted_proxy():
    # The client claims 1.1.1.1; our single proxy appended the real address.
    assert resolve_client_ip("10.0.0.5", "1.1.1.1, 203.0.113.7", 1) == "203.0.113.7"


def test_client_ip_with_two_trusted_hops():
    assert resolve_client_ip("10.0.0.5", "1.1.1.1, 203.0.113.7, 10.0.0.9", 2) == "203.0.113.7"


def test_client_ip_falls_back_to_peer_without_header():
    assert resolve_client_ip("10.0.0.5", None, 1) == "10.0.0.5"
    assert resolve_client_ip(None, None, 0) == "unknown"
