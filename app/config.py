from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Tiny .env loader (no extra dependency). Real env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Settings:
    bot_token: str
    admin_id: int = 0
    database_url: str = "postgresql://dating:dating@localhost:5432/dating"
    log_dir: Path = field(default_factory=lambda: BASE_DIR / "logs")
    log_level: str = "INFO"
    heartbeat_file: Path = Path("/tmp/bot_heartbeat")
    heartbeat_interval: int = 30
    default_lang: str = "ru"
    auto_ban_reports: int = 3


def load_settings(env_file: bool = True) -> Settings:
    if env_file:
        _load_dotenv(BASE_DIR / ".env")
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        u = os.getenv("POSTGRES_USER", "dating")
        p = os.getenv("POSTGRES_PASSWORD", "dating")
        h = os.getenv("POSTGRES_HOST", "localhost")
        port = os.getenv("POSTGRES_PORT", "5432")
        d = os.getenv("POSTGRES_DB", "dating")
        db_url = f"postgresql://{u}:{p}@{h}:{port}/{d}"
    return Settings(
        bot_token=os.getenv("BOT_TOKEN", ""),
        admin_id=int(os.getenv("ADMIN_ID", "0") or 0),
        database_url=db_url,
        log_dir=Path(os.getenv("LOG_DIR", str(BASE_DIR / "logs"))),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        heartbeat_file=Path(os.getenv("HEARTBEAT_FILE", "/tmp/bot_heartbeat")),
        heartbeat_interval=int(os.getenv("HEARTBEAT_INTERVAL", "30")),
        default_lang=os.getenv("DEFAULT_LANG", "ru"),
        auto_ban_reports=int(os.getenv("AUTO_BAN_REPORTS", "3")),
    )
