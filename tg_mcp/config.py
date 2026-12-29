"""Configuration. Source worktrees stay compatible; installed tools use user data."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_KEYS = {
    "TG_API_ID", "TG_API_HASH", "TG_PHONE", "TG_SESSION", "TG_DOWNLOAD_DIR",
    "TG_UPLOAD_DIR", "TG_ENABLE_WRITES",
}


def source_checkout() -> bool:
    # Wheels/uv tool installs live in site-packages, not the source tree.
    return (PROJECT_ROOT / "pyproject.toml").is_file() and (PROJECT_ROOT / "tg_mcp").is_dir()


def profile_dir() -> Path:
    override = os.environ.get("TG_HOME", "").strip()
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError("TG_HOME must be an absolute path.")
        return path.resolve()
    if source_checkout():
        return PROJECT_ROOT
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "TgMcp"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TgMcp"
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    if not base.is_absolute():
        base = Path.home() / ".local" / "share"
    return base / "tg-mcp"


def env_file() -> Path:
    return profile_dir() / ".env"


def _file_values(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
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
        values.setdefault(key, value)
    return values


def load_env_file(path: Path | None = None) -> None:
    """Compatibility helper. Never override explicitly provided environment values."""
    for key, value in _file_values(path if path is not None else env_file()).items():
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


def _resolve_path(raw: str | None, default: Path, root: Path) -> Path:
    if not raw:
        return default
    path = Path(os.path.expanduser(raw))
    return path if path.is_absolute() else root / path


def get_settings(load_env: bool = True) -> Settings:
    root = profile_dir()
    values = _file_values(root / ".env") if load_env else {}
    values.update(os.environ)
    raw = values.get("TG_API_ID", "").strip()
    try:
        api_id = int(raw) if raw else None
    except ValueError:
        api_id = None
    session = _resolve_path(values.get("TG_SESSION", "").strip(), root / "data" / "telegram.session", root)
    if session.suffix != ".session":
        session = session.with_name(session.name + ".session")
    return Settings(
        api_id=api_id,
        api_hash=values.get("TG_API_HASH", "").strip() or None,
        session_path=session,
        download_dir=_resolve_path(values.get("TG_DOWNLOAD_DIR", "").strip(), root / "data" / "downloads", root),
        phone=values.get("TG_PHONE", "").strip() or None,
        enable_writes=values.get("TG_ENABLE_WRITES", "").strip().lower() in {"1", "true", "yes"},
        upload_dir=_resolve_path(values.get("TG_UPLOAD_DIR", "").strip(), root / "data" / "uploads", root),
    )
