"""Settings, read from environment variables, a .env file, and the saved token file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REGIONS = {
    "us": "https://api.plaud.ai",
    "eu": "https://api-euc1.plaud.ai",
    "apse1": "https://api-apse1.plaud.ai",
}

TOKEN_FILE = Path(os.path.expanduser("~/.config/plaud-dashboard/token"))


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


def save_token(token: str, region: str | None = None) -> None:
    """Persist the token (and optionally the region) with owner-only permissions."""
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    token = token.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    content = token if not region else f"{token}\n{region}"
    TOKEN_FILE.write_text(content)
    TOKEN_FILE.chmod(0o600)


def clear_token() -> None:
    TOKEN_FILE.unlink(missing_ok=True)


def _read_token_file() -> tuple[str | None, str | None]:
    if not TOKEN_FILE.is_file():
        return None, None
    lines = TOKEN_FILE.read_text().splitlines()
    token = lines[0].strip() if lines else None
    region = lines[1].strip() if len(lines) > 1 else None
    return token or None, region or None


@dataclass
class Settings:
    connector: str
    token: str | None
    region: str
    api_base: str
    data_dir: Path

    @property
    def is_demo(self) -> bool:
        return self.connector == "demo"


def load_settings() -> Settings:
    _load_dotenv()
    file_token, file_region = _read_token_file()
    token = os.environ.get("PLAUD_TOKEN") or file_token
    if token and token.lower().startswith("bearer "):
        token = token[7:].strip()
    region = (os.environ.get("PLAUD_REGION") or file_region or "us").lower()
    api_base = os.environ.get("PLAUD_API_BASE") or REGIONS.get(region, REGIONS["us"])
    connector = (os.environ.get("PLAUD_CONNECTOR") or ("web" if token else "demo")).lower()
    data_dir = Path(os.environ.get("PLAUD_DATA_DIR", "./data")).expanduser()
    return Settings(
        connector=connector,
        token=token,
        region=region,
        api_base=api_base.rstrip("/"),
        data_dir=data_dir,
    )
