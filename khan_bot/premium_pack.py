"""Set a single Telegram custom-emoji pack for all built-in bot UI categories.

Only the bot's configured OWNER_ID can change it. Stored in the pre-existing
settings table, so no database migration or environment variables are needed.
"""
from __future__ import annotations

import json
import re
import time
from urllib.parse import urlparse

from .premium_emoji import CATEGORIES, set_runtime_pack

PACK_SCOPE = "global"
PACK_SETTING_KEY = "premium_emoji_pack_v1"
_PACK_NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_]{0,63}\Z")


def parse_pack_name(value: str) -> str:
    """Accept t.me/addemoji/name or name; refuse non-emoji links."""
    value = str(value or "").strip().strip("<>\"' ")
    if not value:
        raise ValueError("لینک پک ایموجی را بفرست.")
    if value.lower().startswith(("t.me/", "www.t.me/", "telegram.me/", "www.telegram.me/")):
        value = "https://" + value
    if "://" in value:
        url = urlparse(value)
        if url.scheme not in {"https", "http"} or url.hostname not in {
            "t.me", "www.t.me", "telegram.me", "www.telegram.me"
        }:
            raise ValueError("لینک باید مربوط به پک ایموجی تلگرام باشد (t.me/addemoji/...).")
        pieces = [s for s in url.path.split("/") if s]
        if len(pieces) != 2 or pieces[0].lower() != "addemoji":
            raise ValueError("لینک پک ایموجی باید با t.me/addemoji/ شروع شود.")
        value = pieces[1]
    if not _PACK_NAME.fullmatch(value):
        raise ValueError("نام پک معتبر نیست؛ لینک کامل t.me/addemoji/... را بفرست.")
    return value


def build_ids(sticker_set) -> dict[str, str]:
    """Use ordered emojis in a custom-emoji set, cycling when it has <7."""
    sticker_type = str(getattr(sticker_set, "sticker_type", "") or "")
    if sticker_type != "custom_emoji":
        raise ValueError("این یک پک ایموجی Premium نیست. از لینک addemoji استفاده کن، نه addstickers.")
    ids = []
    for sticker in (getattr(sticker_set, "stickers", ()) or ()):
        eid = str(getattr(sticker, "custom_emoji_id", "") or "")
        if eid.isdecimal() and int(eid) > 0 and eid not in ids:
            ids.append(eid)
    if not ids:
        raise ValueError("در این پک، ایموجی سفارشی قابل استفاده پیدا نشد.")
    return {name: ids[i % len(ids)] for i, name in enumerate(CATEGORIES)}


def restore_pack(db) -> str | None:
    """Restore pack mapping when Railway restarts. Ignores malformed content."""
    row = db.one("SELECT value FROM settings WHERE scope=? AND key=?", (PACK_SCOPE, PACK_SETTING_KEY))
    if not row:
        set_runtime_pack({})
        return None
    try:
        obj = json.loads(row["value"])
        ids = obj["ids"]
        name = obj["name"]
        if not isinstance(ids, dict) or not all(
            str(ids.get(category, "")).isdecimal() for category in CATEGORIES
        ):
            raise ValueError("invalid emoji mapping")
        set_runtime_pack(ids)
        return name
    except (ValueError, TypeError, KeyError):
        set_runtime_pack({})
        return None


def save_pack(db, name: str, ids: dict[str, str]) -> None:
    payload = json.dumps({"name": name, "ids": ids}, ensure_ascii=False)
    db.execute(
        "INSERT INTO settings(scope,key,value,updated_at) VALUES(?,?,?,?) "
        "ON CONFLICT(scope,key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
        (PACK_SCOPE, PACK_SETTING_KEY, payload, int(time.time())),
    )
    set_runtime_pack(ids)


def clear_pack(db) -> None:
    db.execute("DELETE FROM settings WHERE scope=? AND key=?", (PACK_SCOPE, PACK_SETTING_KEY))
    set_runtime_pack({})


def parse_pack_command(text: str):
    """Return command argument, or None for unrelated text."""
    raw = str(text or "").strip()
    for prefix in ("پک ایموجی", "پک پرمیوم", "emoji pack", "emoji_pack", "setpack"):
        if raw.casefold() == prefix.casefold():
            return ""
        if raw.casefold().startswith(prefix.casefold() + " "):
            return raw[len(prefix):].strip()
    return None
