"""Uniform readable Telegram messages for the bot's built-in replies.

Plain Unicode (not HTML/MarkdownV2), so usernames, user input, and existing
inline keyboard markup cannot break Telegram's parser. Custom messages made
by the owner are deliberately NOT passed through this formatter.
"""
from __future__ import annotations

MAX_REPLY_CHARS = 4000
BRAND = ""  # No repeated brand title in replies
DIVIDER = "━━━━━━━━━━━━━━"


def _topic(text: str) -> str:
    head = text[:180].lower()
    if "پینگ" in head or "pong" in head:
        return "🏓 وضعیت ربات"
    if any(w in head for w in ("لیست", "فهرست")):
        return "📋 فهرست گروه"
    if any(w in head for w in ("آمار", "پروفایل", "فعال‌ترین", "رتبه")):
        return "📊 آمار و پروفایل"
    if any(w in head for w in ("قفل", "لینک", "اسپم")):
        return "🔒 امنیت گروه"
    if any(w in head for w in ("بن", "سکوت", "محدود", "اخطار")):
        return "🛡️ مدیریت اعضا"
    if any(w in head for w in ("ترفیع", "عزل", "مالک", "ادمین", "مدیر")):
        return "👑 مقام‌ها و دسترسی‌ها"
    if any(w in head for w in ("بازی", "جوک", "لطیفه", "شعر", "چیستان", "معما", "جرئت", "حقیقت")):
        return "🎮 سرگرمی"
    if any(w in head for w in ("راهنما", "کاربرد", "دستور")):
        return "📖 راهنمای ربات"
    if text.lstrip().startswith(("❌", "⛔", "⚠️")):
        return "⚠️ توجه"
    return "📌 پیام ربات"


def format_message(text: str, *, topic: str | None = None) -> str:
    """Style a *built-in* bot message; don't use on editable user templates."""
    body = str(text or "").strip()
    if not body:
        return ""
    # If this text is already formatted, do not add a second heading.
    if f"\n{DIVIDER}\n\n" in body[:120] and body.startswith(("🏓 ", "📋 ", "📊 ", "🔒 ", "🛡️ ", "👑 ", "🎮 ", "📖 ", "⚠️ ", "📌 ")):
        return body[:MAX_REPLY_CHARS]
    title = topic or _topic(body)
    # Only normalize excessive empty lines, never reflow poetry or user names.
    lines = body.splitlines()
    compact: list[str] = []
    for line in lines:
        if not line.strip():
            if compact and compact[-1] != "":
                compact.append("")
        else:
            compact.append(line.rstrip())
    body = "\n".join(compact).strip()
    # Clear separation around section headings without altering the text.
    for mark in ("📊 ", "📌 ", "ℹ️ ", "🎯 ", "📋 ", "🛡️ ", "👑 "):
        body = body.replace("\n" + mark, "\n\n" + mark)
    while "\n\n\n" in body:
        body = body.replace("\n\n\n", "\n\n")
    header = f"{title}\n{DIVIDER}\n\n"
    remaining = MAX_REPLY_CHARS - len(header)
    if len(body) > remaining:
        suffix = "\n… ادامه نمایش داده نشد"
        body = body[:max(0, remaining-len(suffix))].rstrip() + suffix
    return header + body


async def reply_ui(message, text: str, **kwargs):
    """Drop-in replacement for Message.reply_text for built-in messages."""
    return await message.reply_text(format_message(text), **kwargs)
