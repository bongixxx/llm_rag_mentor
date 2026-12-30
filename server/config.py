"""Настройки центрального сервера (чтение из переменных окружения)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./data/server.sqlite3")
    )
    storage_dir: Path = field(
        default_factory=lambda: Path(os.getenv("STORAGE_DIR", "./data/server_storage"))
    )
    jwt_secret: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET", "dev-secret-change-me")
    )
    jwt_expire_hours: int = field(
        default_factory=lambda: int(os.getenv("JWT_EXPIRE_HOURS", "168"))
    )
    invite_code: str = field(
        default_factory=lambda: os.getenv("INVITE_CODE", "").strip()
    )
    teacher_invite_code: str = field(
        default_factory=lambda: os.getenv("TEACHER_INVITE_CODE", "").strip()
    )
    default_teacher_user: str = field(
        default_factory=lambda: os.getenv("DEFAULT_TEACHER_USER", "teacher").strip()
    )
    default_teacher_password: str = field(
        default_factory=lambda: os.getenv("DEFAULT_TEACHER_PASSWORD", "teacher123")
    )
    default_teacher_name: str = field(
        default_factory=lambda: os.getenv("DEFAULT_TEACHER_NAME", "Преподаватель").strip()
    )
    max_upload_mb: int = field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "50"))
    )
    cors_origins: str = field(
        default_factory=lambda: os.getenv("CORS_ORIGINS", "*")
    )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        raw = self.cors_origins.strip()
        if not raw or raw == "*":
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]


def load_settings() -> Settings:
    """Создаёт экземпляр Settings из текущих переменных окружения."""
    return Settings()
