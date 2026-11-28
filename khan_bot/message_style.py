"""Clean, compact Telegram messages without decorative headers or divider bars.

Built-in replies pass through format_message. User-authored custom templates
remain outside this formatter so their content is not silently altered.
"""
from __future__ import annotations

from html import escape

from .premium_emoji import decorated_message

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



def bold_ui(body: str) -> str:
    lines = []
    for i, line in enumerate(body.splitlines()):
        if i == 0 and len(line) <= 100:
            lines.append("<b>" + escape(line) + "</b>")
        elif ":" in line and 0 < len(line.split(":", 1)[0]) <= 45:
            label, value = line.split(":", 1)
            lines.append("<b>" + escape(label + ":") + "</b>" + escape(value))
        else:
            lines.append(escape(line))
    return "\n".join(lines)


async def reply_ui(message, text: str, **kwargs):
    """Consistent clean replies, with an optional real Telegram Custom Emoji."""
    body = format_message(text)
    clean_kwargs = dict(kwargs)
    decorated, premium_kwargs = decorated_message(
        body, parse_mode=clean_kwargs.get("parse_mode"), entities=clean_kwargs.get("entities")
    )
    if not premium_kwargs:
        if body and clean_kwargs.get('parse_mode') is None and clean_kwargs.get('entities') is None:
            return await message.reply_text(bold_ui(body), **{**clean_kwargs, 'parse_mode': 'HTML'})
        return await message.reply_text(body, **clean_kwargs)
    from .premium_emoji import replace_emoji_html
    decorated = "\n".join(("<b>" + replace_emoji_html(line)[0] + "</b>") if i == 0 and len(line) <= 100 else replace_emoji_html(line)[0] for i, line in enumerate(body.splitlines()))
    try:
        return await message.reply_text(decorated, **{**clean_kwargs, **premium_kwargs})
    except Exception as error:
        # Only fall back if Telegram rejected custom emoji formatting; do not
        # mask network failures, permissions or arbitrary errors.
        reason = str(error).lower()
        if type(error).__name__ == "BadRequest" and any(
            marker in reason for marker in ("emoji", "can't parse entities", "entity", "parse")
        ):
            return await message.reply_text(body, **clean_kwargs)
        raise
