"""Clean, compact Telegram messages without decorative headers or divider bars.

Built-in replies pass through format_message. User-authored custom templates
remain outside this formatter so their content is not silently altered.
"""
from html import escape
from __future__ import annotations

MAX_REPLY_CHARS = 4000

# Kept for compatibility with code that may import these constants.
BRAND = ""
DIVIDER = ""

_DECORATIVE = frozenset("━─═╌╍┄┅┈┉┃│▬—-_=")
_OLD_AUTOMATIC_TITLES = frozenset({
    "🏓 وضعیت ربات", "📋 فهرست گروه", "📊 آمار و پروفایل",
    "🔒 امنیت گروه", "🛡️ مدیریت اعضا", "👑 مقام‌ها و دسترسی‌ها",
    "🎮 سرگرمی", "📖 راهنمای ربات", "⚠️ توجه", "📌 پیام ربات",
})


def _is_divider(line: str) -> bool:
    line = line.strip()
    return len(line) >= 4 and all(char in _DECORATIVE for char in line)


def format_message(text: str, *, topic: str | None = None) -> str:
    """Format standard bot replies without auto-generated headings or bars.

    The topic parameter remains supported for compatibility, but is no longer
    displayed because the owner prefers messages without redundant headers.
    """
    body = str(text or "").strip()
    if not body:
        return ""

    lines = body.splitlines()
    cleaned: list[str] = []
    for i, line in enumerate(lines):
        trimmed = line.strip()
        if _is_divider(trimmed) or trimmed == "🤖 KHAN BOT":
            continue
        # Remove a stale automatic section heading only when adjacent to an
        # old decorative bar. Real headings inside a useful message remain.
        if trimmed in _OLD_AUTOMATIC_TITLES and (
            (i > 0 and _is_divider(lines[i - 1]))
            or (i + 1 < len(lines) and _is_divider(lines[i + 1]))
        ):
            continue
        if not trimmed:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
        else:
            cleaned.append(line.rstrip())

    output = "\n".join(cleaned).strip()
    suffix = "\n… ادامه نمایش داده نشد"
    if len(output) > MAX_REPLY_CHARS:
        output = output[:MAX_REPLY_CHARS - len(suffix)].rstrip() + suffix
    return output


async def reply_ui(message, text: str, **kwargs):
    """Use the clean formatter for built-in reply messages."""
    return await message.reply_text(format_message(text), **kwargs)

async def reply_ui(message, text: str, **kwargs):
    body = format_message(text)

    # حفظ سازگاری با پیام‌هایی که قالب خاص دارند
    if kwargs.get("parse_mode") or kwargs.get("entities"):
        return await message.reply_text(body, **kwargs)

    # شناسه واقعی ایموجی سفارشی از مثال رسمی تلگرام
    premium = (
        '<tg-emoji emoji-id="5368324170671202286">'
        '👍</tg-emoji> '
    )

    return await message.reply_text(
        premium + escape(body),
        parse_mode="HTML",
        **kwargs
    )

