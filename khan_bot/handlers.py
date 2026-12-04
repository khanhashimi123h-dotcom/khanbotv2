"""اتصال به تلگرام: تبدیل به‌روزرسانی‌ها به رویداد و فرستادن پاسخ‌ها."""
from __future__ import annotations

from html import escape
from calendar import monthrange
from datetime import datetime, timedelta, timezone
import logging
import re

from telegram import Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import (Application, ApplicationHandlerStop, CallbackQueryHandler, ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, InlineQueryHandler, filters)

from .advanced_handlers import AdvancedHandlers, ROLE_COMMANDS, parse_group_text, valid_role_args
from .member_shortcuts import handle_member_command
from .membership_gate import MembershipGate
from .anniversaries import Anniversaries
from .media_convert import convert_reply
from .group_features import activity_top, activity_top_adds, activity_stats, record_activity, record_group_event, message_kinds
from .message_style import reply_ui, format_message
from .premium_emoji import decorated_message
from .premium_pack import (parse_pack_command, parse_pack_name, build_ids,
                           restore_pack, save_pack, clear_pack)
from .buttons import handle_callback_data
from .group_panel import GroupPanel
from .panel import Panel
from .panel_base import Reply
from .registry import RESERVED_COMMANDS, Event
from .start_menu import LABELS, PAGES, SELLER, home_rows, save_link
from .engine import build_buttons
from .store import Actor, PRIVATE_START_TEXT, BUILTIN_MESSAGES
from .text import has_link, norm, render
from .tg_gateway import to_markup

log = logging.getLogger("khan_bot.handlers")


# گروه: تمام فرمان‌های ثابت انگلیسی با / ثبت می‌شوند. نام‌های متنی در
# AdvancedHandlers و BASIC_TEXT_ALIASES پشتیبانی می‌شوند.
BASIC_COMMANDS = (
    "start", "panel", "cancel", "id", "help", "rules", "warn", "emojiid",
    "setrules", "setwelcome", "group_settings", "setpack",
)
ADVANCED_COMMANDS = (
    "ban", "unban", "promote", "addadmin", "demote", "owner", "unowner", "deputy", "undeputy", "list_roles", "mute", "unmute", "lock", "unlock",
    "antispam", "antilink", "bio", "poem", "truth", "dare", "riddle", "quiz",
    "answer", "stats", "top", "advanced", "ping", "pin",
    "list_admins", "list_owners", "list_bans", "list_mutes", "list_special",
    "special_add", "special_remove", "delete", "spam", "level", "medals", "game_rank",
)
# alias اسلش انگلیسی: /game مانند /quiz و /profile مانند /id عمل می‌کند.
EXTRA_SLASH_ALIASES = {
    "game": "quiz", "profile": "profile", "commands": "advanced",
    "instructions": "advanced", "ranking": "top",
    "listadmins": "list_admins", "listowners": "list_owners",
    "listbans": "list_bans", "listmutes": "list_mutes", "listspecial": "list_special",
    "purge": "delete", "del": "delete",
}
PRIVATE_TEXT_ALIASES = {
    "پنل": "panel", "panel": "panel", "شناسه ایموجی": "emojiid", "emojiid": "emojiid",
    "لغو": "cancel", "cancel": "cancel",
    "ایدی": "id", "آیدی": "id", "id": "id",
    "شروع": "start", "شروع ربات": "start", "start": "start",
}
BASIC_TEXT_ALIASES = {
    "start": ("شروع", "شروع ربات", "start"),
    "emojiid": ("شناسه ایموجی", "آیدی ایموجی", "emojiid"),
    "help": ("کمک", "راهنما", "help"),
    "rules": ("قوانین", "rules"),
    "warn": ("اخطار", "warn"),
    "setrules": ("تنظیم قوانین", "ثبت قوانین", "setrules", "set rules"),
    "setwelcome": ("تنظیم خوش آمد", "تنظیم خوش آمدگویی", "setwelcome", "set welcome"),
    "group_settings": ("تنظیمات گروه", "group settings", "group_settings", "پنل", "panel"),
}
_BASIC_MATCHERS = sorted(
    ((norm(alias), action) for action, aliases in BASIC_TEXT_ALIASES.items() for alias in aliases),
    key=lambda item: (-len(item[0]), item[0]),
)


def parse_basic_text(text: str):
    val = norm(text)
    for alias, action in _BASIC_MATCHERS:
        if val == alias:
            return action, []
        if val.startswith(alias + " "):
            return action, val[len(alias):].strip().split()
    return None, []


