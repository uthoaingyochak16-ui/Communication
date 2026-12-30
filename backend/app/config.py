from urllib.parse import quote_plus
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # No defaults on secrets — this forces every real value (DB password, JWT
    # secret, admin password) to come from the repo-root .env.config file. Never
    # hardcode a real credential here in config.py, since
    # this file IS committed to source control.
    database_url: str = ""
    db_host: str = ""
    db_port: int = 5432
    db_name: str = ""
    db_user: str = ""
    db_password: str = ""
    jwt_secret: str
    initial_admin_email: str
    initial_admin_password: str
    sslcommerz_store_id: str = ""
    sslcommerz_store_password: str = ""
    sslcommerz_is_sandbox: bool = True
    sslcommerz_sandbox_host: str = "https://sandbox.sslcommerz.com"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440  # a login lasts 24 hours
    initial_admin_name: str = "Super Admin"
    cors_origins: str = "http://localhost:5173"
    public_base_url: str = "http://localhost:8000"
    # where the web app (SPA) lives, if not on the same domain as the API —
    # the payment result page links the visitor back here. Empty = public_base_url.
    frontend_base_url: str = ""
    # Split domains (both optional): program / registration links use PUBLIC_LINK_BASE_URL (only the public pages
    # answer there, see frontend/server/app.py); staff links (notifications, password reset) use ADMIN_BASE_URL.
    public_link_base_url: str = ""
    admin_base_url: str = ""
    # big-data knobs
    stats_cache_seconds: int = 300          # dashboard/leaderboard aggregates refresh interval
    db_statement_timeout_ms: int = 30000    # PostgreSQL: no single query may run longer
    db_pool_size: int = 20
    db_max_overflow: int = 30
    upload_dir: str = "uploads"
    # call recordings: private, outside the public /uploads folder
    call_recordings_dir: str = "call_recordings"
    environment: str = "development"
    allowed_hosts: str = "localhost,127.0.0.1"
    password_min_length: int = 10
    login_rate_limit: int = 5
    # wrong passwords for ONE account (from any IP) before it pauses for the window
    login_account_limit: int = 10
    login_rate_window_seconds: int = 300
    register_rate_limit: int = 20
    # public event registrations per visitor IP per 10 minutes
    public_registration_rate_limit: int = 120
    register_rate_window_seconds: int = 3600
    reset_rate_limit: int = 3
    reset_rate_window_seconds: int = 900
    auto_initialize_database: bool = True
    # ── Meta (Messenger + WhatsApp) — see routers/social.py ──
    meta_verify_token: str = ""
    meta_app_secret: str = ""
    meta_graph_version: str = "v21.0"
    messenger_page_token: str = ""
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    # Emergency recovery only: set RESET_ADMIN_PASSWORD_ON_START=true for ONE start to
    # force the initial admin's password back to INITIAL_ADMIN_PASSWORD, then unset it.
    reset_admin_password_on_start: bool = False
    # Only trust X-Forwarded-For for rate-limit/IP logic when the backend is
    # reachable only through a trusted reverse proxy that overwrites the header.
    # Keep this False when clients can reach the backend directly.
    trust_proxy_headers: bool = False
    # auto = shared counters in PostgreSQL (all workers agree), memory on SQLite
    rate_limit_backend: str = "auto"
    # encrypts secret settings in the database (see vault.py); required in production
    vault_master_key: str = ""

    model_config = SettingsConfigDict(
        # This resolves to the REPO ROOT .env.config (…/quantum-communication-v5/.env.config),
        # NOT backend/.env.config — see README.md / backend/README.md for the exact path.
        env_file=Path(__file__).resolve().parents[2] / ".env.config",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def build_container_database_url(self):
        # If a complete DATABASE_URL is already supplied explicitly, preserve it.
        if not self.database_url and self.db_host and self.db_name and self.db_user:
            self.database_url = (
                f"postgresql+psycopg://{quote_plus(self.db_user)}:{quote_plus(self.db_password)}"
                f"@{self.db_host}:{self.db_port}/{quote_plus(self.db_name)}"
            )
        if self.environment.lower() == "production":
            if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://", "postgresql+psycopg2://")):
                raise ValueError("DATABASE_URL must point to PostgreSQL in production")
            insecure_values = {"change_me", "changeme", "secret", "dev-secret",
                               "dev-only-insecure-jwt-secret-change-in-production"}
            if len(self.jwt_secret) < 32 or self.jwt_secret.lower() in insecure_values or "change" in self.jwt_secret.lower():
                raise ValueError("JWT_SECRET must be a random value of at least 32 characters in production")
            if len(self.initial_admin_password) < self.password_min_length:
                raise ValueError("INITIAL_ADMIN_PASSWORD does not satisfy PASSWORD_MIN_LENGTH")
            if not self.public_base_url.startswith("https://"):
                raise ValueError("PUBLIC_BASE_URL must use https:// in production")
            if not self.cors_origin_list or any(not origin.startswith("https://") for origin in self.cors_origin_list):
                raise ValueError("CORS_ORIGINS must contain one or more https:// origins in production")
            if any("localhost" in origin or "127.0.0.1" in origin for origin in self.cors_origin_list):
                raise ValueError("CORS_ORIGINS cannot contain localhost in production")
            if len(self.vault_master_key.strip()) < 32:
                raise ValueError(
                    "VAULT_MASTER_KEY is required in production (at least 32 characters): "
                    "openssl rand -base64 32 — it encrypts the SMTP / SSLCommerz / AI keys stored in the database"
                )
            if self.vault_master_key.strip() == self.jwt_secret.strip():
                raise ValueError("VAULT_MASTER_KEY must be different from JWT_SECRET")
            if self.initial_admin_password.lower() in {"change-me", "changeme", "password123", "admin12345"}:
                raise ValueError("INITIAL_ADMIN_PASSWORD is a known default — choose your own")
        return self

    @field_validator("password_min_length")
    @classmethod
    def validate_password_min_length(cls, value: int) -> int:
        if value < 10:
            raise ValueError("PASSWORD_MIN_LENGTH cannot be less than 10")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def cors_origin_regex(self) -> str:
        if self.environment.lower() == "production":
            return r"(?!)"
        return r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

    @property
    def allowed_host_list(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]


settings = Settings()
