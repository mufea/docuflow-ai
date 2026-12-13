from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from docuflow.dsn import normalize_database_url
from docuflow.security.hosts import origin_variants

DEV_SECRET_VALUES = {"dev-only-change-me-use-32-plus-chars!!"}
_LOCAL_TURNSTILE_HOSTS = {"localhost", "127.0.0.1", "::1"}
_WEAK_SECRET_VALUES = DEV_SECRET_VALUES | {
    "changemechangemechangemechangeme",
    "passwordpasswordpasswordpassword",
    "secretsecretsecretsecretsecretse",
}
_REDIS_SCHEMES = {"redis", "rediss"}


class ProductionConfigError(RuntimeError):
    """Raised when production settings are unsafe to start the API."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("Production configuration is incomplete.")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    env: Literal["development", "test", "production"] = Field(default="development", alias="DOCUFLOW_ENV")
    secret_key: SecretStr = Field(
        default=SecretStr("dev-only-change-me-use-32-plus-chars!!"),
        alias="DOCUFLOW_SECRET_KEY",
    )
    api_host: str = Field(default="127.0.0.1", alias="DOCUFLOW_API_HOST")
    api_port: int = Field(default=43124, alias="DOCUFLOW_API_PORT")
    public_api_url: str = Field(default="http://127.0.0.1:43124", alias="DOCUFLOW_PUBLIC_API_URL")
    public_web_url: str = Field(default="http://127.0.0.1:43123", alias="DOCUFLOW_PUBLIC_WEB_URL")
    cors_origins: str = Field(
        default="http://127.0.0.1:43123,http://localhost:43123",
        alias="DOCUFLOW_CORS_ORIGINS",
    )
    trusted_hosts: str = Field(default="127.0.0.1,localhost", alias="DOCUFLOW_TRUSTED_HOSTS")

    database_url: str = Field(
        default="sqlite+pysqlite:///./data/docuflow.db",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", alias="REDIS_URL")
    job_broker: Literal["inline", "rq"] = Field(default="inline", alias="JOB_BROKER")
    rq_queue_name: str = Field(default="docuflow", alias="RQ_QUEUE_NAME")
    worker_timeout_seconds: int = Field(default=300, alias="WORKER_TIMEOUT_SECONDS")
    worker_concurrency: int = Field(default=2, alias="WORKER_CONCURRENCY")

    storage_backend: Literal["filesystem", "s3"] = Field(default="filesystem", alias="STORAGE_BACKEND")
    storage_local_path: str = Field(default="./data/storage", alias="STORAGE_LOCAL_PATH")
    s3_endpoint_url: str | None = Field(default=None, alias="S3_ENDPOINT_URL")
    s3_region: str = Field(default="auto", alias="S3_REGION")
    s3_bucket: str = Field(default="docuflow-documents", alias="S3_BUCKET")
    s3_access_key_id: SecretStr | None = Field(default=None, alias="S3_ACCESS_KEY_ID")
    s3_secret_access_key: SecretStr | None = Field(default=None, alias="S3_SECRET_ACCESS_KEY")
    s3_force_path_style: bool = Field(default=True, alias="S3_FORCE_PATH_STYLE")
    s3_signed_url_expires_seconds: int = Field(default=600, alias="S3_SIGNED_URL_EXPIRES_SECONDS")

    max_upload_bytes: int = Field(default=50 * 1024 * 1024, alias="MAX_UPLOAD_BYTES")
    max_pages: int = Field(default=400, alias="MAX_PAGES")
    max_images_per_job: int = Field(default=40, alias="MAX_IMAGES_PER_JOB")
    file_retention_hours: int = Field(default=24, alias="FILE_RETENTION_HOURS")
    result_retention_hours: int = Field(default=48, alias="RESULT_RETENTION_HOURS")
    job_stale_minutes: int = Field(default=90, alias="JOB_STALE_MINUTES")
    job_heartbeat_seconds: float = Field(default=60, alias="JOB_HEARTBEAT_SECONDS")
    cleanup_interval_seconds: int = Field(default=900, alias="CLEANUP_INTERVAL_SECONDS")
    cleanup_lease_minutes: int = Field(default=5, alias="CLEANUP_LEASE_MINUTES")
    storage_delete_max_attempts: int = Field(default=8, alias="STORAGE_DELETE_MAX_ATTEMPTS")
    storage_delete_lease_minutes: int = Field(default=5, alias="STORAGE_DELETE_LEASE_MINUTES")
    temp_dir: str | None = Field(default=None, alias="TEMP_DIR")

    session_cookie_name: str = Field(default="df_session", alias="SESSION_COOKIE_NAME")
    csrf_cookie_name: str = Field(default="df_csrf", alias="CSRF_COOKIE_NAME")
    session_ttl_seconds: int = Field(default=14 * 24 * 3600, alias="SESSION_TTL_SECONDS")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    cookie_samesite: Literal["lax", "strict", "none"] = Field(default="lax", alias="COOKIE_SAMESITE")

    email_backend: Literal["console", "smtp", "resend"] = Field(default="console", alias="EMAIL_BACKEND")
    smtp_host: str | None = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str | None = Field(default=None, alias="SMTP_USERNAME")
    smtp_password: SecretStr | None = Field(default=None, alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="DocuFlow AI <no-reply@localhost>", alias="SMTP_FROM")
    resend_api_key: SecretStr | None = Field(default=None, alias="RESEND_API_KEY")
    resend_from: str | None = Field(default=None, alias="RESEND_FROM")
    resend_api_url: str = Field(default="https://api.resend.com", alias="RESEND_API_URL")
    resend_timeout_seconds: float = Field(default=15, gt=0, le=60, alias="RESEND_TIMEOUT_SECONDS")
    email_token_ttl_seconds: int = Field(default=3600, alias="EMAIL_TOKEN_TTL_SECONDS")

    default_plan: str = Field(default="free", alias="DEFAULT_PLAN")
    allow_negative_credits: bool = Field(default=False, alias="ALLOW_NEGATIVE_CREDITS")

    ai_provider: Literal["mock", "openai_compatible"] = Field(default="mock", alias="AI_PROVIDER")
    ai_api_key: SecretStr | None = Field(default=None, alias="AI_API_KEY")
    ai_base_url: str | None = Field(default=None, alias="AI_BASE_URL")
    ai_model: str = Field(default="mock-docuflow", alias="AI_MODEL")
    ai_timeout_seconds: int = Field(default=30, alias="AI_TIMEOUT_SECONDS")
    ai_max_input_chars: int = Field(default=120_000, alias="AI_MAX_INPUT_CHARS")
    ocr_enabled: bool = Field(default=True, alias="OCR_ENABLED")
    ocr_timeout_seconds: int = Field(default=120, ge=1, le=3600, alias="OCR_TIMEOUT_SECONDS")

    stripe_secret_key: SecretStr | None = Field(default=None, alias="STRIPE_SECRET_KEY")
    stripe_webhook_secret: SecretStr | None = Field(default=None, alias="STRIPE_WEBHOOK_SECRET")
    stripe_price_pro: str | None = Field(default=None, alias="STRIPE_PRICE_PRO")
    stripe_price_business: str | None = Field(default=None, alias="STRIPE_PRICE_BUSINESS")
    midtrans_server_key: SecretStr | None = Field(default=None, alias="MIDTRANS_SERVER_KEY")
    midtrans_client_key: str | None = Field(default=None, alias="MIDTRANS_CLIENT_KEY")
    midtrans_is_production: bool = Field(default=False, alias="MIDTRANS_IS_PRODUCTION")
    paypal_client_id: str | None = Field(default=None, alias="PAYPAL_CLIENT_ID")
    paypal_client_secret: SecretStr | None = Field(default=None, alias="PAYPAL_CLIENT_SECRET")
    paypal_mode: Literal["sandbox", "live"] = Field(default="sandbox", alias="PAYPAL_MODE")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_json: bool = Field(default=False, alias="LOG_JSON")

    turnstile_secret: SecretStr | None = Field(default=None, alias="TURNSTILE_SECRET")
    turnstile_hostnames: str = Field(default="", alias="TURNSTILE_HOSTNAMES")

    @field_validator("secret_key")
    @classmethod
    def _secret_not_empty(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 16:
            raise ValueError("DOCUFLOW_SECRET_KEY must be at least 16 characters.")
        return value

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @model_validator(mode="after")
    def _reject_negative_credits(self) -> Settings:
        if self.allow_negative_credits:
            raise ValueError("ALLOW_NEGATIVE_CREDITS=true is not permitted.")
        return self

    @model_validator(mode="after")
    def _fill_render_public_api_url(self) -> Settings:
        render_url = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
        if render_url and (
            self.public_api_url.startswith("http://127.0.0.1") or self.public_api_url.startswith("http://localhost")
        ):
            self.public_api_url = render_url
        if self.env == "production":
            self.cookie_secure = True
            if os.environ.get("LOG_JSON") is None:
                self.log_json = True
        return self

    def production_readiness_errors(self) -> list[str]:
        """Critical production configuration problems. Empty outside production."""
        if not self.is_production:
            return []
        errors: list[str] = []
        secret = self.secret_key.get_secret_value()
        if self._secret_is_weak(secret):
            errors.append("DOCUFLOW_SECRET_KEY must be a unique value of at least 32 characters.")
        if self.database_url.startswith("sqlite"):
            errors.append("DATABASE_URL must be PostgreSQL in production. Render disks are ephemeral.")
        if self.storage_backend != "s3":
            errors.append("STORAGE_BACKEND must be s3 in production. Render disks are ephemeral.")
        elif not self.reveal_secret(self.s3_access_key_id) or not self.reveal_secret(self.s3_secret_access_key):
            errors.append("S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required when STORAGE_BACKEND=s3.")
        elif not self.s3_bucket.strip():
            errors.append("S3_BUCKET is required when STORAGE_BACKEND=s3.")
        if self.job_broker == "rq":
            redis = self.redis_url.strip()
            if not redis:
                errors.append("REDIS_URL is required when JOB_BROKER=rq.")
            else:
                parsed = urlparse(redis)
                if parsed.scheme not in _REDIS_SCHEMES or not parsed.hostname:
                    errors.append("REDIS_URL must be a redis:// or rediss:// URL when JOB_BROKER=rq.")
        if self.email_backend == "resend":
            if not self.reveal_secret(self.resend_api_key):
                errors.append("RESEND_API_KEY is required when EMAIL_BACKEND=resend.")
            if not self.resend_from or not self.resend_from.strip():
                errors.append("RESEND_FROM is required when EMAIL_BACKEND=resend.")
            resend_url = urlparse(self.resend_api_url)
            if resend_url.scheme != "https" or not resend_url.hostname:
                errors.append("RESEND_API_URL must be a valid https:// URL.")
        return errors

    def production_readiness_warnings(self) -> list[str]:
        """Optional production gaps. These must not block startup."""
        if not self.is_production:
            return []
        warnings: list[str] = []
        if self.ai_provider == "mock":
            warnings.append("AI_PROVIDER is mock; live analysis is disabled.")
        if self.email_backend == "console":
            warnings.append("EMAIL_BACKEND is console; outbound email is not sent.")
        if not self.reveal_secret(self.turnstile_secret):
            warnings.append("TURNSTILE_SECRET is unset; login and register captcha checks are skipped.")
        return warnings

    def turnstile_hostname_allowlist(self) -> set[str]:
        hosts: set[str] = set()
        for raw in (*self.turnstile_hostnames.split(","), self.public_web_url):
            host = _hostname_from_value(raw)
            if host:
                hosts.add(host)
        if self.is_production:
            return {host for host in hosts if host not in _LOCAL_TURNSTILE_HOSTS}
        hosts.update(_LOCAL_TURNSTILE_HOSTS)
        return hosts

    @staticmethod
    def _secret_is_weak(secret: str) -> bool:
        if len(secret) < 32:
            return True
        if secret in _WEAK_SECRET_VALUES or secret.lower() in _WEAK_SECRET_VALUES:
            return True
        return len(set(secret)) == 1

    @property
    def cors_origin_list(self) -> list[str]:
        origins: list[str] = []
        seen: set[str] = set()
        for raw in (*self.cors_origins.split(","), self.public_web_url):
            for item in origin_variants(raw):
                if item not in seen:
                    seen.add(item)
                    origins.append(item)
        return origins

    @property
    def cors_origin_regex(self) -> str | None:
        if self.env == "production":
            return r"https://([A-Za-z0-9-]+\.)*onrender\.com"
        return None

    @property
    def trusted_host_list(self) -> list[str]:
        hosts: list[str] = []
        for item in self.trusted_hosts.split(","):
            value = item.strip()
            if value:
                hosts.append(value)
        candidates = [
            self.public_api_url,
            self.public_web_url,
            os.environ.get("RENDER_EXTERNAL_URL", ""),
            *self.cors_origin_list,
        ]
        for raw in candidates:
            host = urlparse(raw).hostname if raw else None
            if host:
                hosts.append(host)
        render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
        if render_host:
            hosts.append(render_host)
        on_render = bool(os.environ.get("RENDER")) or any(host.endswith(".onrender.com") for host in hosts)
        if self.env == "production" or on_render:
            hosts.append(".onrender.com")
        unique: list[str] = []
        seen: set[str] = set()
        for host in hosts:
            if host not in seen:
                seen.add(host)
                unique.append(host)
        return unique

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    def reveal_secret(self, value: SecretStr | None) -> str | None:
        if value is None:
            return None
        return value.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    get_settings.cache_clear()


def _hostname_from_value(raw: str) -> str | None:
    value = raw.strip()
    if not value:
        return None
    if "://" not in value:
        value = f"https://{value}"
    host = urlparse(value).hostname
    if not host:
        return None
    return host.lower()
