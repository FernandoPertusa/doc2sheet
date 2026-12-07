"""Runtime settings from the environment. Nothing here is ever logged (the URLs carry passwords)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    data_dir: Path
    max_upload_bytes: int = 20 * 1024 * 1024


def sqlalchemy_url(url: str) -> str:
    """Coolify hands out `postgres://` URLs; SQLAlchemy wants a dialect + driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def from_env() -> Settings:
    data_dir = Path(os.environ.get("DOC2SHEET_DATA_DIR", "data"))
    return Settings(
        database_url=sqlalchemy_url(
            os.environ.get("DOC2SHEET_DATABASE_URL", f"sqlite:///{data_dir.resolve()}/doc2sheet.db")
        ),
        redis_url=os.environ.get("DOC2SHEET_REDIS_URL", "redis://localhost:6379/0"),
        data_dir=data_dir,
    )