class Handlers:
    def __init__(self, store, auth, engine, panel: Panel, gpanel: GroupPanel, gw):
        self.store, self.auth, self.engine, self.panel, self.gpanel, self.gw = store, auth, engine, panel, gpanel, gw
        self.anniversaries = Anniversaries(store)
        self.membership = MembershipGate(self)
        self.advanced = AdvancedHandlers(store, auth, gw)
        restore_pack(store.db)  # Keep the pack after Railway restarts.

    # ---------------------------------------------------------------- ابزار
    @staticmethod
    def actor(u) -> Actor:
        return Actor(u.id, u.full_name or str(u.id))

    @staticmethod
    def kind(chat) -> str:
        return "private" if chat.type == "private" else "group"

    def event(self, update: Update, etype="message", user=None, text=None) -> Event:
        m, chat, u = update.effective_message, update.effective_chat, user or update.effective_user
        t = m.text or m.caption or "" if text is None else text
        ents = list(m.entities or []) + list(m.caption_entities or [])
        link = any(e.type in ("url", "text_link") for e in ents) or has_link(t)
        return Event(etype, chat.id, self.kind(chat), chat.title or "", u.id, u.first_name or u.full_name or "",
                     u.username, text=t, message_id=m.message_id, has_link=link)

    async def show(self, update: Update, reply: Reply):
        chat = update.effective_chat.id
        await self.send_reply(chat, reply)

    async def send_reply(self, chat_id: int, reply: Reply, *, command_user=None):
        if reply.text:
            body = format_message(reply.text)
            if body:
                first, sep, rest = body.partition("\n")
                if first and not (first.startswith("**") and first.endswith("**")):
                    body = f"**{first}**" + (sep + rest if sep else "")
            mid = await self.gw.send_message(chat_id, body, buttons=reply.kb or None)
            if command_user is not None:
                self.store.bind_command_message(chat_id, mid, command_user)
        for o in reply.outs:
            await self.gw.send_message(chat_id, o.text, photo=o.photo, buttons=o.kb)

    def group_ok(self, chat) -> bool:
        if chat.type == "private":
            return True
        self.store.upsert_group(chat.id, chat.title or "")
        g = self.store.get_group(chat.id)
        return bool(g and g.active)

    # ---------------------------------------------------------------- حفاظت از پاسخ‌ها؛ در گروه فقط مدیر واقعی
    async def allowed_user(self, update) -> bool:
        chat, user = update.effective_chat, update.effective_user
        if not chat or not user or user.is_bot:
            return False
        if chat.type == "private":
            # استثنا: پنل خصوصی فقط برای صاحب ربات و مدیر پنل تعریف‌شده.
            return self.auth.panel_level(user.id) is not None
        if chat.type not in ("group", "supergroup") or not self.group_ok(chat):
            return False
        return await self.auth.is_group_staff(chat.id, user.id)

    def admin_command(self, func):
        async def guarded(update, ctx):
            action = func.__name__.removeprefix("cmd_")
            if action in ROLE_COMMANDS and not valid_role_args(action, ctx.args or []):
                return
            if action == "start" and update.effective_chat and update.effective_chat.type == "private":
                return await func(update, ctx)
            if await self.allowed_user(update):
                return await func(update, ctx)
        return guarded

    def ranked_command(self, func):
        async def guarded(update, ctx):
            chat = update.effective_chat
            if chat and chat.type in ("group", "supergroup"):
                if not self.group_ok(chat):
                    return
                panel_id = func.__name__ in ("cmd_id", "cmd_profile") and self.auth.panel_level(update.effective_user.id) is not None
                if not panel_id and not await self.advanced.has_group_rank(ctx, chat.id, update.effective_user.id):
                    return
            return await func(update, ctx)
        return guarded

    # ---------------------------------------------------------------- فرمان‌ها
    async def cmd_start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        if chat.type not in ("private", "group", "supergroup"):
            return
        if chat.type != "private" and not self.group_ok(chat):
            await reply_ui(update.effective_message, "⚠️ این گروه فعلاً غیرفعال است.")
            return
        res = await self.engine.show_message("start", self.event(update), reply=(chat.type != "private"))
        if not res.ok:
            log.warning("start failed: %s", res.text)
            # پیام سفارشی ممکن است پاک/غیرفعال شده باشد؛ یک پاسخ پیش‌فرض بده.
            await reply_ui(update.effective_message, 
                "🤖 سلام! برای محافظت و سرگرمی در گروه فعالیت می‌کنم.\n"
                "برای دیدن راهنما بنویس «کاربرد»."
            )

    async def cmd_panel(self, update: Update, ctx):
        if update.effective_chat.type != "private":
            return await self.cmd_group_settings(update, ctx)
        await self.show(update, await self.panel.open(self.actor(update.effective_user)))

    async def cmd_cancel(self, update: Update, ctx):
        if update.effective_chat.type == "private":
            await self.show(update, await self.panel.cancel(self.actor(update.effective_user)))

    async def cmd_setpack(self, update: Update, ctx):
        """The bot owner can apply one entire Telegram Premium emoji pack."""
        m = update.effective_message
        if not m or not self.auth.is_owner(update.effective_user.id):
            return
        text = m.text or ""
        arg = parse_pack_command(text)
        if arg is None:
            # Slash command: /setpack URL (or /setpack off).
            arg = " ".join(getattr(ctx, "args", None) or []).strip()
        if not arg:
            current = restore_pack(self.store.db)
            status = f"پک فعلی: {current}" if current else "هنوز پک تنظیم نشده است."
            await reply_ui(m, status + "\nبرای انتخاب: پک ایموجی https://t.me/addemoji/PACK_NAME\nبرای حذف: پک ایموجی خاموش")
            return
        if arg.lower() in ("خاموش", "حذف", "off", "remove"):
            clear_pack(self.store.db)
            await reply_ui(m, "✅ پک ایموجی برداشته شد.")
            return
        try:
            name = parse_pack_name(arg)
            pack = await ctx.bot.get_sticker_set(name)
            ids = build_ids(pack)
        except ValueError as e:
            await reply_ui(m, f"⚠️ {e}")
            return
        except TelegramError as e:
            log.warning("emoji pack lookup failed: %s", e)
            await reply_ui(m, "⚠️ پک ایموجی پیدا نشد یا تلگرام پاسخ نداد. لینک پک را بررسی کن.")
            return
        save_pack(self.store.db, name, ids)
        await reply_ui(m, f"✅ پک ایموجی «{name}» فعال شد.")

    async def cmd_emojiid(self, update: Update, ctx):
        """Get actual Custom Emoji IDs by replying to a Premium emoji message."""
        m = update.effective_message
        ref = getattr(m, "reply_to_message", None)
        if not ref:
            await reply_ui(m, "روی پیام حاوی ایموجی Premium ریپلای کن و «شناسه ایموجی» بنویس.")
            return
        found = []
        for ent in list(getattr(ref, "entities", None) or []) + list(getattr(ref, "caption_entities", None) or []):
            if str(getattr(ent, "type", "")).lower() == "custom_emoji":
                eid = str(getattr(ent, "custom_emoji_id", "") or "")
                if eid.isdecimal() and eid not in found:
                    found.append(eid)
        if not found:
            await reply_ui(m, "در پیام ریپلای‌شده ایموجی Premium پیدا نشد. یک ایموجی سفارشی واقعی بفرست.")
            return
        await reply_ui(m, "شناسه‌های ایموجی Premium:\n" + "\n".join(found[:20]))

    async def cmd_id(self, update: Update, ctx):
        if update.effective_chat.type == "private":
            if not await self.allowed_user(update):
                return
            user_id = str(update.effective_user.id)
            title = "\nمقام : مالک ربات" if self.auth.panel_level(update.effective_user.id) is not None else ""
            await self.gw.send_message(update.effective_chat.id, f"🆔 آیدی عددی شما: {user_id}{title}",
                buttons=[[{"text": "📋 کاپی آیدی", "copy_text": user_id}]])
            return
        await self.advanced.cmd_profile(update, ctx)

    async def _simple(self, update: Update, key: str, feature: str = None):
        chat = update.effective_chat
        if chat.type == "channel" or not self.group_ok(chat):
            return
        if chat.type != "private" and feature and not self.store.feature_enabled(chat.id, feature):
            return
        await self.engine.show_message(key, self.event(update), reply=True)

    async def cmd_help(self, update, ctx):
        await self._simple(update, "help")

    async def cmd_rules(self, update, ctx):
        await self._simple(update, "rules", "rules_cmd")

    async def cmd_warn(self, update: Update, ctx):
        chat, m = update.effective_chat, update.effective_message
        if chat.type == "private" or not self.group_ok(chat):
            return
        if not self.store.feature_enabled(chat.id, "warn"):
            return
        if not await self.auth.is_group_staff(chat.id, update.effective_user.id):
            await reply_ui(m, "فقط مدیران گروه می‌توانند اخطار بدهند.")
            return
        if not m.reply_to_message or m.reply_to_message.from_user.is_bot:
            await reply_ui(m, "برای اخطار دادن، روی پیام کاربر ریپلای کنید و /warn بفرستید.")
            return
        target = m.reply_to_message.from_user
        ev = Event("message", chat.id, "group", chat.title or "", target.id, target.first_name or "", target.username,
                   text="", message_id=m.reply_to_message.message_id)
        res = await self.engine.warn(ev)
        if not res.ok:
            await reply_ui(m, "❌ " + res.text)

    async def _setmsg(self, update: Update, key: str, value_override=None):
        chat, m = update.effective_chat, update.effective_message
        if chat.type == "private":
            return
        command_text = m.text or m.caption or ""
        text = command_text.split(None, 1)
        value = value_override if value_override is not None else (text[1] if len(text) > 1 else "")
        photo = None
        replace_photo = False
        replied = getattr(m, "reply_to_message", None)
        if key == "welcome" and not value and replied:
            value = replied.text or replied.caption or ""
            photos = getattr(replied, "photo", None) or []
            photo = photos[-1].file_id if photos else None
            replace_photo = True
            if not value and not photo:
                await reply_ui(m, "روی پیام متنی یا عکس ریپلای کن و «تنظیم خوش آمد» را بفرست.")
                return
        out = await self.gpanel.set_message(chat.id, self.actor(update.effective_user), key, value,
                                            photo=photo, replace_photo=replace_photo)
        await reply_ui(m, out)

    async def cmd_setrules(self, update, ctx):
        await self._setmsg(update, "rules")

    async def cmd_setwelcome(self, update, ctx):
        await self._setmsg(update, "welcome")

    async def cmd_group_settings(self, update: Update, ctx):
        chat = update.effective_chat
        if chat.type == "private" or not self.group_ok(chat):
            return
        r = await self.gpanel.open(chat.id, self.actor(update.effective_user))
        if r.alert:
            await reply_ui(update.effective_message, r.alert)
        else:
            await self.send_reply(chat.id, r, command_user=update.effective_user.id)

    # ---------------------------------------------------------------- فعالیت گروه (پیام‌ها و فرمان‌ها، فقط یک بار)
    async def on_activity(self, update: Update, ctx):
        m, chat, u = update.effective_message, update.effective_chat, update.effective_user
        if not m or not chat or not u or u.is_bot or chat.type not in ("group", "supergroup"):
            return
        if not self.group_ok(chat):
            await self._notify_pending_access(chat)
            return
        with self.store.db.tx():
            record_activity(self.store, chat.id, u.id, u.full_name or str(u.id), u.username or "",
                            timestamp=int(m.date.timestamp()) if m.date else None, kinds=message_kinds(m))
            self.advanced.extras.record(chat.id, m.message_id, int(m.date.timestamp()))

        # Inspect even messages beginning with a slash command before dispatch.
        if await self.advanced.inspect(update, ctx):
            raise ApplicationHandlerStop

    async def maybe_basic_group_text(self, update, ctx) -> bool:
        """فرمان‌های عمومی گروه به فارسی یا انگلیسیِ بدون اسلش."""
        action, args = parse_basic_text(update.effective_message.text or "")
        if not action:
            return False
        if action in ("setrules", "setwelcome"):
            key = "rules" if action == "setrules" else "welcome"
            await self._setmsg(update, key, " ".join(args))
        else:
            await getattr(self, "cmd_" + action)(update, ctx)
        return True

    # ---------------------------------------------------------------- پیام‌های عادی
    async def timed_admin_access(self, update, ctx, command):
        if not self.auth.is_owner(update.effective_user.id):
            return
        chat, message = update.effective_chat, update.effective_message
        if command == "ادمین نباش":
            with self.store.db.tx():
                self.store.upsert_group(chat.id, chat.title or "")
                self.store.set_group_access(chat.id, "denied", self.actor(update.effective_user))
            await reply_ui(message, "✅ دسترسی این گروه به ربات غیرفعال شد.")
            return
        match = re.fullmatch(r"ادمین شو (1[0-2]|[1-9]) ماه", command)
        if not match:
            await reply_ui(message, "مدت را از ۱ تا ۱۲ ماه بنویس. نمونه: ادمین شو ۳ ماه")
            return
        try:
            member = await ctx.bot.get_chat_member(chat.id, ctx.bot.id)
        except TelegramError:
            await reply_ui(message, "بررسی مقام ربات ممکن نشد. دوباره امتحان کن.")
            return
        if member.status != "administrator":
            await reply_ui(message, "ربات هنوز مدیر این گروه نیست.")
            return
        months = int(match.group(1))
        zone = timezone(timedelta(minutes=self.store.tz))
        today = datetime.fromtimestamp(self.store.now(), zone).date()
        year_offset, month_index = divmod(today.month - 1 + months, 12)
        year, month = today.year + year_offset, month_index + 1
        end = today.replace(year=year, month=month, day=min(today.day, monthrange(year, month)[1]))
        with self.store.db.tx():
            self.store.upsert_group(chat.id, chat.title or "")
            self.store.set_group_access(chat.id, "approved", self.actor(update.effective_user), (end - today).days)
        await reply_ui(message, f"✅ مدیریت ربات برای {months} ماه از امروز فعال شد.\n📅 تاریخ پایان (میلادی): {end}")

    async def set_admin_title(self, update, ctx):
        chat, msg, user = update.effective_chat, update.effective_message, update.effective_user
        words = msg.text.strip().split(maxsplit=2)
        title = words[2].strip() if len(words) == 3 else ""
        if not 1 <= len(title) <= 16 or len(title.splitlines()) != 1:
            await reply_ui(msg, "عنوان را تا ۱۶ حرف بنویس. نمونه: تنظیم عنوان خان")
            return
        if chat.type != "supergroup":
            await reply_ui(msg, "تنظیم عنوان در سوپرگروه قابل استفاده است.")
            return
        try:
            caller = await ctx.bot.get_chat_member(chat.id, user.id)
            if caller.status not in ("administrator", "creator", "owner"):
                return
            replied = msg.reply_to_message
            if replied and (replied.sender_chat or not replied.from_user):
                await reply_ui(msg, "روی پیام شخصیِ مدیر مورد نظر ریپلای کن.")
                return
            target = replied.from_user if replied else user
            member = caller if target.id == user.id else await ctx.bot.get_chat_member(chat.id, target.id)
            if member.status != "administrator" or not member.can_be_edited:
                await reply_ui(msg, "ربات اجازهٔ تغییر عنوان این مدیر را ندارد.")
                return
            changed = await ctx.bot.set_chat_administrator_custom_title(
                chat_id=chat.id, user_id=target.id, custom_title=title)
        except BadRequest:
            await reply_ui(msg, "عنوان تغییر نکرد. یک عنوان ساده و بدون ایموجی امتحان کن.")
            return
        except TelegramError:
            await reply_ui(msg, "عنوان تغییر نکرد. دوباره امتحان کن.")
            return
        await reply_ui(msg, "✅ عنوان تغییر کرد." if changed else "عنوان تغییر نکرد.")

    async def on_message(self, update: Update, ctx):
        m, chat, u = update.effective_message, update.effective_chat, update.effective_user
        if not m or not u or u.is_bot or chat.type == "channel":
            return
        text = m.text or m.caption or ""
        first = text.split(None, 1)[0].lstrip("/").split("@")[0].lower() if text.startswith("/") else ""
        if first in RESERVED_COMMANDS or first in BASIC_COMMANDS or first in ADVANCED_COMMANDS or first in EXTRA_SLASH_ALIASES:
            return
        if chat.type in ("group", "supergroup"):
            command = norm(m.text or "")
            if command == "خروج ربات":
                if self.auth.is_owner(u.id):
                    try:
                        await ctx.bot.leave_chat(chat.id)
                    except TelegramError:
                        await reply_ui(m, "⚠️ خروج ربات انجام نشد. دوباره امتحان کن.")
                    else:
                        self.store.set_present(chat.id, False)
                return
            if command == "ادمین نباش" or re.fullmatch(r"ادمین شو(?: [0-9]+(?: ماه)?)?", command):
                await self.timed_admin_access(update, ctx, command)
                return
        # Owner may set the global Premium pack from private chat.
        if chat.type == "private" and parse_pack_command(text) is not None:
            await self.cmd_setpack(update, ctx)
            return
        if chat.type == "private":
            if not await self.allowed_user(update):
                return
            if self.auth.is_owner(u.id):
                result = save_link(self.store, self.actor(u), text)
                if result:
                    await reply_ui(m, result)
                    return
            private_command = PRIVATE_TEXT_ALIASES.get(norm(text))
            if private_command:
                await getattr(self, "cmd_" + private_command)(update, ctx)
                return
            photo = m.photo[-1].file_id if m.photo else None
            fwd = None
            origin = getattr(m, "forward_origin", None)
            if origin is not None and getattr(origin, "sender_user", None):
                fwd = origin.sender_user.id
            reply = await self.panel.text_input(self.actor(u), text or None, photo, fwd)
            if reply is not None:
                await self.send_reply(chat.id, reply)
                return
        elif not self.group_ok(chat):
            return
        else:
            # Keep identity lookup independent of activity statistics.
            import time
            now = int(time.time())
            replied = getattr(m, "reply_to_message", None)
            if replied and replied.from_user:
                member = replied.from_user
                self.store.db.execute(
                    "INSERT INTO member_profiles(chat_id,user_id,name,username,first_seen,last_seen) "
                    "VALUES(?,?,?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET "
                    "name=excluded.name,username=excluded.username,last_seen=excluded.last_seen",
                    (chat.id, member.id, member.full_name[:80], member.username or "", now, now))
            command = norm(m.text or "")
            if command in ("آیدی کارت", "ایدی کارت", "کارت آیدی", "کارت ایدی", "ایدی", "آیدی", "id", "profile", "پروفایل", "آیدی عددی"):
                if self.auth.panel_level(u.id) is not None or await self.advanced.has_group_rank(ctx, chat.id, u.id):
                    await self.advanced.cmd_profile(update, ctx)
                return
            if not await self.advanced.has_group_rank(ctx, chat.id, u.id):
                return
            if command == "تنظیم عنوان" or command.startswith("تنظیم عنوان "):
                await self.set_admin_title(update, ctx)
                return
            if command == "تاریخ ساخت گروه":
                await self.anniversaries.status(update, ctx)
                return
            if command in ("کاربرد", "کابرد"):
                await self.advanced.cmd_advanced(update, ctx)
                return
            if command in ("پینگ", "پنگ", "ping"):
                await self.advanced.cmd_ping(update, ctx)
                return
            if command in ("آمار", "stats"):
                await self.advanced.cmd_stats(update, ctx)
                return
            if command in ("پین", "pin"):
                await self.advanced.cmd_pin(update, ctx)
                return
            reply_to_riddle = (replied and replied.from_user and replied.from_user.id == ctx.bot.id
                               and "چیستان:" in (replied.text or "").split("\n", 1)[0])
            if command and (reply_to_riddle or command.split()[0] in ("جواب", "answer")):
                await self.advanced.cmd_answer(update, ctx)
                return
            if command in ("به استیکر", "به عکس"):
                await convert_reply(m, command)
                return
            if command == "ربات":
                replies = ("آنلاین هستم 🟢", "بفرما نفسم 💛", "بنال میدمال 😂")
                index = ctx.chat_data.get("bot_call_index", 0)
                await reply_ui(m, replies[index], do_quote=True)
                ctx.chat_data["bot_call_index"] = (index + 1) % len(replies)
                return
            if norm(text) in ("نجوا", "whisper"):
                await self.advanced.extras.whisper_help(update, ctx)
                return
            if command and not command.startswith("/"):
                def reserved(name):
                    return (parse_group_text(name)[0] or parse_basic_text(name)[0]
                            or parse_pack_command(name) is not None
                            or name in ("ربات", "نجوا", "whisper", "به عکس", "به استیکر"))
                sets_other_nickname = (
                    (command == "تنظیم لقب" or command.startswith("تنظیم لقب "))
                    and m.reply_to_message is not None
                )
                can_set_other = sets_other_nickname and await self.auth.is_group_staff(chat.id, u.id)
                if await handle_member_command(self.store, m, chat.id, u.id, command, reserved,
                                               can_set_other_nickname=can_set_other):
                    return
            # تنها فرمان ادمین واقعی اجرا می‌شود، بدون هیچ پاسخ به عضو عادی.
            if not await self.allowed_user(update):
                return
            # Group messages remain subject to anti-spam inspection above.
            if parse_pack_command(text) is not None:
                await self.cmd_setpack(update, ctx)
                return
            if await self.advanced.maybe_persian(update, ctx):
                return
            if await self.maybe_basic_group_text(update, ctx):
                return
        if chat.type == "private" and not await self.allowed_user(update):
            return
        if not text:
            return
        await self.engine.run(self.event(update))

    async def on_service(self, update: Update, ctx):
        chat, m = update.effective_chat, update.effective_message
        if chat.type == "private" or not self.group_ok(chat):
            return
        actor = getattr(m, "from_user", None)
        timestamp = int(m.date.timestamp()) if m.date else None
        for member in (getattr(m, "new_chat_members", None) or []):
            if getattr(member, "is_bot", False):
                continue
            record_group_event(self.store, chat.id, member.id, "joined",
                               name=member.full_name or str(member.id), username=member.username or "",
                               timestamp=timestamp)
            welcome_event = Event(
                "member_join", chat.id, "group", chat.title or "", member.id,
                member.first_name or member.full_name or "دوست", member.username,
                message_id=m.message_id,
            )
            await self.engine.welcome(welcome_event)
            if actor and not actor.is_bot and actor.id != member.id:
                record_group_event(self.store, chat.id, actor.id, "add",
                                   name=actor.full_name or str(actor.id), username=actor.username or "",
                                   timestamp=timestamp)
        member = getattr(m, "left_chat_member", None)
        if member and not getattr(member, "is_bot", False):
            kind = "kicked" if actor and actor.id != member.id else "left"
            record_group_event(self.store, chat.id, member.id, kind,
                               name=member.full_name or str(member.id), username=member.username or "",
                               timestamp=timestamp)
        # گروه فقط پاسخ مدیران را می‌دهد، پس پیام خوش‌آمدگویی خودکار برای اعضا غیرفعال است.
        if self.store.feature_enabled(chat.id, "clean_service"):
            try:
                perms = await self.gw.bot_permissions(chat.id)
                if perms.can_delete:
                    await self.gw.delete_message(chat.id, m.message_id)
            except Exception as e:   # خطا نباید ربات را از کار بیندازد
                log.info("پاک‌کردن پیام سیستمی نشد: %s", e)

    async def _notify_pending_access(self, chat):
        group = self.store.get_group(chat.id)
        if not group or group.access_status != "pending" or group.access_notified:
            return
        try:
            await self.gw.send_message(
                self.auth.owner_id,
                f"🔐 درخواست دسترسی گروه «{group.title or chat.id}»\\n"
                "آیا اجازه می‌دهید این گروه از ربات شما استفاده کند؟",
                buttons=[[{"text": "🔎 بررسی درخواست", "data": f"p:as:{chat.id}"}]],
            )
            self.store.mark_access_notified(chat.id)
        except Exception as e:
            log.info("ارسال درخواست دسترسی به صاحب ربات نشد: %s", type(e).__name__)

    async def on_my_member(self, update: Update, ctx):
        c = update.my_chat_member
        if c.chat.type in ("group", "supergroup"):
            if c.new_chat_member.status in ("member", "administrator"):
                self.store.upsert_group(c.chat.id, c.chat.title or "")
                if c.old_chat_member.status in ("left", "kicked"):
                    actor = c.from_user
                    name = escape(actor.full_name)
                    try:
                        await ctx.bot.send_message(
                            chat_id=c.chat.id,
                            text=f'<a href="tg://user?id={actor.id}">{name}</a>، '
                                 "برای خرید ربات لطفاً با سازندهٔ ربات ارتباط بگیرید.",
                            parse_mode="HTML",
                            reply_markup=to_markup([[{
                                "text": "💬 تماس با سازنده", "url": SELLER, "style": "primary",
                            }]]),
                        )
                    except TelegramError:
                        log.warning("Could not send group purchase notice in %s", c.chat.id)
                await self._notify_pending_access(c.chat)
            else:
                self.store.set_present(c.chat.id, False)

    # ---------------------------------------------------------------- دکمه‌ها
    async def start_page(self, q, lang, page):
        if not q.message or q.message.chat.type != "private" or lang not in PAGES:
            await q.answer()
            return
        labels = LABELS[lang]
        if page in ("channel", "support"):
            url = self.store.get(None, "start." + page)
            if not url:
                note = "لینک هنوز اضافه نشده است." if lang == "fa" else "This link has not been added yet."
                await q.answer(note, show_alert=True)
                return
            body = labels[page]
            rows = [[{"text": labels[page], "url": url}]]
        elif page == "home":
            msg, _ = self.store.resolve_message("start", None)
            name = q.from_user.first_name or "دوست"
            if lang == "fa":
                template = PRIVATE_START_TEXT if msg.text == BUILTIN_MESSAGES["start"][1] else msg.text
                event = self.event_from_start_user(q.from_user)
                body = render(template, self.engine.values(event))
            else:
                body = f"🌟 Welcome, {name}!\n\nManage your Telegram group with Khan. Explore moderation tools, member activity and games, or contact the creator about access for your group."
            rows = home_rows(self.store, lang) + (build_buttons(msg) or [])
        elif page in PAGES[lang]:
            body = labels[page] + "\n\n" + PAGES[lang][page]
            rows = [[{"text": labels["buy"], "url": SELLER}]]
        else:
            await q.answer()
            return
        if page != "home":
            rows.append([{"text": labels["back"], "data": f"start:{lang}:home"}])
        await q.answer()
        if q.message.photo:
            await self.gw.send_message(q.message.chat.id, body, buttons=rows)
        else:
            try:
                await q.edit_message_text(body, reply_markup=to_markup(rows))
            except BadRequest as error:
                if "message is not modified" not in str(error).lower():
                    raise

    @staticmethod
    def event_from_start_user(user):
        return Event("message", user.id, "private", "", user.id, user.first_name or user.full_name,
                     user.username)

    async def management_action(self, update, ctx, action):
        q = update.callback_query
        if not await self.allowed_user(update):
            await q.answer()
            return
        commands = {
            "admins": self.advanced.cmd_list_admins, "owners": self.advanced.cmd_list_owners,
            "bans": self.advanced.cmd_list_bans, "mutes": self.advanced.cmd_list_mutes,
            "special": self.advanced.cmd_list_special, "invite": self.advanced.cmd_invite_panel,
            "rules": self.cmd_rules,
        }
        await q.answer()
        if action in commands:
            await commands[action](update, ctx)
            return
        cid = q.message.chat.id
        if action in ("chat", "adds"):
            rows = (activity_top if action == "chat" else activity_top_adds)(self.store, cid)
            title = "آمار چت" if action == "chat" else "آمار ادد"
            lines = [f"{r['name'] or r['user_id']} • {r['count']}" for r in rows]
        elif action in ("tags", "staff"):
            members = await ctx.bot.get_chat_administrators(cid)
            title = "تگ مدیران گروه" if action == "tags" else "فعالیت مدیران"
            if action == "tags":
                lines = [f"@{m.user.username}" if m.user.username else f"{m.user.full_name} • {m.user.id}" for m in members]
            else:
                lines = [f"{m.user.full_name} • {activity_stats(self.store, cid, m.user.id)[0]} پیام امروز" for m in members]
        elif action == "warns":
            title = "اخطار اعضا"
            rows = self.store.db.all(
                "SELECT user_id,count FROM warns WHERE chat_id=? AND count>0 ORDER BY count DESC,user_id LIMIT 60", (cid,))
            lines = [f"{r['user_id']} • {r['count']} اخطار" for r in rows]
        elif action == "permissions":
            perms = await self.gw.bot_permissions(cid)
            title = "مجوزهای ربات"
            lines = [f"{'✅' if enabled else '⛔'} {label}" for label, enabled in
                     (("مدیریت گروه", perms.is_admin), ("حذف پیام", perms.can_delete),
                      ("محدودکردن اعضا", perms.can_restrict))]
        else:
            return
        await reply_ui(q.message, (title + "\n\n" + ("\n".join(lines) or "هنوز موردی ثبت نشده است."))[:3950])

    async def on_callback(self, update: Update, ctx):
        q = update.callback_query
        data, u, msg = q.data or "", q.from_user, q.message
        if data.startswith("start:"):
            lang, _, page = data[6:].partition(":")
            await self.start_page(q, lang, page)
            return
        if msg and msg.chat.type in ("group", "supergroup") and u:
            if data != "join:check" and not await self.advanced.has_group_rank(ctx, msg.chat.id, u.id):
                await q.answer()
                return
            if data.startswith(("g:", "join:", "kh:", "bt:", "next:")) and data != "join:check":
                if not self.store.owns_command_message(msg.chat.id, msg.message_id, u.id):
                    await q.answer("برای استفاده از این دکمه، خودت دستور را بفرست.", show_alert=True)
                    return
        if data.startswith(("next:quiz", "next:riddle")):
            await self.advanced.next_question(update, ctx)
            return
        if data.startswith("guide:"):
            await self.advanced.guide_callback(update, ctx)
            return
        if data.startswith("join:"):
            await self.membership.callback(update, ctx)
            return
        if data.startswith("admins:"):
            await self.advanced.lists.admin_navigation(update, ctx, self.auth)
            return
        if data.startswith("roster:"):
            await self.advanced.lists.private_roster(update, ctx)
            return
        if data.startswith("invite:"):
            await self.advanced.invite_callback(update, ctx)
            return
        if data.startswith("ws:"):
            await self.advanced.extras.on_whisper_click(update, ctx)
            return
        if not await self.allowed_user(update):
            await q.answer()  # خاتمهٔ انیمیشن دکمه بدون هیچ پاسخ عمومی
            return
        if data.startswith("kh:"):
            await q.answer()
            if not msg or msg.chat.type not in ("group", "supergroup"):
                return
            code = data[3:]
            if code == "bio":
                await self.advanced.cmd_bio(update, ctx)
            elif code == "quiz":
                await self.advanced.cmd_quiz(update, ctx)
            elif code == "stats":
                await self.advanced.cmd_stats(update, ctx)
            elif code == "top":
                await self.advanced.cmd_top(update, ctx)
            elif code == "instructions":
                await self.advanced.cmd_advanced(update, ctx)
            elif code == "lockhelp":
                await reply_ui(msg, "🔒 قفل گروه: «قفل گروه»\n🔓 رفع قفل: «رفع قفل»")
            elif code == "promotehelp":
                await reply_ui(msg, "👑 ترتیب: مالک اصلی ← معاون ← مالک افتخاری ← مدیر ← ویژه.\n"
                               "🔰 فقط مالک اصلی می‌تواند یک «معاون» تعیین کند.\n"
                               "معاون می‌تواند «مالک»، «رفع مالک»، «ترفیع»، «ویژه کن» و «رفع ویژه» را اجرا کند.\n"
                               "«عزل» ادمین را به عضو عادی برمی‌گرداند؛ مالک واقعی تلگرام قابل عزل نیست.")
            return
        if data.startswith("p:"):
            if not msg or msg.chat.type != "private":
                await q.answer("پنل فقط در چت خصوصی کار می‌کند.", show_alert=True)
                return
            reply = await self.panel.callback(self.actor(u), data)
        elif data.startswith("g:"):
            if not msg:
                await q.answer()
                return
            prefix = f"g:{msg.chat.id}:run:"
            if data.startswith(prefix):
                await self.management_action(update, ctx, data[len(prefix):])
                return
            reply = await self.gpanel.callback(msg.chat.id, self.actor(u), data)
            if reply.delete_message:
                try:
                    await msg.delete()
                except TelegramError as exc:
                    if "message to delete not found" not in str(exc).lower():
                        await q.answer("پاک‌کردن پیام پنل انجام نشد.", show_alert=True)
                        return
                await q.answer()
                return
        elif data.startswith("bt:"):
            chat = msg.chat
            res = await handle_callback_data(self.engine, data, u.id, u.first_name or "", u.username, chat.id,
                                             self.kind(chat), chat.title or "", msg.message_id)
            await q.answer(res.alert, show_alert=bool(res.alert) and len(res.alert) > 60)
            return
        else:
            await q.answer()
            return
        await q.answer(reply.alert, show_alert=bool(reply.alert)) if reply.alert else await q.answer()
        if reply.text:
            try:
                out, premium_kwargs = decorated_message(format_message(reply.text))
                await q.edit_message_text(out, reply_markup=to_markup(reply.kb), **premium_kwargs)
            except BadRequest as e:
                if "not modified" not in str(e).lower():
                    raise
            except TelegramError:
                log.exception("ویرایش پیام پنل")
        for o in reply.outs:
            await self.gw.send_message(msg.chat.id, o.text, photo=o.photo, buttons=o.kb)

    async def on_error(self, update, ctx: ContextTypes.DEFAULT_TYPE):
        detail = re.sub(r"\d{5,}:[A-Za-z0-9_-]+", "[REDACTED]", str(ctx.error))
        log.error("خطای کنترل‌نشده: %s: %s", type(ctx.error).__name__, detail[:500])
        if isinstance(update, Update) and update.effective_message and update.effective_user:
            try:
                if await self.allowed_user(update):
                    await update.effective_message.reply_text("⚠️ فرمان انجام نشد. کمی بعد دوباره امتحان کن.")
            except Exception:
                log.warning("Unable to send command error notice")

    # ---------------------------------------------------------------- ثبت
    def register(self, app: Application):
        app.add_handler(MessageHandler(filters.ChatType.GROUPS & (filters.StatusUpdate.ALL | filters.REPLY),
                                       self.anniversaries.observe), group=-3)
        app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL,
                                       self.membership.check_message), group=-2)
        for name in BASIC_COMMANDS:
            handler = getattr(self, "cmd_" + name)
            app.add_handler(CommandHandler(name, self.ranked_command(handler) if name == "id" else self.admin_command(handler)))
        for name in ADVANCED_COMMANDS:
            handler = getattr(self.advanced, "cmd_" + name)
            app.add_handler(CommandHandler(name, self.ranked_command(handler) if name in ("answer", "stats", "ping") else self.admin_command(handler)))
        for alias, target in EXTRA_SLASH_ALIASES.items():
            handler = getattr(self.advanced, "cmd_" + target)
            app.add_handler(CommandHandler(alias, self.ranked_command(handler) if target == "profile" else self.admin_command(handler)))
        # group=-1 باعث می‌شود فرمان‌هایی که در گروه اجرا می‌شوند نیز در آمار حساب شوند.
        app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL,
                                       self.on_activity), group=-1)
        app.add_handler(CommandHandler("whisper", self.ranked_command(self.advanced.extras.whisper_help)))
        app.add_handler(InlineQueryHandler(self.advanced.extras.on_inline_query))
        app.add_handler(CallbackQueryHandler(self.on_callback))
        app.add_handler(ChatMemberHandler(self.on_my_member, ChatMemberHandler.MY_CHAT_MEMBER))
        app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS | filters.StatusUpdate.LEFT_CHAT_MEMBER,
                                       self.on_service))
        # همهٔ پیام‌ها: استیکر، GIF و فایل هم برای تشخیص سیل پیام شمرده می‌شوند.
        app.add_handler(MessageHandler(filters.ALL & ~filters.StatusUpdate.ALL,
                                       self.on_message), group=1)
        app.add_error_handler(self.on_error)
