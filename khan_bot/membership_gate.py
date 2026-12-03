"""Per-group membership requirement for posting messages."""
import logging
import re
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop

from .message_style import reply_ui
from .text import norm

KEY = "required_membership"
log = logging.getLogger(__name__)


def joined(member):
    return member.status in ("creator", "owner", "administrator", "member") or (
        member.status == "restricted" and member.is_member)


class MembershipGate:
    def __init__(self, handlers):
        self.handlers = handlers
        self.store = handlers.store
        self.notices = {}

    def current(self, cid):
        return self.store.get(cid, KEY, {}) or {}

    async def callback(self, update, ctx):
        q = update.callback_query
        chat = update.effective_chat
        if not chat or chat.type not in ("group", "supergroup") or not self.handlers.group_ok(chat):
            await q.answer()
            return
        cfg = self.current(chat.id)
        if q.data == "join:check":
            if not cfg:
                await q.answer("شرط عضویت خاموش است.", show_alert=True)
                return
            try:
                ok = joined(await ctx.bot.get_chat_member(cfg["id"], q.from_user.id))
                notice = "عضویت تأیید شد. حالا پیامت را دوباره بفرست." if ok else "هنوز عضو نیستی. اول دکمهٔ عضویت را بزن."
            except TelegramError:
                notice = "بررسی عضویت فعلاً ممکن نیست."
            await q.answer(notice, show_alert=True)
            return
        if not await self.handlers.auth.can_edit_group_settings(chat.id, q.from_user.id):
            await q.answer("فقط مدیران همین گروه دسترسی دارند.", show_alert=True)
            return
        await q.answer()
        if q.data == "join:off":
            self.store.apply_settings(str(chat.id), {KEY: {}}, self.handlers.actor(q.from_user), "خاموش کردن عضویت اجباری")
            cfg = {}
        status = cfg["title"] if cfg else "خاموش"
        buttons = [[InlineKeyboardButton("خاموش کردن", callback_data="join:off")]] if cfg else []
        buttons.append([InlineKeyboardButton("برگشت به پنل", callback_data=f"g:{chat.id}:back")])
        await q.edit_message_text(
            f"عضویت اجباری · {status}\n\nبرای فعال کردن یا تغییر مقصد، در همین گروه بنویس:\n"
            "تنظیم عضویت @نام_کانال\nبرای مقصد خصوصی، شناسهٔ عددی آن را وارد کن.",
            reply_markup=InlineKeyboardMarkup(buttons))

    async def check_message(self, update, ctx):
        m, chat, user = update.effective_message, update.effective_chat, update.effective_user
        if not m or not user or user.is_bot:
            return
        command = norm(m.text or "")
        setup = command == "تنظیم عضویت" or command.startswith("تنظیم عضویت ")
        cfg = self.current(chat.id)
        if not (setup or cfg) or not self.handlers.group_ok(chat):
            return
        if await self.handlers.auth.can_edit_group_settings(chat.id, user.id):
            if setup:
                await self.configure(m, chat.id, user, command, ctx)
                raise ApplicationHandlerStop
            return
        if not cfg:
            return
        try:
            member = await ctx.bot.get_chat_member(cfg["id"], user.id)
            if joined(member):
                return
            await m.delete()
        except TelegramError as error:
            log.warning("Membership check or deletion unavailable in %s: %s", chat.id, type(error).__name__)
            return
        key = (chat.id, user.id)
        now = time.monotonic()
        if self.notices.get(key, 0) <= now:
            self.notices = {k: expires for k, expires in self.notices.items() if expires > now}
            self.notices[key] = now + 45
            buttons = [[InlineKeyboardButton("عضویت", url=cfg["url"]),
                        InlineKeyboardButton("عضو شدم", callback_data="join:check")]]
            await ctx.bot.send_message(chat.id, f"{user.first_name}، برای پیام دادن اول عضو «{cfg['title']}» شو.",
                                       message_thread_id=m.message_thread_id if m.is_topic_message else None,
                                       reply_markup=InlineKeyboardMarkup(buttons))
        raise ApplicationHandlerStop

    async def configure(self, message, cid, user, command, ctx):
        arg = command.removeprefix("تنظیم عضویت").strip()
        public = re.fullmatch(r"(?:@|(?:https?://)?t\.me/)([a-z0-9_]+)/*", arg)
        if public:
            target = "@" + public[1]
        elif re.fullmatch(r"-[1-9][0-9]{1,18}", arg):
            target = int(arg)
        else:
            await reply_ui(message, "نمونه: تنظیم عضویت @نام_کانال")
            return
        try:
            dest = await ctx.bot.get_chat(target)
            if dest.id == cid or dest.type not in ("channel", "supergroup", "group"):
                await reply_ui(message, "یک کانال یا گروه دیگر را انتخاب کن.")
                return
            local = await ctx.bot.get_chat_member(cid, ctx.bot.id)
            if local.status != "administrator" or not local.can_delete_messages:
                await reply_ui(message, "ربات اجازهٔ حذف پیام‌ها در این گروه را ندارد.")
                return
            remote = await ctx.bot.get_chat_member(dest.id, ctx.bot.id)
            if remote.status != "administrator":
                await reply_ui(message, "ربات نمی‌تواند عضویت در این مقصد را بررسی کند.")
                return
            if dest.username:
                url = f"https://t.me/{dest.username}"
            else:
                owner = await ctx.bot.get_chat_member(dest.id, user.id)
                if owner.status not in ("creator", "owner", "administrator") or not dest.invite_link:
                    await reply_ui(message, "برای مقصد خصوصی باید مدیر آن هم باشی و ربات به لینک دعوت دسترسی داشته باشد.")
                    return
                url = dest.invite_link
        except TelegramError:
            await reply_ui(message, "مقصد پیدا نشد یا عضویت آن قابل بررسی نیست.")
            return
        self.store.apply_settings(str(cid), {KEY: {"id": dest.id, "title": dest.title, "url": url}},
                                  self.handlers.actor(user), "تنظیم عضویت اجباری")
        await reply_ui(message, f"✅ عضویت در «{dest.title}» برای پیام دادن در این گروه اجباری شد.")
