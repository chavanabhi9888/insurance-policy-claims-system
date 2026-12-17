"""Tiny typed helpers for 12-factor configuration."""

import os
from urllib.parse import unquote, urlsplit


def env_str(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in env_str(name, default).split(",") if item.strip()]


def database_config() -> dict:
    url = env_str("DATABASE_URL")
    if url:
        parts = urlsplit(url)
        values = {
            "NAME": parts.path.lstrip("/"),
            "USER": unquote(parts.username or ""),
            "PASSWORD": unquote(parts.password or ""),
            "HOST": parts.hostname or "",
            "PORT": str(parts.port or 5432),
        }
    else:
        values = {
            "NAME": env_str("POSTGRES_DB", "insurance"),
            "USER": env_str("POSTGRES_USER", "insurance"),
            "PASSWORD": env_str("POSTGRES_PASSWORD", "insurance"),
            "HOST": env_str("POSTGRES_HOST", "localhost"),
            "PORT": env_str("POSTGRES_PORT", "5432"),
        }
    return {
        "ENGINE": "django.db.backends.postgresql",
        "CONN_MAX_AGE": env_int("DB_CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
        **values,
    }
