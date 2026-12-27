"""Configuration loading for tg-mcp.

Values come from real environment variables or from a ``.env`` file next to
the project. Real environment variables win, so an MCP client can override
anything it wants.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"
_ENV_KEYS = {
    "TG_API_ID", "TG_API_HASH", "TG_PHONE", "TG_SESSION", "TG_DOWNLOAD_DIR",
    "TG_UPLOAD_DIR", "TG_ENABLE_WRITES",
}


def load_env_file(path: Path = ENV_FILE) -> None:
    """Load simple KEY=VALUE pairs from ``path`` without overriding os.environ."""
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or key not in _ENV_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    api_id: int | None
    api_hash: str | None
    session_path: Path
    download_dir: Path
    phone: str | None
    enable_writes: bool = False
    upload_dir: Path | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_id and self.api_hash)


def _resolve_path(raw: str | None, default: Path) -> Path:
    if not raw:
        return default
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def get_settings(load_env: bool = True) -> Settings:
    if load_env:
        load_env_file()

    api_id_raw = os.environ.get("TG_API_ID", "").strip()
    try:
        api_id = int(api_id_raw) if api_id_raw else None
    except ValueError:
        api_id = None
    api_hash = os.environ.get("TG_API_HASH", "").strip() or None

    session_path = _resolve_path(
        os.environ.get("TG_SESSION", "").strip() or None,
        PROJECT_ROOT / "data" / "telegram.session",
    )
    if session_path.suffix != ".session":
        session_path = session_path.with_name(session_path.name + ".session")

    download_dir = _resolve_path(
        os.environ.get("TG_DOWNLOAD_DIR", "").strip() or None,
        PROJECT_ROOT / "data" / "downloads",
    )
    phone = os.environ.get("TG_PHONE", "").strip() or None
    enable_writes = os.environ.get("TG_ENABLE_WRITES", "").strip().lower() in {"1", "true", "yes"}
    upload_dir = _resolve_path(
        os.environ.get("TG_UPLOAD_DIR", "").strip() or None,
        PROJECT_ROOT / "data" / "uploads",
    )
    return Settings(
        api_id=api_id,
        api_hash=api_hash,
        session_path=session_path,
        download_dir=download_dir,
        phone=phone,
        enable_writes=enable_writes,
        upload_dir=upload_dir,
    )
