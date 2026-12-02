"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)


def _is_placeholder(value: str) -> bool:
    cleaned = value.strip().lower()
    return (
        not cleaned
        or cleaned.startswith("your-")
        or cleaned.startswith("replace-")
        or cleaned.startswith("demo-")
        or "example" in cleaned
    )


def _parse_origins(raw: str) -> List[str]:
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return [o for o in origins if o != "*"] or [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5001",
        "http://localhost:5001",
    ]


@dataclass(frozen=True)
class Settings:
    """Typed runtime configuration with safe defaults."""

    app_name: str = "AI Cloud Waste Optimizer"
    app_version: str = "1.0.0"
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "production").strip() or "production")
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "5001")))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "data")).resolve())
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "").strip())
    jwt_secret: str = field(
        default_factory=lambda: (
            os.getenv("JWT_SECRET", "").strip()
            if not _is_placeholder(os.getenv("JWT_SECRET", ""))
            else _EPHEMERAL_DEV_SECRET
        )
    )
    jwt_ttl_seconds: int = field(default_factory=lambda: int(os.getenv("JWT_TTL_SECONDS", "3600")))
    rate_limit_per_min: int = field(default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MIN", "120")))
    cors_origins: List[str] = field(
        default_factory=lambda: _parse_origins(
            os.getenv("CORS_ORIGINS", "http://127.0.0.1:5001,http://localhost:5001")
        )
    )
    gemini_api_key: str = field(
        default_factory=lambda: (
            "" if _is_placeholder(os.getenv("GEMINI_API_KEY", "")) else os.getenv("GEMINI_API_KEY", "").strip()
        )
    )
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip())
    azure_subscription_id: str = field(
        default_factory=lambda: (
            ""
            if _is_placeholder(os.getenv("AZURE_SUBSCRIPTION_ID", ""))
            else os.getenv("AZURE_SUBSCRIPTION_ID", "").strip()
        )
    )
    azure_tenant_id: str = field(
        default_factory=lambda: (
            "" if _is_placeholder(os.getenv("AZURE_TENANT_ID", "")) else os.getenv("AZURE_TENANT_ID", "").strip()
        )
    )
    azure_client_id: str = field(
        default_factory=lambda: (
            "" if _is_placeholder(os.getenv("AZURE_CLIENT_ID", "")) else os.getenv("AZURE_CLIENT_ID", "").strip()
        )
    )
    azure_client_secret: str = field(
        default_factory=lambda: (
            ""
            if _is_placeholder(os.getenv("AZURE_CLIENT_SECRET", ""))
            else os.getenv("AZURE_CLIENT_SECRET", "").strip()
        )
    )
    azure_resource_group: str = field(
        default_factory=lambda: os.getenv("AZURE_RESOURCE_GROUP", "rg-cloudwaste-prod").strip() or "rg-cloudwaste-prod"
    )
    default_demo_role: str = "operator"

    @property
    def sqlite_path(self) -> Path:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self.data_dir / "finops.db"


def get_settings() -> Settings:
    """Create a fresh Settings snapshot reflecting current environment."""
    return Settings()
