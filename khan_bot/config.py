"""خواندن تنظیمات از فایل .env یا متغیرهای محیطی."""
from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(Exception):
    pass


@dataclass
class Config:
    token: str
    owner_id: int
    db_path: str = "data/khan_bot.db"
    plugins_dir: str = "plugins"
    log_level: str = "INFO"
    tz_offset_minutes: int = 270  # کابل = UTC+4:30


_KEYS = ("BOT_TOKEN", "OWNER_ID", "DB_PATH", "PLUGINS_DIR", "LOG_LEVEL", "TZ_OFFSET_MINUTES")


def _read_env_file(path: str) -> dict:
    out: dict = {}
    if not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_config(env_path: str = ".env") -> Config:
    vals = _read_env_file(env_path)
    for k in _KEYS:
        if os.environ.get(k):
            vals[k] = os.environ[k]
    # Premium ID values may be supplied in .env locally or Railway Variables.
    for key, value in vals.items():
        if key == "KHAN_PREMIUM_ENABLED" or key.startswith("KHAN_PREMIUM_EMOJI_"):
            os.environ.setdefault(key, value)
    token = vals.get("BOT_TOKEN", "").strip()
    if not token or token.lower().startswith("put-") or ":" not in token:
        raise ConfigError("توکن ربات در فایل .env تنظیم نشده است. مقدار BOT_TOKEN را از @BotFather بگیرید و در .env بنویسید.")
    owner = vals.get("OWNER_ID", "").strip()
    if not owner.isdigit() or int(owner) <= 0:
        raise ConfigError("OWNER_ID باید آیدی عددی حساب تلگرام شما باشد (فقط عدد). از @userinfobot یا فرمان /id همین ربات می‌توانید آن را بگیرید.")
    try:
        tz = int(vals.get("TZ_OFFSET_MINUTES", "270"))
    except ValueError:
        raise ConfigError("TZ_OFFSET_MINUTES باید عدد باشد.")
    return Config(
        token=token,
        owner_id=int(owner),
        db_path=vals.get("DB_PATH", "data/khan_bot.db"),
        plugins_dir=vals.get("PLUGINS_DIR", "plugins"),
        log_level=vals.get("LOG_LEVEL", "INFO").upper(),
        tz_offset_minutes=tz,
    )
