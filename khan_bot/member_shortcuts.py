"""Personal group nicknames and named replies."""
import json

from telegram.error import BadRequest

from .message_style import reply_ui
from .text import has_link

MEDIA = ("animation", "sticker", "photo", "video", "voice", "audio", "video_note", "document")


def snapshot(message):
    if not message or message.has_protected_content:
        return None
    entities = (message.entities or ()) + (message.caption_entities or ())
    linked = has_link(message.text or message.caption or "") or any(
        entity.type in ("url", "text_link") for entity in entities)
    if message.text:
        return {"kind": "text", "text": message.text_html, "linked": linked}
    for kind in MEDIA:
        media = getattr(message, kind, None)
        if media:
            if kind == "photo":
                media = media[-1]
            return {"kind": kind, "file": media.file_id, "unique": media.file_unique_id,
                    "caption": message.caption_html if message.caption else "", "linked": linked}
    if any(getattr(message, k, None) for k in ("contact", "location", "venue", "dice", "poll", "game")):
        return {"kind": "copy", "id": message.message_id, "linked": linked}
    return None


async def handle_member_command(store, message, chat_id, user_id, command, reserved, *, can_set_other_nickname=False):
    key = (chat_id, user_id)
    if command == "حذف لقب":
        deleted = store.db.execute("DELETE FROM member_nicknames WHERE chat_id=? AND user_id=?", key)
        notice = "لقبت در این گروه حذف شد." if deleted.rowcount else "در این گروه لقبی نداری."
        await reply_ui(message, notice)
        return True
    setup = next((prefix for prefix in ("تنظیم لقب", "تنظیم دستور")
                  if command == prefix or command.startswith(prefix + " ")), None)
    if setup:
        parts = message.text.split(None, 2)
        name = " ".join(parts[2].split()) if len(parts) == 3 else ""
        if setup == "تنظیم لقب":
            if not 1 <= len(name) <= 48:
                await reply_ui(message, "یک لقب تا ۴۸ حرف بنویس. نمونه: تنظیم لقب شاهین")
                return True
            target_id = user_id
            replied = getattr(message, "reply_to_message", None)
            if replied:
                author = replied.from_user
                if not author or getattr(replied, "sender_chat", None):
                    await reply_ui(message, "روی پیام شخصیِ عضو مورد نظر ریپلای کن.")
                    return True
                target_id = author.id
                if target_id != user_id and not can_set_other_nickname:
                    await reply_ui(message, "فقط مدیر گروه می‌تواند لقب شخص دیگری را تغییر دهد.")
                    return True
            store.db.execute(
                "INSERT OR REPLACE INTO member_nicknames(chat_id,user_id,nickname) VALUES(?,?,?)",
                (chat_id, target_id, name))
            label = "لقبت" if target_id == user_id else "لقب این عضو"
            await reply_ui(message, f"{label} در این گروه «{name}» شد.")
            return True
        trigger = command[len(setup):].strip()
        if not trigger or len(trigger) > 64 or not message.reply_to_message:
            await reply_ui(message, "روی پیام دلخواه ریپلای کن و بنویس «تنظیم دستور نام دلخواه» (تا ۶۴ حرف).")
            return True
        if trigger.startswith("/") or reserved(trigger) or any(
                trigger == p or trigger.startswith(p + " ") for p in ("تنظیم لقب", "تنظیم دستور")):
            await reply_ui(message, "این نام برای یک دستور ربات استفاده می‌شود. نام دیگری بنویس.")
            return True
        data = snapshot(message.reply_to_message)
        if data is None:
            await reply_ui(message, "این پیام قابل ذخیره نیست. روی یک متن یا فایل قابل ارسال ریپلای کن.")
            return True
        store.db.execute(
            "INSERT OR REPLACE INTO member_shortcuts(chat_id,user_id,name,payload) VALUES(?,?,?,?)",
            (*key, trigger, json.dumps(data, ensure_ascii=False)))
        await reply_ui(message, f"دستور ذخیره شد. در همین گروه بنویس «{trigger}».")
        return True
    if len(command) > 64:
        return False
    row = store.db.one("SELECT payload FROM member_shortcuts WHERE chat_id=? AND user_id=? AND name=?",
                       (*key, command))
    if not row:
        return False
    data = json.loads(row["payload"])
    kind = data["kind"]
    if data["linked"] and store.feature_enabled(chat_id, "anti_link"):
        await reply_ui(message, "ارسال لینک در این گروه محدود است.")
        return True
    try:
        if kind == "text":
            await message.reply_text(data["text"], parse_mode="HTML", do_quote=True)
        elif kind == "copy":
            kwargs = {"message_thread_id": message.message_thread_id} if message.is_topic_message else {}
            await message.get_bot().copy_message(chat_id, chat_id, data["id"],
                                                 reply_to_message_id=message.message_id, **kwargs)
        else:
            caption = {"caption": data["caption"], "parse_mode": "HTML"} if data["caption"] else {}
            await getattr(message, "reply_" + kind)(data["file"], do_quote=True, **caption)
    except BadRequest:
        await reply_ui(message, "ارسال این پیام ممکن نشد. دوباره روی پیام اصلی «تنظیم دستور» بزن.")
    return True
