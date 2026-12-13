"""Application settings, loaded from environment variables / .env."""
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./crisisnet.db"
    ack_ttl_hours: int = 24
    future_skew_ms: int = 5 * 60 * 1000
    max_batch: int = 500
    # Comma-separated origins allowed to call the API from another host ("" = same-origin only)
    cors_origins: str = ""
    # Folder with the static dashboard; empty = auto (repo-root/dashboard)
    dashboard_dir: str = ""

    # --- Phase 4 ---
    # Server signing key for ACKs. Set SERVER_KEY_SEED in production so the key
    # survives redeploys; otherwise a key file is generated on first start.
    server_key_seed: str = ""
    server_key_path: str = "server_key.pem"
    # Reports closer than this (metres) and within this time window merge into one incident
    incident_radius_m: float = 150.0
    incident_window_ms: int = 2 * 3600 * 1000
    # Enables /api/v1/demo/* (scenario player + reset). Off unless asked for; operators only.
    demo_mode: bool = False

    # --- Operator login ---
    # Password of the first `admin` account, created on the first start when no accounts exist
    # (later changes happen in the dashboard). Empty = a random one is generated and logged.
    operator_password: str = ""
    # Secret that signs login tokens. Empty = derived from the server key (stable across restarts).
    auth_secret: str = ""
    token_ttl_hours: int = 12

    # --- Encryption of SOS location + note (phones encrypt to this key) ---
    server_enc_key_path: str = "server_enc_key.pem"

    # --- SMS fallback ---
    # Shared secret in the SMS webhook URL (/api/v1/sms/inbound?key=...). Empty = SMS endpoint disabled.
    sms_webhook_key: str = ""

    @field_validator("database_url")
    @classmethod
    def _normalise_pg(cls, v: str) -> str:
        """Hosting providers hand out postgres:// URLs; SQLAlchemy needs a driver name."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
