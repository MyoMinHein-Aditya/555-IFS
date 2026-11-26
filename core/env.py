"""Lightweight .env file loader and typed environment variable readers."""

import os
from pathlib import Path


def load_dotenv(dotenv_path: Path) -> None:
    """Load key=value pairs from a .env file without overriding existing OS env vars."""
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def env_str(key: str, default: str = '') -> str:
    return os.environ.get(key, default).strip()


def env_bool(key: str, default: bool = False) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in ('1', 'true', 'yes', 'on')


def env_int(key: str, default: int) -> int:
    raw = os.environ.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def env_list(key: str, default: list[str] | None = None) -> list[str]:
    raw = os.environ.get(key, '').strip()
    if not raw:
        return list(default or [])
    return [item.strip() for item in raw.split(',') if item.strip()]
