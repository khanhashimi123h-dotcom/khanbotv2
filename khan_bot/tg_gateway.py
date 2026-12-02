"""پیاده‌سازی واقعی Gateway با python-telegram-bot."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from telegram import ChatPermissions, CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup, ReplyParameters
from telegram.error import TelegramError

from .gateway import BotPerms, Gateway, GatewayError
from .premium_emoji import decorated_message, icon_for_button


def to_markup(rows: Optional[list]):
    """دکمه‌های پنل قبلی را هم با گزینه آیکن سفارشی Premium سازگار می‌کند.

    بدون شناسه معتبر، همان ایموجی‌های عادی در متن نمایش داده می‌شوند.
    """
    if not rows:
        return None

    def category(label: str) -> str:
        text = str(label)
        if any(k in text for k in ("جوک", "بازی", "سرگرمی", "لطیفه", "🎮")):
            return "FUN"
        if any(k in text for k in ("آمار", "رتبه", "تاریخچه", "📊")):
            return "STATS"
        if any(k in text for k in ("قفل", "مدیر", "اخطار", "ترفیع", "امنیت", "🛡")):
            return "SECURITY"
        return "HELP"

    def button(b):
        if "url" in b:
            kwargs = {"url": b["url"]}
        elif "copy_text" in b:
            kwargs = {"copy_text": CopyTextButton(str(b["copy_text"])[:256])}
        else:
            kwargs = {"callback_data": b["data"]}
        if "style" in b:
            kwargs["style"] = b["style"]
        raw_text = b["text"]
        label, emoji_kwargs = icon_for_button(raw_text, category(raw_text))
        custom = b.get("icon_custom_emoji_id", "")
        if str(custom).strip().isdecimal():
            emoji_kwargs["icon_custom_emoji_id"] = str(custom).strip()
        return InlineKeyboardButton(label, **kwargs, **emoji_kwargs)

    return InlineKeyboardMarkup([[button(b) for b in row] for row in rows])

def friendly(e: Exception) -> str:
    m = str(e).lower()
    if "not enough rights" in m or "chat_admin_required" in m or "need administrator" in m:
        return "ربات اجازهٔ این کار را در گروه ندارد."
    if "bot was blocked" in m:
        return "کاربر ربات را مسدود کرده است."
    if "can't initiate conversation" in m or "user is deactivated" in m:
        return "کاربر هنوز ربات را در چت خصوصی استارت نکرده است (استارت)."
    if "message to delete not found" in m or "message can't be deleted" in m:
        return "پیام پیدا نشد یا دیگر قابل پاک‌کردن نیست."
    if "administrator" in m or "owner" in m:
        return "نمی‌توان مدیر یا مالک گروه را محدود کرد."
    if "chat not found" in m:
        return "گروه پیدا نشد (ربات از آن حذف شده است؟)."
    return "درخواست انجام نشد. کمی بعد دوباره امتحان کن."


class TelegramGateway(Gateway):
    def __init__(self, bot):
        self.bot = bot
        self._me = None
        self._perm_cache: dict = {}

    async def _bot_id(self) -> int:
        if self._me is None:
            self._me = (await self.bot.get_me()).id
        return self._me

    async def send_message(self, chat_id, text, *, photo=None, buttons=None, reply_to=None):
        markup = to_markup(buttons)
        rp = ReplyParameters(reply_to, allow_sending_without_reply=True) if reply_to else None
        text = (text or "")[:4000]
        out, premium_kwargs = decorated_message(text)
        try:
            try:
                if photo:
                    if len(text) <= 1000:
                        m = await self.bot.send_photo(chat_id, photo, caption=out or None,
                            reply_markup=markup, reply_parameters=rp, **premium_kwargs)
                    else:
                        await self.bot.send_photo(chat_id, photo, reply_parameters=rp)
                        m = await self.bot.send_message(chat_id, out, reply_markup=markup, **premium_kwargs)
                else:
                    m = await self.bot.send_message(chat_id, out, reply_markup=markup,
                        reply_parameters=rp, **premium_kwargs)
            except TelegramError as e:
                reason = str(e).lower()
                if premium_kwargs and any(k in reason for k in ("emoji", "can't parse entities", "entity")):
                    if photo and len(text) <= 1000:
                        m = await self.bot.send_photo(chat_id, photo, caption=text or None,
                            reply_markup=markup, reply_parameters=rp)
                    elif photo:
                        m = await self.bot.send_message(chat_id, text, reply_markup=markup)
                    else:
                        m = await self.bot.send_message(chat_id, text, reply_markup=markup,
                            reply_parameters=rp)
                else:
                    raise
            return m.message_id
        except TelegramError as e:
            raise GatewayError(friendly(e)) from e

    async def delete_message(self, chat_id, message_id):
        try:
            await self.bot.delete_message(chat_id, message_id)
        except TelegramError as e:
            raise GatewayError(friendly(e)) from e

    async def restrict(self, chat_id, user_id, minutes):
        until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        try:
            await self.bot.restrict_chat_member(chat_id, user_id, ChatPermissions(can_send_messages=False), until_date=until)
        except TelegramError as e:
            raise GatewayError(friendly(e)) from e

    async def bot_permissions(self, chat_id):
        hit = self._perm_cache.get(chat_id)
        if hit and time.time() - hit[0] < 20:
            return hit[1]
        try:
            m = await self.bot.get_chat_member(chat_id, await self._bot_id())
        except TelegramError as e:
            raise GatewayError(friendly(e)) from e
        if m.status == "creator":
            p = BotPerms(True, True, True)
        elif m.status == "administrator":
            p = BotPerms(True, bool(getattr(m, "can_delete_messages", False)), bool(getattr(m, "can_restrict_members", False)))
        else:
            p = BotPerms()
        self._perm_cache[chat_id] = (time.time(), p)
        return p

    async def member_status(self, chat_id, user_id):
        try:
            return (await self.bot.get_chat_member(chat_id, user_id)).status
        except TelegramError as e:
            raise GatewayError(friendly(e)) from e
