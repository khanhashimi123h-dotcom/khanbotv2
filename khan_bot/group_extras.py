"""Moderation cleanup, four-line congratulations, and inline group whispers.

Whispers are revealed through answerCallbackQuery(show_alert=True) only to the
sender or recipient. The public inline message never contains the secret body.
This is not Telegram end-to-end encryption; the bot processes the contents.
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import timedelta
from html import escape
import logging
import re
import secrets
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram import InlineQueryResultArticle, InputTextMessageContent
from telegram.error import BadRequest, RetryAfter, TelegramError

from .message_style import reply_ui
from .premium_emoji import custom_id, icon_for_button, replace_emoji_html
from .text import norm

log = logging.getLogger("khan_bot.group_extras")
MAX_DELETE = 10_000
MAX_WHISPER_LEN = 160  # Telegram callback alerts allow up to 200 characters.
WHISPER_SECONDS = 3600


def parse_delete_count(text: str) -> int | None:
    """None means a reply deletion; a positive count requests that many recent messages."""
    normalized = norm(text).strip()
    parts = normalized.split()
    if parts and parts[0].lstrip("/").lower() in ("حذف", "delete", "purge", "del"):
        if len(parts) == 1:
            return None
        if len(parts) == 2 and parts[1].isdecimal():
            n = int(parts[1])
            return n if 1 <= n <= MAX_DELETE else -1
    return -1


class GroupExtras:
    def __init__(self, store, auth, has_group_rank=None):
        self.has_group_rank = has_group_rank
        self.store = store
        self.auth = auth
        self.repeat_last = {}
        self.repeat_active = set()
        self.repeat_times = {}
        self.whisper_help_last = {}

    def record(self, chat_id: int, message_id: int, timestamp: int | None = None):
        """Store only message IDs, not message bodies, for bulk cleanup."""
        now = int(time.time()) if timestamp is None else int(timestamp)
        db = self.store.db
        db.execute(
            "INSERT OR IGNORE INTO group_recent_messages(chat_id,message_id,seen_at) VALUES(?,?,?)",
            (chat_id, message_id, now),
        )
        # Keep only recent messages and cap each group's stored IDs.
        db.execute("DELETE FROM group_recent_messages WHERE chat_id=? AND seen_at<?", (chat_id, now-48*3600))
        db.execute(
            "DELETE FROM group_recent_messages WHERE chat_id=? AND message_id <= "
            "(SELECT message_id FROM group_recent_messages WHERE chat_id=? ORDER BY message_id DESC LIMIT 1 OFFSET ?)",
            (chat_id, chat_id, MAX_DELETE),
        )

    async def _staff_delete_permission(self, update, ctx) -> bool:
        chat, actor, m = update.effective_chat, update.effective_user, update.effective_message
        if chat.type not in ("group", "supergroup") or not actor:
            return False
        if not await self.auth.is_group_staff(chat.id, actor.id):
            return False
        try:
            person = await ctx.bot.get_chat_member(chat.id, actor.id)
            botuser = await ctx.bot.get_me()
            botrole = await ctx.bot.get_chat_member(chat.id, botuser.id)
            owner = person.status in ("creator", "owner")
            can_user = owner or (person.status == "administrator" and bool(getattr(person, "can_delete_messages", False)))
            can_bot = botrole.status == "administrator" and bool(getattr(botrole, "can_delete_messages", False))
            if not can_user or not can_bot:
                await reply_ui(m, "⛔ حذف این پیام برایت امکان ندارد.")
                return False
            return True
        except TelegramError:
            await reply_ui(m, "⚠️ فعلاً نمی‌توانم پیام را حذف کنم.")
            return False

    async def delete(self, update, ctx):
        if not await self._staff_delete_permission(update, ctx):
            return
        m, chat = update.effective_message, update.effective_chat
        count = parse_delete_count(m.text or "")
        if count == -1:
            await reply_ui(m, "روش استفاده: روی پیام ریپلای کن و «حذف» بنویس؛ یا «حذف N» برای تعداد دلخواه پیام‌های اخیر (تا ۱۰٬۰۰۰ پیام ثبت‌شده در این گروه).")
            return
        if count is None:
            target = getattr(getattr(m, "reply_to_message", None), "message_id", None)
            if not target:
                await reply_ui(m, "روی پیامی که باید حذف شود ریپلای کن و «حذف» بنویس.")
                return
            targets = [target]
        else:
            # Telegram doesn't offer a chat-history listing API: use only updates
            # observed by this bot since this feature was deployed.
            rows = self.store.db.all(
                "SELECT message_id FROM group_recent_messages WHERE chat_id=? AND message_id<? AND seen_at>=? "
                "ORDER BY message_id DESC LIMIT ?",
                (chat.id, m.message_id, int(time.time())-47*3600, count),
            )
            targets = [r["message_id"] for r in rows]
            if not targets:
                await reply_ui(m, "⚠️ هنوز پیام تازه‌ای برای حذف ثبت نشده است.")
                return
        success = 0
        for start in range(0, len(targets), 100):
            batch = targets[start:start + 100]
            try:
                await ctx.bot.delete_messages(chat_id=chat.id, message_ids=batch)
                marks = ",".join("?" for _ in batch)
                self.store.db.execute(
                    f"DELETE FROM group_recent_messages WHERE chat_id=? AND message_id IN ({marks})",
                    (chat.id, *batch),
                )
                success += len(batch)
            except TelegramError as err:
                log.info("Cannot delete message batch in %s: %s", chat.id, type(err).__name__)
            if start + 100 < len(targets):
                await asyncio.sleep(0.1)
        if success:
            try:
                await ctx.bot.delete_message(chat_id=chat.id, message_id=m.message_id)
                self.store.db.execute("DELETE FROM group_recent_messages WHERE chat_id=? AND message_id=?", (chat.id, m.message_id))
            except TelegramError:
                pass
        else:
            await reply_ui(m, "❌ حذف انجام نشد؛ شاید پیام قدیمی باشد یا ربات مجوز لازم را نداشته باشد.")

    async def repeated_text(self, update, ctx):
        """Queue up to 100 quiet text copies in the requesting admin’s group."""
        chat = update.effective_chat
        m = update.effective_message
        actor = update.effective_user
        if not chat or chat.type not in ("group", "supergroup") or not actor:
            return
        if not await self.auth.is_group_staff(chat.id, actor.id):
            return

        raw = norm(m.text or "")
        match = re.fullmatch(r"(?:اسپم|spam|/spam(?:@\w+)?)\s+([0-9۰-۹٠-٩]{1,9})", raw)
        if not match:
            await reply_ui(m, "روی پیام متنی ریپلای کن و بنویس: اسپم ۱۰۰\nتعداد پیام‌های جداگانه: ۱ تا ۱۰۰")
            return
        count = int(match.group(1))
        if not 1 <= count <= 100:
            await reply_ui(m, "⚠️ تعداد باید بین ۱ و ۱۰۰ باشد.")
            return

        original = getattr(m, "reply_to_message", None)
        body = (getattr(original, "text", None) or "").strip()
        if not body:
            await reply_ui(m, "روی یک پیام متنی ریپلای کن؛ عکس و فایل پشتیبانی نمی‌شوند.")
            return
        if len(body) > 500:
            await reply_ui(m, "⚠️ متن اصلی باید حداکثر ۵۰۰ حرف باشد.")
            return

        now = time.monotonic()
        if chat.id in self.repeat_active:
            await reply_ui(m, "ارسال قبلی هنوز جریان دارد.")
            return
        if now - self.repeat_last.get(chat.id, -1e9) < 120:
            await reply_ui(m, "⏳ برای استفاده دوباره، دو دقیقه صبر کن.")
            return

        # Prevent repeated notification storms from user mentions.
        safe = body.replace("@", "@\u200b").replace("\x00", "").strip()
        if not safe:
            return
        self.repeat_last[chat.id] = now  # reserve cooldown before sending
        self.repeat_active.add(chat.id)
        ctx.application.create_task(self._send_copies(ctx.bot, chat.id, m, safe, count), update=update)

    async def _send_copies(self, bot, chat_id, message, text, count):
        sent = 0
        try:
            recent = self.repeat_times.setdefault(chat_id, deque(maxlen=20))
            while sent < count:
                now = time.monotonic()
                earliest = recent[-1] + 1 if recent else now
                if len(recent) == recent.maxlen:
                    earliest = max(earliest, recent[0] + 60)
                if earliest > now:
                    await asyncio.sleep(earliest - now)
                try:
                    await bot.send_message(chat_id=chat_id, text=text, disable_notification=True,
                                           disable_web_page_preview=True)
                except RetryAfter as exc:
                    delay = exc.retry_after
                    await asyncio.sleep(max(1, delay.total_seconds() if isinstance(delay, timedelta) else delay))
                    continue
                recent.append(time.monotonic())
                sent += 1
        except TelegramError as exc:
            log.warning("Repeat stopped after %s/%s in %s: %s", sent, count, chat_id, type(exc).__name__)
            await reply_ui(message, f"⚠️ ارسال بعد از {sent} پیام متوقف شد.")
        finally:
            self.repeat_active.discard(chat_id)

    async def whisper_help(self, update, ctx):
        chat, m, actor = update.effective_chat, update.effective_message, update.effective_user
        if chat.type not in ("group", "supergroup") or not actor or actor.is_bot:
            return
        now = time.monotonic()
        key = (chat.id, actor.id)
        if now-self.whisper_help_last.get(key, -1e9) < 20:
            return
        self.whisper_help_last[key] = now
        target = getattr(getattr(m, "reply_to_message", None), "from_user", None)
        if not target or target.is_bot:
            await reply_ui(m, "🤫 روی پیام کسی که می‌خواهی به او نجوا بفرستی ریپلای کن و بنویس «نجوا».")
            return
        draft = secrets.token_urlsafe(12)
        stamp = int(time.time())
        with self.store.db.tx():
            self.store.db.execute("DELETE FROM whisper_drafts WHERE expires_at<?", (stamp,))
            self.store.db.execute("INSERT INTO whisper_drafts VALUES(?,?,?,?,?)",
                                  (draft, chat.id, actor.id, target.id, stamp + WHISPER_SECONDS))
        button = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                *icon_for_button("✍️ نوشتن نجوا", "WHISPER")[:1],
                switch_inline_query_current_chat=f"draft:{draft} ",
                **icon_for_button("✍️ نوشتن نجوا", "WHISPER")[1],
            )
        ]])
        prompt = "نجوا خود را بفرستید"
        icon, matched = replace_emoji_html("🤫")
        emoji_id = custom_id("WHISPER")
        if emoji_id and not matched:
            icon = f'<tg-emoji emoji-id="{emoji_id}">🤫</tg-emoji>'
        try:
            await m.reply_text(f"{icon} <b>{prompt}</b>", parse_mode="HTML", reply_markup=button)
        except BadRequest as error:
            if not any(word in str(error).lower() for word in ("emoji", "entity", "entities")):
                raise
            plain_button = InlineKeyboardButton("✍️ نوشتن نجوا", switch_inline_query_current_chat=f"draft:{draft} ")
            await m.reply_text(f"🤫 <b>{prompt}</b>", parse_mode="HTML",
                               reply_markup=InlineKeyboardMarkup([[plain_button]]))


    @staticmethod
    def whisper_keyboard(token: str) -> InlineKeyboardMarkup:
        read, read_icon = icon_for_button("🔐 خواندن نجوا", "WHISPER")
        reply, reply_icon = icon_for_button("↩️ جواب نجوا", "WHISPER")
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(read, callback_data=f"ws:{token}", **read_icon),
            InlineKeyboardButton(reply, switch_inline_query_current_chat=f"reply:{token} ", **reply_icon),
        ]])

    def whisper_notice(self, sender_id: int, recipient_id: int, actor, *, opened: bool) -> str:
        def mention(user_id: int) -> str:
            name = getattr(actor, "full_name", "") if actor.id == user_id else ""
            if not name:
                profile = self.store.db.one(
                    "SELECT name FROM member_profiles WHERE user_id=? AND name<>'' "
                    "ORDER BY last_seen DESC LIMIT 1", (user_id,),
                )
                name = profile["name"] if profile else f"کاربر {user_id}"
            return f'<a href="tg://user?id={user_id}">{escape(name)}</a>'

        status = "✓✓ توسط گیرنده باز شد" if opened else "○ هنوز باز نشده"
        return f"🤫 {mention(recipient_id)}، شما یک نجوا از طرف {mention(sender_id)} دارید.\n\n{status}"

    def save_whisper(self, chat_id: int, sender_id: int, recipient_id: int, body: str) -> str:
        token = secrets.token_urlsafe(12)
        now = int(time.time())
        self.store.db.execute("DELETE FROM group_whispers WHERE expires_at<?", (now,))
        self.store.db.execute(
            "INSERT INTO group_whispers(chat_id,token,sender_id,recipient_id,body,expires_at) VALUES(?,?,?,?,?,?)",
            (chat_id, token, sender_id, recipient_id, body, now+WHISPER_SECONDS),
        )
        return token

    async def on_inline_query(self, update, ctx):
        q = update.inline_query
        if not q or q.from_user.is_bot:
            return
        # Incoming inline queries must originate from a group composer.
        # Some Telegram clients omit InlineQuery.chat_type. A missing value
        # is not evidence that the user is composing outside a group.
        if getattr(q, "chat_type", None) in ("private", "channel", "sender"):
            await q.answer([], cache_time=0, is_personal=True)
            return
        match = re.fullmatch(r"\s*((?:draft|reply):[A-Za-z0-9_-]{16})\s+(.+?)\s*", q.query or "", flags=re.S)
        if not match:
            await q.answer([], cache_time=0, is_personal=True)
            return
        target = match.group(1)
        if target.startswith("reply:"):
            parent = self.store.db.one(
                "SELECT sender_id,chat_id FROM group_whispers WHERE token=? AND recipient_id=? AND expires_at>=?",
                (target[6:], q.from_user.id, int(time.time())),
            )
            if not parent:
                await q.answer([], cache_time=0, is_personal=True)
                return
            recipient = parent["sender_id"]
            cid = parent["chat_id"]
        else:
            draft = self.store.db.one(
                "SELECT chat_id,recipient_id FROM whisper_drafts WHERE token=? AND sender_id=? AND expires_at>=?",
                (target[6:], q.from_user.id, int(time.time())),
            )
            if not draft:
                await q.answer([], cache_time=0, is_personal=True)
                return
            cid, recipient = draft["chat_id"], draft["recipient_id"]
        group = self.store.get_group(cid) if cid else None
        if not group or not group.active or not await self.has_group_rank(ctx, cid, q.from_user.id):
            await q.answer([], cache_time=0, is_personal=True)
            return
        body = match.group(2).strip()
        if not 0 < recipient < 2**63 or recipient == q.from_user.id or not body or len(body) > MAX_WHISPER_LEN:
            await q.answer([], cache_time=0, is_personal=True)
            return
        token = self.save_whisper(cid, q.from_user.id, recipient, body)
        article = InlineQueryResultArticle(
            id=token,
            title="🤫 ارسال نجوا — متن مخفی",
            description="فقط فرستنده و گیرنده می‌توانند با دکمه متن را ببینند.",
            input_message_content=InputTextMessageContent(
                self.whisper_notice(q.from_user.id, recipient, q.from_user, opened=False),
                parse_mode="HTML",
            ),
            reply_markup=self.whisper_keyboard(token),
        )
        await q.answer([article], cache_time=0, is_personal=True)

    async def on_whisper_click(self, update, ctx):
        q = update.callback_query
        # Telegram sends inline_message_id (NOT message/chat_id) for callbacks
        # from inline results. Never rely on q.message for these buttons.
        if not getattr(q, "inline_message_id", None):
            msg = getattr(q, "message", None)
            if not msg or msg.chat.type not in ("group", "supergroup"):
                await q.answer("نجوا فقط در گروه قابل خواندن است.", show_alert=True)
                return
        token = (q.data or "")[3:]
        row = self.store.db.one(
            "SELECT sender_id,recipient_id,body,expires_at FROM group_whispers WHERE token=?", (token,)
        )
        if not row or row["expires_at"] < int(time.time()):
            await q.answer("⏳ مهلت این نجوا تمام شده است.", show_alert=True)
            return
        if q.from_user.id not in (row["sender_id"], row["recipient_id"]):
            await q.answer("🔒 این نجوا برای شما نیست.", show_alert=True)
            return
        # CallbackQuery from an inline result doesn't carry chat_id, so
        # checking group membership here is impossible. Sender/recipient IDs
        # are enforced instead; text is never in the public message.
        await q.answer(row["body"], show_alert=True)
        if q.from_user.id == row["recipient_id"]:
            try:
                await q.edit_message_text(
                    self.whisper_notice(row["sender_id"], row["recipient_id"], q.from_user, opened=True),
                    parse_mode="HTML",
                    reply_markup=self.whisper_keyboard(token),
                )
            except TelegramError as exc:
                # Reopening an already-read whisper can produce Message is not modified.
                if "message is not modified" not in str(exc).lower():
                    log.warning("Whisper receipt update failed: %s", type(exc).__name__)
