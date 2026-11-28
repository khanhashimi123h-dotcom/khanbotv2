"""Telegram Premium custom emojis for built-in messages and inline buttons.

The bot-owner Premium subscription is required by the Telegram Bot API.
Configure category IDs with Railway Variables. The public documented example
ID is used as an initial preview until the owner supplies their own IDs.
User-authored messages support **bold** markers and safe premium-emoji replacement.
"""
from __future__ import annotations

import os
import re
from html import escape

# Public Telegram custom-emoji example; replace with the ID of your preferred
# emoji in Railway Variables. It is not a secret and not a bot token.
DEFAULT_EMOJI_ID = "5368324170671202286"
FALLBACK = "👍"
CATEGORIES = ("GENERAL", "SECURITY", "ROLES", "FUN", "STATS", "HELP", "WHISPER")
# Custom emoji IDs loaded from one owner-selected Telegram emoji pack.
# These override individual Railway variables until the pack is disabled.
_RUNTIME_PACK_IDS: dict[str, str] = {}


def set_runtime_pack(ids: dict[str, str]) -> None:
    global _RUNTIME_PACK_IDS
    _RUNTIME_PACK_IDS = {
        name: str(ids[name]) for name in CATEGORIES
        if str(ids.get(name, "")).isdecimal() and int(ids[name]) > 0
    }



_MATCH_IDS: dict[str, tuple[str, str]] = {}

def register_emoji_pack(pack, *, append=False):
    if getattr(pack, "sticker_type", "") != "custom_emoji":
        return
    if not append:
        _MATCH_IDS.clear()
    for sticker in pack.stickers:
        alt = getattr(sticker, "emoji", None)
        eid = getattr(sticker, "custom_emoji_id", None)
        if alt and eid and str(eid).isdecimal():
            _MATCH_IDS.setdefault(alt.replace("\ufe0f", ""), (str(eid), alt))

def replace_emoji_html(raw):
    if not enabled() or not _MATCH_IDS:
        return escape(raw), False
    keys = sorted(_MATCH_IDS, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k).replace("\\ufe0f", "") + "\ufe0f?" for k in keys))
    out = []
    pos = 0
    changed = False
    for match in pattern.finditer(raw):
        eid, alt = _MATCH_IDS[match.group().replace("\ufe0f", "")]
        out.append(escape(raw[pos:match.start()]))
        out.append(f'<tg-emoji emoji-id="{eid}">{escape(alt)}</tg-emoji>')
        pos = match.end()
        changed = True
    out.append(escape(raw[pos:]))
    return "".join(out), changed

def enabled() -> bool:
    return os.getenv("KHAN_PREMIUM_ENABLED", "1").strip().lower() not in {"0", "no", "false", "off"}


def category_for_text(text: str) -> str:
    text = str(text or "").lower()
    if any(x in text for x in ("نجوا", "whisper", "🔐")):
        return "WHISPER"
    if any(x in text for x in ("معاون", "مالک", "ترفیع", "عزل", "مدیر", "مقام", "👑", "ویژه")):
        return "ROLES"
    if any(x in text for x in ("سکوت", "بن ", "بن شد", "قفل", "اخطار", "ضد اسپم", "🛡", "⛔")):
        return "SECURITY"
    if any(x in text for x in ("بیو", "بازی", "چیستان", "شعر", "سرگرمی", "🎮")):
        return "FUN"
    if any(x in text for x in ("آمار", "پینگ", "فعالیت", "رتبه", "لیست", "📊")):
        return "STATS"
    if any(x in text for x in ("راهنما", "کاربرد", "پنل", "⚙", "تنظیمات")):
        return "HELP"
    return "GENERAL"


def custom_id(category: str = "GENERAL") -> str | None:
    if not enabled():
        return None
    category = str(category or "GENERAL").upper()
    if category not in CATEGORIES:
        category = "GENERAL"
    value = _RUNTIME_PACK_IDS.get(category) or os.getenv(f"KHAN_PREMIUM_EMOJI_{category}_ID", "").strip()
    if not value:
        value = os.getenv("KHAN_PREMIUM_EMOJI_GENERAL_ID", "").strip() or DEFAULT_EMOJI_ID
    return value if value.isdecimal() and int(value) > 0 else None


def _premium_segment(raw: str) -> tuple[str, bool]:
    """Escape message text and replace selected custom emoji without touching HTML."""
    if not enabled() or not _MATCH_IDS:
        return escape(raw), False
    keys = sorted(_MATCH_IDS, key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k) + "\\ufe0f?" for k in keys))
    out, pos, changed = [], 0, False
    for match in pattern.finditer(raw):
        eid, alt = _MATCH_IDS[match.group().replace("\ufe0f", "")]
        out.append(escape(raw[pos:match.start()]))
        out.append(f'<tg-emoji emoji-id="{eid}">{escape(alt)}</tg-emoji>')
        pos = match.end()
        changed = True
    out.append(escape(raw[pos:]))
    return "".join(out), changed


def decorated_message(text: str, *, category: str | None = None, parse_mode=None, entities=None):
    """Apply safe **bold** markers and selected Premium emoji to owner-authored text."""
    raw = str(text or "")
    if not raw or parse_mode is not None or entities is not None:
        return raw, {}
    bold = list(re.finditer(r"\*\*(.+?)\*\*", raw, re.S))
    if bold:
        out, pos, changed = [], 0, True
        for match in bold:
            plain, _ = _premium_segment(raw[pos:match.start()])
            strong, _ = _premium_segment(match.group(1))
            out.extend((plain, "<b>", strong, "</b>"))
            pos = match.end()
        tail, _ = _premium_segment(raw[pos:])
        out.append(tail)
        return "".join(out), {"parse_mode": "HTML"}
    converted, changed = replace_emoji_html(raw)
    return (converted, {"parse_mode": "HTML"}) if changed else (raw, {})


def icon_for_button(label: str, category: str | None = None):
    """Return (label, kwargs) for PTB 22.8+ InlineKeyboardButton."""
    raw = str(label)
    if not enabled():
        return raw, {}
    for key in sorted(_MATCH_IDS, key=len, reverse=True):
        if raw.startswith(key):
            rest = raw[len(key):].lstrip("\ufe0f").strip()
            if rest:
                return rest, {"icon_custom_emoji_id": _MATCH_IDS[key][0]}
    return raw, {}
