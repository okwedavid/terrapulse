"""Central configuration. Every value is environment-driven; no secrets in code."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TERP_", env_file=(".env", "../.env"), extra="ignore")

    # --- runtime ---
    env: Literal["development", "test", "production"] = "development"
    app_name: str = "TerraPulse API"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # --- data source mode ---
    # real: only live providers. demo: only bundled datasets. auto: live with documented demo fallback.
    data_mode: Literal["real", "demo", "auto"] = "auto"
    allow_network: bool = True
    http_timeout_s: float = 45.0
    http_retries: int = 3
    cache_dir: str = "./.cache"
    data_dir: str = "./data"

    # --- database ---
    database_url: str = "sqlite+pysqlite:///./terrapulse_dev.db"
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # --- auth ---
    jwt_secret: str = "dev-only-insecure-change-me-use-32-bytes-min"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 14
    admin_email: str | None = None
    admin_password: str | None = None
    # The single owner account. Set TERP_SUPER_ADMIN_EMAIL / TERP_SUPER_ADMIN_PASSWORD and seed
    # promotes (or creates) that user to super_admin on every boot.
    super_admin_email: str | None = None
    super_admin_password: str | None = None
    require_email_verification: bool = False

    # --- web ---
    # Declared as str (not list[str]) on purpose: pydantic-settings tries json.loads() on
    # complex-typed fields before any validator runs, so a plain "a,b" value raised
    # SettingsError at import time — the app could not start at all. Parsed in _split_csv.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    allowed_hosts: str = "*"
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_minute: int = 10
    max_upload_mb: int = 8

    # --- storage ---
    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: str = "./.storage"
    s3_bucket: str | None = None
    s3_endpoint: str | None = None

    # --- cache / queue ---
    redis_url: str | None = None
    notification_provider: Literal["console", "smtp", "none"] = "console"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "alerts@terrapulse.local"

    # --- llm / rag ---
    llm_provider: Literal["extractive", "openai", "ollama"] = "extractive"
    llm_api_key: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str | None = None
    embedding_provider: Literal["hashing", "openai"] = "hashing"
    embedding_dim: int = 256

    # --- ml artifacts ---
    # Resolved against the repository root so the API behaves identically whether it is
    # launched from /backend (uvicorn), from the repo root (make), or from a container.
    model_dir: str = ""
    artifacts_dir: str = ""
    onnx_inference: bool = True

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_csv(cls, v):
        """Accept either JSON (["a","b"]) or a plain comma-separated list (a,b)."""
        if isinstance(v, list | tuple):
            return ",".join(str(x) for x in v)
        if isinstance(v, str):
            text = v.strip()
            if text.startswith("["):
                try:
                    import json

                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        return ",".join(str(x) for x in parsed)
                except json.JSONDecodeError:
                    pass
            return ",".join(s.strip() for s in text.split(",") if s.strip())
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [s for s in self.cors_origins.split(",") if s]

    @property
    def allowed_host_list(self) -> list[str]:
        return [s for s in self.allowed_hosts.split(",") if s]

    @property
    def repo_root(self):
        from pathlib import Path

        # backend/app/config.py -> backend -> repo root
        return Path(__file__).resolve().parents[2]

    @property
    def resolved_model_dir(self):
        from pathlib import Path

        return Path(self.model_dir) if self.model_dir else self.repo_root / "artifacts" / "models"

    @property
    def resolved_artifacts_dir(self):
        from pathlib import Path

        return Path(self.artifacts_dir) if self.artifacts_dir else self.repo_root / "artifacts"

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    def validate_production(self) -> list[str]:
        """Return a list of unsafe-production findings (empty == OK)."""
        problems = []
        if self.is_production:
            if self.jwt_secret.startswith("dev-only"):
                problems.append("TERP_JWT_SECRET is the insecure development default")
            if len(self.jwt_secret) < 32:
                problems.append("TERP_JWT_SECRET must be >= 32 characters")
            if "*" in self.allowed_host_list:
                problems.append("TERP_ALLOWED_HOSTS must not be '*' in production")
            if any("localhost" in o for o in self.cors_origin_list):
                problems.append("TERP_CORS_ORIGINS still contains localhost")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
