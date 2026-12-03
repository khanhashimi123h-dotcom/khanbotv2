"""مدیریت و سرگرمی گروه؛ تمام عملیات حساس نیازمند مجوز است."""
from __future__ import annotations

import re
import inspect as _inspect
import logging
import secrets
from html import escape
import time
from datetime import datetime, timedelta, timezone

from telegram import ChatPermissions, CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, TelegramError

from .content_locks import matching_locks
from .group_features import (GroupFun, SpamGuard, activity_stats, activity_top, activity_details,
                             group_activity_total, group_activity_user_stats, group_activity_kinds,
                             activity_top_adds, activity_rank)
from .group_lists import GroupLists
from .admin_guide import TOPICS, guide_page
from .group_extras import GroupExtras
from .group_bios import next_bio, themed_bio
from .message_style import reply_ui, bold_ui
from .store import Actor, k_enabled
from .text import has_link, norm

log = logging.getLogger("khan_bot.advanced")
PERMISSION_KEYS = (
    "can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos",
    "can_send_videos", "can_send_video_notes", "can_send_voice_notes", "can_send_polls",
    "can_send_other_messages", "can_add_web_page_previews", "can_change_info",
    "can_invite_users", "can_pin_messages", "can_manage_topics",
)


# نام‌های هم‌ارز فارسی و انگلیسیِ فرمان‌های گروه.
# فرمان‌های اسلش تلگرام فقط با حروف انگلیسی ثبت می‌شوند؛ فارسی بدون / است.
GROUP_TEXT_ALIASES = {
    "invite_panel": ("لینک",),
    "ban": ("بن", "مسدود", "ban"),
    "unban": ("رفع بن", "آن بن", "انبن", "رفع مسدودیت", "unban"),
    "promote": ("ادمین", "ادمین کن", "مدیر کن", "ترفیع", "promote"),
    "addadmin": ("افزودن ادمین", "addadmin"),
    "demote": ("عزل", "عزل ادمین", "عزل مدیر", "demote"),
    "owner": ("مالک", "owner"),
    "unowner": ("رفع مالک", "سلب مالک", "unowner", "remove owner"),
    "deputy": ("معاون", "معاون کن", "deputy", "set deputy"),
    "undeputy": ("رفع معاون", "عزل معاون", "undeputy", "remove deputy"),
    "list_roles": ("لیست مقام ها", "لیست مقام‌ها", "مقام ها", "مقام‌ها", "list roles", "list_roles", "roles"),
    "mute": ("سکوت", "mute"),
    "unmute": ("رفع سکوت", "unmute"),
    "lock": ("قفل", "قفل گروه", "lock", "lock group"),
    "unlock": ("باز کردن گروه", "باز گروه", "رفع قفل", "unlock", "unlock group"),
    "antispam": ("ضد اسپم", "antispam", "anti spam"),
    "antilink": ("قفل لینک", "باز کردن لینک", "antilink", "anti link"),
    "daily_challenge": ("چالش روزانه",),
    "level": ("لول", "سطح", "level"),
    "medals": ("مدال", "افتخارات", "medals"),
    "game_rank": ("رتبه بازی", "جدول بازی", "game_rank"),
    "bio": ("بیو", "بیوگرافی", "bio"),
    "poem": ("شعر", "شعر بگو", "poem"),
    "truth": ("حقیقت", "truth"),
    "dare": ("جرئت", "dare"),
    "riddle": ("چیستان", "معما", "riddle"),
    "quiz": ("سرگرمی", "مسابقه", "game", "quiz"),
    "answer": ("جواب", "answer"),
    "stats": ("آمار", "stats"),
    "top": ("رتبه بندی", "برترین ها", "top", "ranking"),
    "profile": ("آیدی کارت", "ایدی کارت", "کارت آیدی", "کارت ایدی", "ایدی", "آیدی", "آیدی عددی", "پروفایل", "id", "profile"),
    "advanced": ("راهنمای ربات", "کاربرد", "کابرد", "advanced", "commands", "instructions"),
    "list_admins": ("لیست ادمین ها", "لیست ادمین‌ها", "لیست ادمین", "لیست مدیران", "list admins", "list_admins"),
    "list_owners": ("لیست مالکان", "لیست مالک ها", "لیست مالک", "لیست مالکین", "list owners", "list_owners"),
    "list_bans": ("لیست بن ها", "لیست بن‌ها", "لیست مسدودین", "لیست بن", "list bans", "list_bans"),
    "list_mutes": ("لیست سکوت ها", "لیست سکوت‌ها", "لیست میوت", "لیست سکوت", "list mutes", "list_mutes"),
    "list_special": ("لیست اعضای ویژه", "لیست ویژه ها", "لیست ویژه", "list special", "list_special"),
    "special_add": ("ویژه", "ویژه کن", "special add", "special_add"),
    "special_remove": ("رفع ویژه", "special remove", "special_remove"),
    "pin": ("پین", "pin"),
    "ping": ("پینگ", "پنگ", "ping"),
    "delete": ("حذف", "delete", "purge", "del"),
    "spam": ("اسپم", "spam"),
}

# نام‌های طولانی‌تر باید اول بررسی شوند؛ «قفل لینک» نباید «قفل گروه» اجرا کند.
_GROUP_ALIASES = sorted(
    ((norm(alias), action) for action, names in GROUP_TEXT_ALIASES.items() for alias in names),
    key=lambda item: (-len(item[0]), item[0]),
)


ROLE_COMMANDS = {"addadmin", "promote", "demote", "owner", "unowner", "deputy", "undeputy", "special_add", "special_remove"}


def valid_role_args(action, args):
    if not args:
        return True
    if action == "promote" and len(args) == 2 and norm(args[1]) == "روز":
        return bool(re.fullmatch(r"[0-9]{1,3}", norm(args[0])))
    if action in {"special_add", "special_remove"} or len(args) != 1:
        return False
    return bool(re.fullmatch(r"@[a-zA-Z0-9_]{1,32}|[1-9][0-9]{0,15}", norm(args[0])))


def parse_group_text(text: str):
    """یک فرمان بدون اسلش و آرگومان‌هایش را تشخیص می‌دهد؛ خروجیِ نامعتبر None است."""
    value = norm(text)
    for alias, action in _GROUP_ALIASES:
        if value == alias:
            return action, [], alias
        if value.startswith(alias + " "):
            args = value[len(alias):].strip().split()
            if action in ROLE_COMMANDS and not valid_role_args(action, args):
                return None, [], None
            return action, args, alias
    return None, [], None


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """Convert a Gregorian date to the Solar Hijri calendar without extra packages."""
    month_days = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gy0, gm0, gd0 = gy - 1600, gm - 1, gd - 1
    days = 365 * gy0 + (gy0 + 3) // 4 - (gy0 + 99) // 100 + (gy0 + 399) // 400
    days += sum(month_days[:gm0]) + gd0
    if gm0 > 1 and (gy % 4 == 0 and (gy % 100 != 0 or gy % 400 == 0)):
        days += 1
    days -= 79
    cycles, days = divmod(days, 12053)
    jy = 979 + 33 * cycles + 4 * (days // 1461)
    days %= 1461
    if days >= 366:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


_DEMOTE_RIGHTS = (
    "can_manage_chat", "can_change_info", "can_delete_messages", "can_invite_users",
    "can_restrict_members", "can_pin_messages", "can_promote_members", "can_manage_video_chats",
    "can_manage_topics", "can_post_messages", "can_edit_messages", "can_post_stories",
    "can_edit_stories", "can_delete_stories", "can_manage_direct_messages", "can_manage_tags",
    "is_anonymous",
)


def _demote_call_args(bot):
    """همهٔ مجوزها False؛ پارامترهایی که نسخهٔ PTB نصب‌شده نمی‌شناسد از طریق api_kwargs می‌روند."""
    try:
        accepted = set(_inspect.signature(bot.promote_chat_member).parameters)
    except (TypeError, ValueError):
        accepted = set()
    direct = {k: False for k in _DEMOTE_RIGHTS if k in accepted}
    extra = {k: False for k in _DEMOTE_RIGHTS if k not in accepted}
    if not accepted:
        direct, extra = {k: False for k in _DEMOTE_RIGHTS}, {}
    if extra and "api_kwargs" in accepted:
        direct["api_kwargs"] = extra
    return direct


def _tg_error_text(exc) -> str:
    """علت خطای تلگرام را تا جای ممکن واضح و همراه متن اصلی پاسخ تلگرام برمی‌گرداند."""
    raw = str(getattr(exc, "message", "") or exc)
    low = raw.lower()
    if "user_creator" in low or "chat owner" in low or "creator" in low:
        why = "مالک واقعی گروه با ربات قابل تغییر نیست."
    elif "chat_admin_required" in low or "not enough rights" in low or "rights_forbidden" in low \
            or "user_admin_invalid" in low or "admin_rights" in low:
        why = ("تلگرام اجازهٔ تغییر مقام این مدیر را به ربات نداد. معمولاً یعنی مدیر را شخص دیگری ارتقا داده "
               "یا مجوز «افزودن مدیران» ربات کافی نیست.")
    elif "participant" in low or "user not found" in low or "user_id_invalid" in low:
        why = "این شخص در گروه پیدا نشد."
    else:
        why = "تلگرام درخواست را رد کرد."
    return f"{why}\nپاسخ تلگرام: {escape(raw, quote=False)}"


class AdvancedHandlers:
    def __init__(self, store, auth, gw):
        self.store, self.auth, self.gw = store, auth, gw
        self.spam = SpamGuard()
        self.fun = GroupFun(store)
        self.last_notice = {}
        self.lists = GroupLists(store)
        self.extras = GroupExtras(store, auth, self.has_group_rank)

    def active_group(self, update):
        chat = update.effective_chat
        if not chat or chat.type not in ("group", "supergroup"):
            return False
        self.store.upsert_group(chat.id, chat.title or "")
        info = self.store.get_group(chat.id)
        return bool(info and info.active)

    async def _admin(self, update):
        if not self.active_group(update):
            return False
        if not await self.auth.is_group_staff(update.effective_chat.id, update.effective_user.id):
            return False  # اعضای عادی هیچ پاسخی نمی‌گیرند
        return True

    async def _admin_or_owner(self, update):
        """سازندهٔ ربات (auth.is_owner) بدون ادمین‌بودن در گروه هم مجاز است؛ بقیه مثل قبل."""
        if not self.active_group(update):
            return False
        user = update.effective_user
        if user and self.auth.is_owner(user.id):
            return True
        return await self._admin(update)

    async def cmd_invite_panel(self, update, ctx):
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        if not await self._admin(update):
            return
        if not await self._caller_permission(update, ctx, "can_invite_users"):
            return
        uid = update.effective_user.id
        keyboard = [[InlineKeyboardButton(label, callback_data=f"invite:{uid}:{kind}")]
                    for label, kind in (("♾️ لینک دائمی", "permanent"),
                                        ("🔑 لینک یک‌بار مصرف", "single"),
                                        ("🖼️ لینک همراه عکس", "photo"))]
        await reply_ui(update.effective_message, "🔗 مدیریت لینک دعوت گروه\nنوع لینک را انتخاب کنید.",
                       reply_markup=InlineKeyboardMarkup(keyboard))

    async def invite_callback(self, update, ctx):
        q = update.callback_query
        parts = (q.data or "").split(":")
        if len(parts) != 3 or parts[1] != str(q.from_user.id) or parts[2] not in ("permanent", "single", "photo"):
            await q.answer("این پنل برای شما نیست.", show_alert=True)
            return
        if not await self._admin(update):
            await q.answer()
            return
        cid = update.effective_chat.id
        await q.answer()
        if not await self._caller_permission(update, ctx, "can_invite_users"):
            return
        try:
            bot_member = await ctx.bot.get_chat_member(cid, ctx.bot.id)
        except TelegramError:
            await reply_ui(q.message, "بررسی دسترسی ربات ممکن نشد. دوباره امتحان کن.")
            return
        if bot_member.status != "administrator" or not bot_member.can_invite_users:
            await reply_ui(q.message, "ربات اجازهٔ ساخت لینک دعوت این گروه را ندارد.")
            return

        kind = parts[2]
        try:
            link = await ctx.bot.create_chat_invite_link(cid, member_limit=1 if kind == "single" else None)
        except TelegramError as error:
            log.warning("Invite link creation failed for %s (%s): %s", cid, kind, type(error).__name__)
            await reply_ui(q.message, "تلگرام ساخت لینک را تأیید نکرد. کمی بعد دوباره امتحان کن.")
            return
        label = "🔑 لینک با ظرفیت یک عضو" if kind == "single" else "🔗 لینک دعوت بدون تاریخ انقضا"
        body = f"{label}\n{link.invite_link}"
        if kind == "photo":
            try:
                chat = await ctx.bot.get_chat(cid)
                if chat.photo:
                    file = await ctx.bot.get_file(chat.photo.big_file_id)
                    photo = bytes(await file.download_as_bytearray())
                    await q.message.reply_photo(photo, caption=body)
                    return
            except TelegramError as error:
                log.info("Invite photo unavailable in %s: %s", cid, type(error).__name__)
        await q.message.reply_text(body)

    async def _caller_permission(self, update, ctx, name: str) -> bool:
        """عضویت مدیریتی کافی نیست؛ حق همان اقدام هم باید وجود داشته باشد."""
        try:
            member = await ctx.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
            if member.status in ("creator", "owner"):
                return True
            if member.status == "administrator" and bool(getattr(member, name, False)):
                return True
            await reply_ui(update.effective_message, "⛔ مجوز این کار را نداری.")
        except TelegramError:
            await reply_ui(update.effective_message, "⚠️ امکان بررسی مجوزهای تو نیست.")
        return False

    async def _needed(self, update, permission: str):
        try:
            p = await self.gw.bot_permissions(update.effective_chat.id)
            if not (p.can_restrict if permission == "restrict" else p.can_delete):
                await reply_ui(update.effective_message, 
                    "⚠️ ربات اجازهٔ محدودکردن اعضا را ندارد."
                    if permission == "restrict" else
                    "⚠️ ربات اجازهٔ حذف پیام‌ها را ندارد."
                )
                return False
            return True
        except Exception:
            log.exception("بررسی دسترسی ربات")
            await reply_ui(update.effective_message, "نتوانستم دسترسی‌های ربات را بررسی کنم.")
            return False

    async def cmd_ban(self, update, ctx):
        if (not await self._admin(update) or not await self._caller_permission(update, ctx, "can_restrict_members")
                or not await self._needed(update, "restrict")):
            return
        m, chat = update.effective_message, update.effective_chat
        target = await self._target_id(m, ctx)
        if not target:
            await reply_ui(m, "برای بن کردن روی پیام عضو ریپلای کن و «بن» یا /ban بفرست؛ یا /ban آیدی_عددی")
            return
        if target == update.effective_user.id:
            await reply_ui(m, "نمی‌توانی خودت را بن کنی.")
            return
        try:
            status = await self.gw.member_status(chat.id, target)
            if status in ("administrator", "creator", "owner"):
                await reply_ui(m, "مدیر یا مالک گروه را نمی‌توان بن کرد.")
                return
            await ctx.bot.ban_chat_member(chat.id, target)
            self.lists.save_action(chat.id, target, "ban", update.effective_user.id)
            await reply_ui(m, f"✅ کاربر {target} بن شد.")
        except TelegramError as exc:
            log.warning("ban failed: %s", type(exc).__name__)
            await reply_ui(m, "❌ بن انجام نشد.")
        except Exception:
            log.exception("ban")
            await reply_ui(m, "❌ اجرای فرمان بن با مشکل مواجه شد.")

    async def cmd_unban(self, update, ctx):
        if (not await self._admin(update) or not await self._caller_permission(update, ctx, "can_restrict_members")
                or not await self._needed(update, "restrict")):
            return
        m, chat = update.effective_message, update.effective_chat
        target = await self._target_id(m, ctx)
        if not target:
            await reply_ui(m, "روی پیام شخص ریپلای کن و «رفع بن» بفرست؛ یا /unban آیدی_عددی")
            return
        try:
            await ctx.bot.unban_chat_member(chat.id, target, only_if_banned=True)
            self.lists.remove_action(chat.id, target, "ban")
            self.store.db.execute("DELETE FROM group_link_strikes WHERE chat_id=? AND user_id=?", (chat.id, target))
            await reply_ui(m, f"✅ رفع بن {target} انجام شد. برای بازگشت باید دوباره وارد گروه شود.")
        except TelegramError:
            await reply_ui(m, "❌ رفع بن انجام نشد.")

    async def _target_id(self, message, ctx):
        args = getattr(ctx, "args", None) or []
        mentions = [x for x in args if re.fullmatch(r"@[A-Za-z0-9_]{1,32}", x)]
        replied = getattr(message, "reply_to_message", None)
        command = norm(message.text or "").split()
        slash = command[0].split("@")[0].lstrip("/") if command else ""
        role_action = slash if slash in ROLE_COMMANDS else parse_group_text(message.text or "")[0]
        if role_action in ROLE_COMMANDS and args and args[0].isdecimal():
            return int(args[0])
        if mentions:
            username = mentions[0][1:].lower()
            chat_id = message.chat_id
            for source in (message, replied):
                if source:
                    for entity in (source.entities or source.caption_entities or ()):
                        user = getattr(entity, "user", None)
                        if user and (user.username or "").lower() == username:
                            return user.id
            try:
                for admin in await ctx.bot.get_chat_administrators(chat_id):
                    if (admin.user.username or "").lower() == username:
                        return admin.user.id
            except TelegramError:
                pass
            rows = self.store.db.all(
                "SELECT user_id FROM member_profiles WHERE chat_id=? AND lower(ltrim(username,'@'))=?",
                (chat_id, username))
            for row in rows:
                try:
                    member = await ctx.bot.get_chat_member(chat_id, row["user_id"])
                    if (member.user.username or "").lower() == username:
                        return member.user.id
                except TelegramError:
                    continue
            return None
        # ریپلای: هدف همیشه نویسندهٔ واقعی پیام است؛ یوزرنیمِ نوشته‌شده داخل متن پیام هدف نمی‌شود.
        if replied:
            author = getattr(replied, "from_user", None)
            if author and not getattr(replied, "sender_chat", None):
                return author.id
        if args and args[0].isdigit():
            return int(args[0])
        words = norm(message.text or "").split()
        return int(words[-1]) if len(words) > 1 and words[-1].isdigit() else None

    async def cmd_promote(self, update, ctx):
        await self._grant_admin(update, ctx, telegram=False)

    async def cmd_addadmin(self, update, ctx):
        await self._grant_admin(update, ctx, telegram=True)

    async def _grant_admin(self, update, ctx, *, telegram):
        """Keep bot roles separate from Telegram privileges."""
        if not await self._admin(update):
            return
        m, chat, caller = update.effective_message, update.effective_chat, update.effective_user
        if telegram and chat.type != "supergroup":
            await reply_ui(m, "⚠️ ترفیع مدیر در این گروه ممکن نیست.")
            return
        try:
            actor = await ctx.bot.get_chat_member(chat.id, caller.id)
            creator = actor.status in ("creator", "owner")
            deputy = actor.status == "administrator" and self.lists.is_deputy(chat.id, caller.id)
            bot_creator = self.auth.is_owner(caller.id)
            if not bot_creator and actor.status not in ("administrator", "creator", "owner"):
                await reply_ui(m, "⛔ فقط مدیران مجاز گروه می‌توانند ترفیع بدهند.")
                return
            honorary_actor = actor.status == "administrator" and self.store.db.one(
                "SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, caller.id))
            if not (creator or deputy or honorary_actor or bot_creator):
                return
            args = getattr(ctx, "args", None) or []
            days = None
            if not telegram and len(args) == 2:
                days = int(norm(args[0]))
                if not 1 <= days <= 365:
                    await reply_ui(m, "مدت را از ۱ تا ۳۶۵ روز بنویس.")
                    return
                replied = getattr(m, "reply_to_message", None)
                author = getattr(replied, "from_user", None)
                target = author.id if author and not getattr(replied, "sender_chat", None) else None
            else:
                target = await self._target_id(m, ctx)
            if not target:
                await reply_ui(m, "روی پیام عضو ریپلای کن و فرمان را دوباره بفرست.")
                return
            member = await ctx.bot.get_chat_member(chat.id, target)
            if member.status not in ("member", "administrator") or getattr(member.user, "is_bot", False):
                await reply_ui(m, "این شخص باید عضو فعال گروه باشد.")
                return
            if not telegram:
                expires_at = self.store.now() + days * 86400 if days else None
                self.store.add_bot_admin(chat.id, target, expires_at=expires_at)
                row = self.store.db.one("SELECT expires_at FROM group_bot_admins WHERE chat_id=? AND user_id=?",
                                        (chat.id, target))
                if days and row["expires_at"] is None:
                    await reply_ui(m, "این عضو از قبل مدیر دائمی ربات است.")
                elif days:
                    await reply_ui(m, f"✅ عضو برای {days} روز مدیر ربات شد.")
                else:
                    await reply_ui(m, "✅ عضو به مدیر ربات ارتقا یافت.")
                return
            if member.status == "administrator":
                self.store.add_bot_admin(chat.id, target)
                await self.lists.duplicate_role(update, ctx, member.user, "مدیر")
                return
            if not (creator or bot_creator) and not getattr(actor, "can_promote_members", False):
                return
            bot_me = await ctx.bot.get_me()
            bot_admin = await ctx.bot.get_chat_member(chat.id, bot_me.id)
            if bot_admin.status != "administrator" or not getattr(bot_admin, "can_promote_members", False):
                await reply_ui(m, "⚠️ ربات اجازهٔ ترفیع مدیر را ندارد.")
                return
            if member.status != "member":
                await reply_ui(m, "❌ این آیدی عضو عادی فعال گروه نیست؛ اول باید به گروه بپیوندد.")
                return
            if getattr(member.user, "is_bot", False):
                await reply_ui(m, "❌ ترفیع ربات‌های دیگر از این فرمان پشتیبانی نمی‌شود.")
                return
            # حداقل اختیارات: مدیر پایه، بدون قدرت بن یا ارتقای سایرین.
            changed = await ctx.bot.promote_chat_member(
                chat_id=chat.id, user_id=target,
                can_manage_chat=True, can_promote_members=False,
                can_restrict_members=False, can_delete_messages=False,
                can_change_info=True, can_invite_users=False,
                can_pin_messages=False, can_manage_video_chats=False,
                can_manage_topics=False,
            )
            if changed is not True:
                await reply_ui(m, "❌ تلگرام ترفیع را تأیید نکرد.")
                return
            self.store.add_bot_admin(chat.id, target)
            self.store.db.execute("DELETE FROM group_special_members WHERE chat_id=? AND user_id=?", (chat.id, target))
            await reply_ui(m, f"✅ عضو {member.user.full_name} (آیدی {target}) به ادمین پایه ارتقا یافت.")
        except TelegramError as exc:
            log.warning("promote failed: %s", exc)
            await reply_ui(m, "❌ ارتقای ادمین انجام نشد.")

    async def cmd_demote(self, update, ctx):
        """عزل ادمین واقعی و حذف عنوان افتخاری مالک (نه مالک اصلی تلگرام)."""
        if not await self._admin_or_owner(update):
            return
        m, chat, caller = update.effective_message, update.effective_chat, update.effective_user
        if chat.type not in ("group", "supergroup"):
            await reply_ui(m, "⚠️ عزل مدیر در این گروه ممکن نیست.")
            return
        replied = getattr(m, "reply_to_message", None)
        author = getattr(replied, "from_user", None)
        if author and not getattr(ctx, "args", None) and not getattr(replied, "sender_chat", None):
            target = author.id
        else:
            target = await self._target_id(m, ctx)
        if not target:
            await reply_ui(m, "روی پیام مدیر ریپلای کن و «عزل» بنویس. یا /demote آیدی_عددی را بفرست.")
            return
        sudo = bool(self.auth.is_owner(caller.id))
        try:
            actor = None
            try:
                actor = await ctx.bot.get_chat_member(chat.id, caller.id)
            except TelegramError:
                if not sudo:
                    raise
            is_creator = bool(actor and actor.status in ("creator", "owner"))
            is_admin = bool(actor and actor.status == "administrator")
            is_deputy = is_admin and bool(self.lists.is_deputy(chat.id, caller.id))
            honorary_actor = is_admin and bool(self.store.db.one(
                "SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, caller.id)))
            if not (sudo or is_creator or is_deputy or honorary_actor):
                await reply_ui(m, "⛔ فرمان عزل برای مالک اصلی، معاون، مالک افتخاری یا سازندهٔ ربات است.")
                return
            if not (sudo or is_creator) and not getattr(actor, "can_promote_members", False):
                await reply_ui(m, "⛔ حسابت در تلگرام مجوز «افزودن مدیران» ندارد.")
                return
            privileged = sudo or is_creator or is_deputy

            bot_me = await ctx.bot.get_me()
            if target in (caller.id, bot_me.id):
                await reply_ui(m, "❌ نمی‌توانی خودت یا خود ربات را با این فرمان عزل کنی.")
                return
            try:
                member = await ctx.bot.get_chat_member(chat.id, target)
            except TelegramError as exc:
                log.warning("demote: get_chat_member(target=%s) failed: %s", target, exc)
                await reply_ui(m, "❌ وضعیت این شخص از تلگرام گرفته نشد.\n" + _tg_error_text(exc))
                return
            if member.status in ("creator", "owner"):
                await reply_ui(m, "⛔ مالک واقعی تلگرام با ربات قابل عزل نیست؛ انتقال مالکیت فقط توسط خودش انجام می‌شود.")
                return
            target_is_deputy = bool(self.lists.is_deputy(chat.id, target))
            if target_is_deputy and not sudo:
                await reply_ui(m, "⛔ برای عزل معاون، مالک اصلی باید ابتدا «رفع معاون» کند.")
                return
            honorary = self.store.db.one(
                "SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, target))
            if honorary and not privileged:
                await reply_ui(m, "⛔ عزل مالک افتخاری فقط با فرمان مالک واقعی یا معاون انجام می‌شود.")
                return
            tg_admin = member.status == "administrator"
            internal = self.store.is_bot_admin(chat.id, target)
            if not tg_admin and not internal and not honorary and not (sudo and target_is_deputy):
                await reply_ui(m, "ℹ️ این شخص ادمین یا مالک افتخاری نیست.")
                return

            if tg_admin:
                bot_admin = await ctx.bot.get_chat_member(chat.id, bot_me.id)
                bot_can_promote = bot_admin.status == "administrator" and bool(getattr(bot_admin, "can_promote_members", False))
                can_be_edited = getattr(member, "can_be_edited", None)
                log.info("demote: chat=%s caller=%s sudo=%s target=%s target_status=%s can_be_edited=%s bot_can_promote=%s",
                         chat.id, caller.id, sudo, target, member.status, can_be_edited, bot_can_promote)
                if not bot_can_promote:
                    await reply_ui(m, "⚠️ مجوز «افزودن مدیران» برای خود ربات در این گروه فعال نیست.")
                    return
                if can_be_edited is False:
                    await reply_ui(m, "⛔ ربات اجازهٔ عزل این مدیر را ندارد.")
                    return
                try:
                    ok = await ctx.bot.promote_chat_member(
                        chat_id=chat.id, user_id=target, **_demote_call_args(ctx.bot))
                except TelegramError as exc:
                    log.warning("demote failed chat=%s target=%s: %s: %s", chat.id, target, type(exc).__name__, exc)
                    await reply_ui(m, "❌ عزل انجام نشد. عنوان‌های ربات تغییری نکردند.\n" + _tg_error_text(exc))
                    return
                if not ok:
                    await reply_ui(m, "❌ تلگرام عزل را تأیید نکرد. عنوان‌های ربات تغییری نکردند.")
                    return
                try:
                    after = await ctx.bot.get_chat_member(chat.id, target)
                    if after.status == "administrator":
                        log.warning("demote: telegram returned ok but target %s is still administrator in %s", target, chat.id)
                        await reply_ui(m, "❌ تلگرام درخواست را پذیرفت ولی شخص هنوز مدیر است؛ عزل کامل نشد. عنوان‌های ربات تغییری نکردند.")
                        return
                except TelegramError as exc:
                    log.info("demote: post-check failed for %s: %s", target, exc)

            if honorary:
                self.store.db.execute(
                    "DELETE FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, target))
            if sudo and target_is_deputy:
                self.store.db.execute("DELETE FROM group_deputies WHERE chat_id=? AND user_id=?", (chat.id, target))
            self.store.db.execute("DELETE FROM group_bot_admins WHERE chat_id=? AND user_id=?", (chat.id, target))
            if tg_admin:
                await reply_ui(m, f"✅ کاربر {target} از مدیریت تلگرام عزل شد.")
            else:
                await reply_ui(m, f"✅ عنوان ربات برای {target} برداشته شد.")
        except TelegramError as exc:
            log.warning("demote failed: %s: %s", type(exc).__name__, exc)
            await reply_ui(m, "❌ عزل انجام نشد.\n" + _tg_error_text(exc))
        except Exception:
            log.exception("demote")
            await reply_ui(m, "❌ خطای غیرمنتظره هنگام اجرای عزل.")

    async def _role_permission(self, update, ctx):
        """Return real Telegram ownership and deputy-level bot authority."""
        uid = update.effective_user.id
        sudo = bool(self.auth.is_owner(uid))
        try:
            member = await ctx.bot.get_chat_member(update.effective_chat.id, uid)
        except TelegramError:
            if not sudo:
                raise
            member = None
        creator = bool(member and member.status in ("creator", "owner"))
        deputy = bool(member and member.status == "administrator" and self.lists.is_deputy(
            update.effective_chat.id, uid))
        return creator, deputy or sudo

    async def cmd_deputy(self, update, ctx):
        """Only the real Telegram group creator can select exactly one deputy."""
        if not await self._admin(update):
            return
        m, chat, caller = update.effective_message, update.effective_chat, update.effective_user
        try:
            creator, _ = await self._role_permission(update, ctx)
            if not creator:
                return
            target = await self._target_id(m, ctx)
            if not target:
                await reply_ui(m, "🔰 روی پیام یکی از مدیران ریپلای کن و بنویس «معاون».")
                return
            if target == caller.id:
                await reply_ui(m, "👑 خودت مالک اصلی هستی؛ نمی‌توانی معاون خودت باشی.")
                return
            target_member = await ctx.bot.get_chat_member(chat.id, target)
            if target_member.status != "administrator" or getattr(target_member.user, "is_bot", False):
                await reply_ui(m, "⚠️ شخص باید ابتدا ادمین واقعی گروه باشد و ربات نباشد.")
                return
            existing = self.lists.deputy_id(chat.id)
            if existing is not None:
                await reply_ui(m, "⛔ این گروه قبلاً معاون دارد. ابتدا «رفع معاون» را اجرا کن.")
                return
            with self.store.db.tx():
                self.store.db.execute(
                    "INSERT INTO group_deputies(chat_id,user_id,assigned_by,updated_at) VALUES(?,?,?,?)",
                    (chat.id, target, caller.id, int(time.time())))
                self.store.db.execute("DELETE FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, target))
                self.store.db.execute("DELETE FROM group_special_members WHERE chat_id=? AND user_id=?", (chat.id, target))
            await reply_ui(m, f"✅ 🔰 معاون گروه تعیین شد: {target}\nفقط مالک اصلی می‌تواند این مقام را لغو کند.")
        except TelegramError:
            log.exception("deputy assign telegram failure")
            await reply_ui(m, "❌ وضعیت ادمین قابل بررسی نیست.")

    async def cmd_undeputy(self, update, ctx):
        if not await self._admin(update):
            return
        m, chat = update.effective_message, update.effective_chat
        try:
            creator, _ = await self._role_permission(update, ctx)
            if not creator:
                return
            existing = self.lists.deputy_id(chat.id)
            if existing is None:
                await reply_ui(m, "ℹ️ معاون برای این گروه تعیین نشده است.")
                return
            target = await self._target_id(m, ctx)
            if target is None and (getattr(ctx, "args", None) or m.reply_to_message):
                await reply_ui(m, "⚠️ شخص مشخص‌شده پیدا نشد.")
                return
            if target and target != existing:
                await reply_ui(m, "⚠️ این شخص معاون فعلی نیست.")
                return
            self.store.db.execute("DELETE FROM group_deputies WHERE chat_id=?", (chat.id,))
            await reply_ui(m, f"✅ مقام معاون از {existing} برداشته شد. مقام ادمین تلگرام او باقی می‌ماند.")
        except TelegramError:
            await reply_ui(m, "⚠️ وضعیت مالک گروه قابل بررسی نیست.")

    async def cmd_unowner(self, update, ctx):
        """Remove honorary owner role; it never removes actual Telegram ownership."""
        if not await self._admin_or_owner(update):
            return
        m, chat = update.effective_message, update.effective_chat
        try:
            creator, deputy = await self._role_permission(update, ctx)
            if not (creator or deputy):
                return
            target = await self._target_id(m, ctx)
            if not target:
                await reply_ui(m, "روی پیام مالک افتخاری ریپلای کن و بنویس «رفع مالک».")
                return
            if self.lists.is_deputy(chat.id, target):
                await reply_ui(m, "⛔ معاون را فقط مالک اصلی با «رفع معاون» برکنار می‌کند.")
                return
            row = self.store.db.one("SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?",
                                    (chat.id, target))
            if not row:
                await reply_ui(m, "ℹ️ این شخص عنوان مالک افتخاری ربات ندارد. برای برداشتن مقام ادمین از «عزل» استفاده کن.")
                return
            self.store.db.execute("DELETE FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, target))
            await reply_ui(m, f"✅ مالکیت افتخاری {target} برداشته شد؛ اگر ادمین تلگرام باشد، مدیر باقی می‌ماند.")
        except TelegramError:
            await reply_ui(m, "⚠️ نتوانستم مجوز اجراکننده فرمان را بررسی کنم.")

    async def cmd_owner(self, update, ctx):
        """Honorary owner role, assigned by creator or a valid deputy, not Telegram ownership."""
        if not await self._admin(update):
            return
        m, chat, caller = update.effective_message, update.effective_chat, update.effective_user
        try:
            is_creator, is_deputy = await self._role_permission(update, ctx)
            if not (is_creator or is_deputy):
                return  # حفظ رفتار قبلی: ادمین عادی جواب اضافی نمی‌گیرد

            target = await self._target_id(m, ctx)
            if not target:
                await reply_ui(m, "روی پیام یکی از مدیران ریپلای کن و «مالک» بنویس. این فقط عنوان داخلی ربات است.")
                return
            target_member = await ctx.bot.get_chat_member(chat.id, target)
            if target_member.status in ("creator", "owner"):
                await self.lists.duplicate_role(update, ctx, target_member.user, "مالکین")
                return
            if target == caller.id or self.lists.is_deputy(chat.id, target):
                await reply_ui(m, "⛔ نمی‌توانی به خودت یا معاون عنوان مالک افتخاری بدهی.")
                return
            if target_member.status != "administrator":
                await reply_ui(m, "⚠️ اول عضو را با «ترفیع» مدیر کن، سپس عنوان مالک افتخاری بده.")
                return
            if getattr(target_member.user, 'is_bot', False):
                await reply_ui(m, "⛔ نمی‌توانی ربات را مالک افتخاری کنی.")
                return
            with self.store.db.tx():
                inserted = self.store.db.execute(
                    "INSERT INTO group_honorary_roles(chat_id,user_id,title,assigned_by,updated_at) "
                    "VALUES(?,?,?,?,?) ON CONFLICT(chat_id,user_id) DO NOTHING",
                    (chat.id, target, "مالک افتخاری", caller.id, int(time.time())))
                if inserted.rowcount:
                    self.store.db.execute("DELETE FROM group_special_members WHERE chat_id=? AND user_id=?", (chat.id, target))
            if not inserted.rowcount:
                await self.lists.duplicate_role(update, ctx, target_member.user, "مالکین")
                return
            await reply_ui(m, f"✅ 🏵️ {target} مالک افتخاری ربات شد؛ مالک اصلی تلگرام تغییر نکرد.")
        except TelegramError:
            log.exception("honorary owner")
            await reply_ui(m, "❌ نتوانستم وضعیت مدیر را از تلگرام بررسی کنم.")

    async def cmd_mute(self, update, ctx):
        """سکوت پیش‌فرض ۳۰ دقیقه؛ برای مدت دیگر: سکوت ۱۰ (دقیقه)."""
        if (not await self._admin(update) or not await self._caller_permission(update, ctx, "can_restrict_members")
                or not await self._needed(update, "restrict")):
            return
        m, cid = update.effective_message, update.effective_chat.id
        replied = getattr(m, "reply_to_message", None)
        target = getattr(getattr(replied, "from_user", None), "id", None)
        if not target:
            await reply_ui(m, "روی پیام عضو ریپلای کن و «سکوت» یا «سکوت ۱۰» بنویس. عدد یعنی دقیقه.")
            return
        if target == update.effective_user.id:
            await reply_ui(m, "نمی‌توانی خودت را ساکت کنی.")
            return
        text = norm(m.text or "")
        args = list(getattr(ctx, "args", None) or [])
        if text.startswith("سکوت "):
            args = text.split()[1:]
        if args and (len(args) != 1 or not args[0].isdigit()):
            await reply_ui(m, "مدت باید عدد دقیقه باشد؛ مثال: سکوت ۱۰")
            return
        minutes = int(args[0]) if args else 30
        if not 1 <= minutes <= 10080:
            await reply_ui(m, "مدت سکوت باید بین ۱ دقیقه تا ۷ روز باشد.")
            return
        try:
            status = await self.gw.member_status(cid, target)
            if status in ("administrator", "creator", "owner"):
                await reply_ui(m, "مدیر یا مالک گروه را نمی‌توان ساکت کرد.")
                return
            await ctx.bot.restrict_chat_member(
                chat_id=cid, user_id=target,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=datetime.now(timezone.utc) + timedelta(minutes=minutes),
                use_independent_chat_permissions=True)
            self.lists.save_action(cid, target, "mute", update.effective_user.id,
                                   expires_at=int(time.time()) + minutes * 60)
            await reply_ui(m, f"🔇 عضو {target} برای {minutes} دقیقه ساکت شد.")
        except TelegramError:
            await reply_ui(m, "❌ سکوت انجام نشد.")

    async def cmd_unmute(self, update, ctx):
        if (not await self._admin(update) or not await self._caller_permission(update, ctx, "can_restrict_members")
                or not await self._needed(update, "restrict")):
            return
        m, cid = update.effective_message, update.effective_chat.id
        target = await self._target_id(m, ctx)
        if not target:
            await reply_ui(m, "روی پیام عضو ریپلای کن و «رفع سکوت» بنویس.")
            return
        try:
            # هنگام قفل گروه، رفع سکوت نباید قفل همگانی را دور بزند.
            if self.store.get(cid, "security.locked", False):
                await reply_ui(m, "🔒 گروه قفل است؛ اول «رفع قفل» بزن.")
                return
            original = (await ctx.bot.get_chat(cid)).permissions
            if original is None:
                await reply_ui(m, "❌ اجازه‌های پیش‌فرض گروه قابل خواندن نیستند؛ رفع سکوت انجام نشد.")
                return
            await ctx.bot.restrict_chat_member(
                chat_id=cid, user_id=target,
                permissions=ChatPermissions(**{k: getattr(original, k, None) for k in PERMISSION_KEYS}),
                use_independent_chat_permissions=True)
            self.lists.remove_action(cid, target, "mute")
            await reply_ui(m, f"🔊 سکوت عضو {target} برداشته شد.")
        except TelegramError:
            await reply_ui(m, "❌ رفع سکوت انجام نشد.")

    async def cmd_profile(self, update, ctx):
        """Members can view their own card. Staff can also look up other members."""
        if not self.active_group(update):
            return
        m, chat, caller = update.effective_message, update.effective_chat, update.effective_user
        try:
            caller_member = await ctx.bot.get_chat_member(chat.id, caller.id)
        except TelegramError:
            await reply_ui(m, "❌ نتوانستم عضویت شما را بررسی کنم؛ دوباره امتحان کن.")
            return
        target = await self._target_id(m, ctx) or caller.id
        if target != caller.id and not self.auth.is_owner(caller.id) and caller_member.status not in ("creator", "owner", "administrator"):
            await reply_ui(m, "برای دیدن کارت خودت، بدون ریپلای «ایدی» بنویس.")
            return
        replied = getattr(m, "reply_to_message", None)
        user = getattr(replied, "from_user", None) if replied and replied.from_user and replied.from_user.id == target else None
        if user is None:
            try:
                user = (await ctx.bot.get_chat_member(chat.id, target)).user
            except TelegramError:
                await reply_ui(m, "❌ اطلاعات این آیدی در گروه پیدا نشد. بهتر است روی پیام عضو ریپلای کنی و «ایدی» بنویسی.")
                return
        d = activity_details(self.store, chat.id, target)
        add_today, add_total = group_activity_user_stats(self.store, chat.id, target, "add")
        member_rank = activity_rank(self.store, chat.id, target)
        rank_text = str(member_rank) if member_rank else "—"
        name = user.full_name or d['name'] or str(target)
        nickname = self.store.db.one(
            "SELECT nickname FROM member_nicknames WHERE chat_id=? AND user_id=?", (chat.id, target))
        honorary = self.store.db.one(
            "SELECT title FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (chat.id, target))
        try:
            status = (await ctx.bot.get_chat_member(chat.id, target)).status
        except TelegramError:
            status = None
        special = self.store.db.one(
            "SELECT 1 FROM group_special_members WHERE chat_id=? AND user_id=?", (chat.id, target))
        if self.auth.panel_level(target) is not None:
            rank = "مالک ربات"
        elif status in ("creator", "owner"):
            rank = "مالک"
        elif self.lists.is_deputy(chat.id, target):
            rank = "معاون"
        elif honorary:
            rank = "مالک افتخاری"
        elif status == "administrator":
            rank = "مدیر"
        elif self.store.is_bot_admin(chat.id, target):
            rank = "مدیر ربات"
        elif special:
            rank = "ویژه"
        elif status == "member" or status == "restricted":
            rank = "عضو عادی"
        else:
            rank = "نامشخص"
        def pe(key, default):
            return self.store.get(None, f"profile_emoji.{key}", default)
        text = (
            "┈┅━━⊷⊰ مشخصات کاربر ⊱⊶━━┅┈\n"
            f"{pe('name', '🇩🇯')}نام : {name[:80]}\n"
            f"{pe('id', '🔥')}شناسه : {target}\n\n"
            f"{pe('today', '⭐️')}فعالیت امروز : {d['today']}\n"
            f"{pe('yesterday', '⭐️')}فعالیت دیروز : {d['yesterday']}\n"
            f"{pe('total', '💛')}فعالیت کل : {d['total']}\n\n"
            f"{pe('add_today', '🩵')}ادد امروز : {add_today}\n"
            f"{pe('add_total', '🌸')}ادد کل : {add_total}\n\n"
            f"{pe('rank', '🌱')}رتبه : {rank_text}\n"
            f"{pe('role', '🖤')}مقام : {rank}\n"
            f"{pe('nickname', '💜')}لقب : {nickname['nickname'] if nickname else ''}"
        )
        from .premium_emoji import replace_emoji_html
        card = "<b>" + replace_emoji_html(text)[0] + "</b>"
        copy_markup = InlineKeyboardMarkup([[
            InlineKeyboardButton("📋 کاپی آیدی", copy_text=CopyTextButton(str(target)))
        ]])
        try:
            photos = await ctx.bot.get_user_profile_photos(target, limit=1)
            if photos.total_count and photos.photos:
                await m.reply_photo(photos.photos[0][0].file_id, caption=card, parse_mode="HTML",
                                    reply_markup=copy_markup)
                return
        except TelegramError:
            log.info("profile photo unavailable for %s", target)
        try:
            await m.reply_text(card, parse_mode="HTML", reply_markup=copy_markup)
        except BadRequest:
            await m.reply_text("<b>" + escape(text) + "</b>", parse_mode="HTML", reply_markup=copy_markup)

    async def cmd_lock(self, update, ctx):
        if (not await self._admin(update) or not await self._caller_permission(update, ctx, "can_restrict_members")
                or not await self._needed(update, "restrict")):
            return
        m, cid = update.effective_message, update.effective_chat.id
        if self.store.get(cid, "security.locked", False):
            await reply_ui(m, "🔒 گروه از قبل با ربات قفل است. برای بازکردن /unlock یا «باز کردن گروه» را بفرست.")
            return
        try:
            original = (await ctx.bot.get_chat(cid)).permissions
            if original is None:
                await reply_ui(m, "اجازه‌های فعلی گروه قابل خواندن نبود؛ برای جلوگیری از تغییر اشتباه، قفل نکردم.")
                return
            saved = {key: getattr(original, key, None) for key in PERMISSION_KEYS}
            # برای بازگرداندن دقیق مجوزها، مقادیر قبلی حفظ می‌شوند.
            await ctx.bot.set_chat_permissions(cid, ChatPermissions(can_send_messages=False),
                                               use_independent_chat_permissions=True)
            self.store.apply_settings(str(cid), {"security.locked": True, "security.prior_perms": saved},
                                      Actor(update.effective_user.id, update.effective_user.full_name), "قفل گروه")
            await reply_ui(m, "🔒 گروه قفل شد؛ اعضای عادی فعلاً اجازهٔ پیام‌فرستادن ندارند.")
        except TelegramError:
            log.exception("group lock failed")
            await reply_ui(m, "❌ قفل نشد. ربات باید اجازهٔ محدودکردن اعضا داشته باشد.")

    async def cmd_unlock(self, update, ctx):
        if (not await self._admin(update) or not await self._caller_permission(update, ctx, "can_restrict_members")
                or not await self._needed(update, "restrict")):
            return
        m, cid = update.effective_message, update.effective_chat.id
        if not self.store.get(cid, "security.locked", False):
            await reply_ui(m, "گروه با این ربات قفل نشده است.")
            return
        saved = self.store.get(cid, "security.prior_perms", None)
        if not isinstance(saved, dict):
            await reply_ui(m, "باز کردن گروه ممکن نشد.")
            return
        try:
            permissions = ChatPermissions(**{k: v for k, v in saved.items() if k in PERMISSION_KEYS})
            await ctx.bot.set_chat_permissions(cid, permissions, use_independent_chat_permissions=True)
            self.store.apply_settings(str(cid), {"security.locked": False},
                                      Actor(update.effective_user.id, update.effective_user.full_name), "باز کردن گروه")
            await reply_ui(m, "🔓 قفل برداشته شد و مجوزهای قبلی گروه بازگردانده شد.")
        except TelegramError:
            log.exception("group unlock failed")
            await reply_ui(m, "❌ باز کردن گروه نشد.")

    async def _toggle(self, update, ctx, feature: str, label: str):
        if not await self._admin(update):
            return
        text = norm(update.effective_message.text or "")
        args = list(getattr(ctx, "args", None) or [])
        value = norm(args[0]) if args else ""
        if value not in ("on", "off", "روشن", "خاموش"):
            if text.endswith(" روشن"):
                value = "روشن"
            elif text.endswith(" خاموش"):
                value = "خاموش"
        if value not in ("on", "off", "روشن", "خاموش"):
            is_on = self.store.feature_enabled(update.effective_chat.id, feature)
            await reply_ui(update.effective_message, 
                f"{label} اکنون {'روشن' if is_on else 'خاموش'} است. برای تغییر: /{ 'antispam' if feature == 'anti_spam' else 'antilink'} on یا off")
            return
        yes = value in ("on", "روشن")
        self.store.apply_settings(str(update.effective_chat.id), {k_enabled(feature): yes},
                                  Actor(update.effective_user.id, update.effective_user.full_name), f"{label}: {yes}")
        await reply_ui(update.effective_message, f"✅ {label} {'روشن' if yes else 'خاموش'} شد.")

    async def cmd_antispam(self, update, ctx):
        await self._toggle(update, ctx, "anti_spam", "ضد اسپم")

    async def cmd_antilink(self, update, ctx):
        await self._toggle(update, ctx, "anti_link", "قفل لینک")

    async def cmd_advanced(self, update, ctx):
        if await self._admin(update):
            await update.effective_message.reply_text(**guide_page("menu", update.effective_user.id))

    async def guide_callback(self, update, ctx):
        q = update.callback_query
        parts = q.data.split(":")
        if (len(parts) != 3 or parts[1] != str(q.from_user.id) or not q.message
                or not await self._admin(update)):
            await q.answer("این راهنما برای مدیری است که آن را باز کرده است.", show_alert=True)
            return
        topic = parts[2]
        if topic == "close":
            await q.answer()
            try:
                await q.message.delete()
            except BadRequest as error:
                if "message to delete not found" not in str(error).lower():
                    await q.edit_message_text("راهنما بسته شد.", reply_markup=None)
            return
        if topic != "menu" and topic not in TOPICS:
            await q.answer()
            return
        await q.answer()
        try:
            await q.edit_message_text(**guide_page(topic, q.from_user.id))
        except BadRequest as error:
            if "message is not modified" not in str(error).lower():
                raise

    async def cmd_pin(self, update, ctx):
        if not await self._admin(update):
            return
        message = update.effective_message
        target = message.reply_to_message
        if not target:
            await reply_ui(message, "روی پیامی که می‌خواهی سنجاق شود ریپلای کن و بنویس «پین».")
            return
        if not await self._caller_permission(update, ctx, "can_pin_messages"):
            return
        try:
            await ctx.bot.pin_chat_message(chat_id=message.chat_id, message_id=target.message_id)
        except TelegramError:
            await reply_ui(message, "پین انجام نشد.")

    async def cmd_ping(self, update, ctx):
        if not self.active_group(update) or not update.effective_user:
            return
        if not await self.has_group_rank(ctx, update.effective_chat.id, update.effective_user.id):
            return
        await reply_ui(update.effective_message,
                       "✅ ربـات آنـلاین مـی باشـد!\n\n"
                       "📊 حجم دیتا : متوسط\n\n"
                       "📥 دریافت : 1.1\n"
                       "📤 ارسال : 0.3")

    async def cmd_daily_challenge(self, update, ctx):
        if not await self._admin(update) or not self.store.feature_enabled(update.effective_chat.id, "fun"):
            return
        await self.send_game_question(update, "quiz", "🎯 چالش امروز\n")

    async def cmd_level(self, update, ctx):
        if not await self._admin(update):
            return
        u = update.effective_user
        _, _, points = activity_stats(self.store, update.effective_chat.id, u.id)
        level = 1 + max(0, points) // 5
        progress = max(0, points) % 5
        bar = "■" * progress + "□" * (5 - progress)
        await reply_ui(update.effective_message,
            f"🏆 سطح بازیکن\nنام: {u.first_name}\nسطح: {level}\nامتیاز بازی: {points}\nپیشرفت: {bar} {progress}/5")

    async def cmd_medals(self, update, ctx):
        if not await self._admin(update):
            return
        _, _, points = activity_stats(self.store, update.effective_chat.id, update.effective_user.id)
        medals = [name for threshold, name in ((1, "🌱 شروع"), (5, "🥉 برنز"), (20, "🥈 نقره"), (50, "🥇 طلا"), (100, "💎 الماس")) if points >= threshold]
        await reply_ui(update.effective_message, "🏅 افتخارات\n" + ("\n".join(medals) or "هنوز مدالی کسب نشده است."))

    async def cmd_game_rank(self, update, ctx):
        if not await self._admin(update):
            return
        rows = self.store.db.all(
            "SELECT name,points FROM fun_points WHERE chat_id=? ORDER BY points DESC,user_id LIMIT 10",
            (update.effective_chat.id,))
        lines = [f"{i}. {' '.join(row['name'].split())[:50]}: {row['points']} امتیاز" for i, row in enumerate(rows, 1)]
        await reply_ui(update.effective_message, "🏆 رتبه‌بندی بازی‌ها\n" + ("\n".join(lines) or "هنوز امتیازی ثبت نشده است."))

    async def cmd_stats(self, update, ctx):
        if not self.active_group(update):
            return
        message, chat, user = update.effective_message, update.effective_chat, update.effective_user
        today, mine_total, _ = activity_stats(self.store, chat.id, user.id)
        totals = group_activity_kinds(self.store, chat.id)
        group_total = self.store.db.one(
            "SELECT COALESCE(SUM(messages),0) AS n FROM activity_daily WHERE chat_id=?", (chat.id,)
        )["n"]
        joined = group_activity_total(self.store, chat.id, "joined")
        added = group_activity_total(self.store, chat.id, "add")
        kicked = group_activity_total(self.store, chat.id, "kicked")
        left = group_activity_total(self.store, chat.id, "left")
        special_row = self.store.db.one(
            "SELECT COUNT(DISTINCT user_id) AS n FROM group_special_members WHERE chat_id=?", (chat.id,)
        )
        special_count = int(special_row["n"]) if special_row else 0
        try:
            member_count = await ctx.bot.get_chat_member_count(chat.id)
            admins = await ctx.bot.get_chat_administrators(chat.id)
            owner_ids = {a.user.id for a in admins if a.status in ("creator", "owner")}
            admin_count = sum(1 for a in admins if a.status == "administrator")
            honorary = self.store.db.all(
                "SELECT user_id FROM group_honorary_roles WHERE chat_id=?", (chat.id,)
            )
            owner_count = len(owner_ids) + sum(1 for r in honorary if r["user_id"] not in owner_ids)
        except TelegramError:
            member_count, owner_count, admin_count = "—", "—", "—"

        now = datetime.now(timezone.utc).astimezone(timezone(timedelta(minutes=self.store.tz)))
        weekdays = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")
        jy, jm, jd = gregorian_to_jalali(now.year, now.month, now.day)
        date_text = f"{weekdays[now.weekday()]} | {jd} - {jm} - {jy}"
        time_text = now.strftime("%H:%M:%S")

        def top_lines(rows, unit):
            if not rows:
                return "• هنوز آماری ثبت نشده است."
            medals = ("🥇", "🥈", "🥉", "🏅")
            lines = []
            for index, row in enumerate(rows[:4]):
                lines.append(f"• نفر {medals[index]} : <b>{int(row['count'])}</b> {unit}")
                lines.append(f"• {escape(str(row['name'])[:80])}")
            return "\n".join(lines)

        top_messages = activity_top(self.store, chat.id)[:4]
        top_adders = activity_top_adds(self.store, chat.id, 4)
        report = (
            "⑉ <b>آمار گروه تا این لحظه</b>\n\n"
            f"• <b>{date_text}</b>\n"
            f"• <b>ساعت | {time_text}</b>\n\n"
            f"⑉ <b>عنوان:</b> {escape(chat.title or 'گروه')}\n"
            f"⑉ <b>شناسه:</b>\n<code>{chat.id}</code>\n"
            f"⑉ <b>اعضای فعلی:</b> {member_count}\n"
            f"⑉ <b>مالکان:</b> {owner_count} نفر\n"
            f"⑉ <b>مدیران:</b> {admin_count} نفر\n"
            f"⑉ <b>عضو ویژه:</b> {special_count} نفر\n\n"
            f"• <b>ورود عضو:</b> {joined} نفر\n"
            f"• <b>ادد عضو:</b> {added} نفر\n"
            f"• <b>عضو جدید:</b> {joined} نفر\n"
            f"• <b>اخراج عضو:</b> {kicked} نفر\n"
            f"• <b>خروج عضو:</b> {left} نفر\n"
            f"• <b>کل پیام:</b> {int(group_total)} پیام\n"
            f"• <b>پیام شما:</b> {today} امروز ({mine_total} کل)\n\n"
            f"• <b>متن:</b> {totals.get('text', 0)} پیام\n"
            f"• <b>فوروارد:</b> {totals.get('forward', 0)} پیام\n"
            f"• <b>عکس:</b> {totals.get('photo', 0)} پیام\n"
            f"• <b>استیکر:</b> {totals.get('sticker', 0)} پیام\n"
            f"• <b>فیلم:</b> {totals.get('video', 0)} پیام\n"
            f"• <b>موزیک:</b> {totals.get('music', 0)} پیام\n"
            f"• <b>ویس:</b> {totals.get('voice', 0)} پیام\n"
            f"• <b>گیف:</b> {totals.get('gif', 0)} پیام\n"
            f"• <b>سلفی:</b> {totals.get('selfie', 0)} پیام\n"
            f"• <b>فایل:</b> {totals.get('file', 0)} پیام\n"
            f"• <b>مخاطب:</b> {totals.get('contact', 0)} پیام\n"
            f"• <b>موقعیت:</b> {totals.get('location', 0)} پیام\n\n"
            "┈┅┅━ <b>نفرات برتر ادد</b> ━┅┅┈\n"
            f"{top_lines(top_adders, 'بار')}\n"
            "┈┅┅━ <b>نفرات برتر چت</b> ━┅┅┈\n"
            f"{top_lines(top_messages, 'پیام')}\n"
            "┈┅┅━ <b>نفرات برتر کال</b> ━┅┅┈\n"
            "رتبه‌بندی حضور یا مدت کال برای هر عضو در این نسخه در دسترس نیست.\n\n"
            "<i>آمار ادد، ورود و خروج اعضا و نوع پیام‌ها از زمان فعال‌شدن این نسخه در گروه ثبت می‌شود.</i>"
        )
        await message.reply_text(report, parse_mode="HTML")

    async def cmd_top(self, update, ctx):
        if not await self._admin(update):
            return
        rows = activity_top(self.store, update.effective_chat.id)
        desc = "\n".join(f"{i}. {r['name']}: {r['count']} پیام" for i, r in enumerate(rows, 1))
        await reply_ui(update.effective_message, "🏆 فعال‌ترین اعضای گروه:\n" + (desc or "هنوز پیامی ثبت نشده است."))

    async def _fun(self, update, ctx, key: str):
        if not await self._admin(update):
            return
        if not self.store.feature_enabled(update.effective_chat.id, "fun"):
            return
        if key in ("riddle", "quiz"):
            await self.send_game_question(update, key)
        else:
            await reply_ui(update.effective_message, self.fun.plain_fun(key))

    async def send_game_question(self, update, kind, heading=""):
        cid = update.effective_chat.id
        q = update.callback_query
        editing = q and (q.data or "").startswith("next:")
        entry = self.fun.choose_question(cid, kind)
        if not entry:
            notice = "همهٔ سؤال‌های این بخش را در ۴۸ ساعت گذشته دیده‌اید. بعداً دوباره امتحان کن."
            if editing:
                await q.answer(notice, show_alert=True)
            else:
                await reply_ui(update.effective_message, notice)
            return
        prefix = "🧩 چیستان" if kind == "riddle" else "🏆 مسابقه"
        hint = "روی همین پیام ریپلای کن و جوابت را بنویس." if kind == "riddle" else "برای پاسخ بنویس «جواب ...»."
        text = f"{heading}{prefix}: {entry[0]}\n{hint}\n⏱ فرصت: ۵ دقیقه"
        callback = f"next:{kind}:{secrets.token_hex(5)}"
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("سؤال بعدی ⏭", callback_data=callback)]])
        if editing:
            await q.answer()
            await q.edit_message_text(bold_ui(text), parse_mode="HTML", reply_markup=keyboard)
            message_id = q.message.message_id
        else:
            sent = await reply_ui(update.effective_message, text, reply_markup=keyboard, do_quote=False)
            message_id = sent.message_id
        if not editing:
            self.store.bind_command_message(cid, message_id, update.effective_user.id)
        self.fun.record_question(cid, update.effective_user.id, kind, entry, message_id, callback)

    async def next_question(self, update, ctx):
        q = update.callback_query
        if not q.message or not self.active_group(update):
            await q.answer()
            return
        cid = update.effective_chat.id
        if not self.store.feature_enabled(cid, "fun"):
            await q.answer("بازی در این گروه خاموش است.")
            return
        button = self.store.db.one(
            "SELECT 1 FROM game_question_button WHERE chat_id=? AND message_id=? AND callback=?",
            (cid, q.message.message_id, q.data))
        if not button:
            await q.answer("این دکمه قدیمی است. از آخرین سؤال استفاده کن یا سرگرمی را دوباره شروع کن.")
            return
        await self.send_game_question(update, q.data.split(":")[1])

    async def cmd_bio(self, update, ctx):
        if not await self._admin(update):
            return
        if not self.store.feature_enabled(update.effective_chat.id, "fun"):
            return
        args = [norm(str(x)) for x in (getattr(ctx, "args", None) or [])]
        mood_arg = args[0] if args else ""
        if mood_arg in ("غمگین", "ناراحت", "sad"):
            text, title = themed_bio("sad"), "بیو غمگین"
        elif mood_arg in ("عاشقانه", "عاشق", "love", "romantic"):
            text, title = themed_bio("love"), "بیو عاشقانه"
        elif mood_arg:
            await reply_ui(update.effective_message, "برای انتخاب بنویس: بیو غمگین یا بیو عاشقانه.")
            return
        else:
            text, _remaining = next_bio(self.store.db, update.effective_chat.id)
            title = "بیو جدید"
        if text is None:
            await reply_ui(update.effective_message,
                "📜 همه بیوهای معمولی این گروه استفاده شده‌اند؛ برای جلوگیری از تکرار، بیوی قدیمی نمی‌فرستم.")
            return
        await reply_ui(update.effective_message, f"📝 {title}\n\n{text}")
    async def cmd_poem(self, update, ctx): await self._fun(update, ctx, "poem")
    async def cmd_truth(self, update, ctx): await self._fun(update, ctx, "truth")
    async def cmd_dare(self, update, ctx): await self._fun(update, ctx, "dare")
    async def cmd_riddle(self, update, ctx): await self._fun(update, ctx, "riddle")
    async def cmd_quiz(self, update, ctx): await self._fun(update, ctx, "quiz")

    async def cmd_answer(self, update, ctx):
        user = update.effective_user
        if not user or user.is_bot or not self.active_group(update):
            return
        chat_id = update.effective_chat.id
        if not self.store.feature_enabled(chat_id, "fun"):
            return
        message = update.effective_message
        original = message.reply_to_message
        raw = (message.text or "").strip()
        parts = raw.split(maxsplit=1)
        if parts and norm(parts[0]).split("@")[0] in ("جواب", "answer", "/answer"):
            raw = parts[1] if len(parts) > 1 else ""
        if original and original.from_user and original.from_user.id == ctx.bot.id and "چیستان:" in (original.text or "").split("\n", 1)[0]:
            if original.message_id != self.fun.riddle_messages.get((chat_id, user.id)):
                await reply_ui(message, "این چیستان پایان یافته است.")
                return
        if not raw:
            await reply_ui(message, "جوابت را بعد از «جواب» بنویس یا روی چیستان ریپلای کن.")
            return
        result = self.fun.answer(chat_id, user.id, user.first_name, raw)
        await reply_ui(message, result, do_quote=True)

    # فهرست‌ها؛ فقط ادمین/مالک واقعی گروه اجازه دیدن دارند.
    async def cmd_list_roles(self, update, ctx):
        if await self._admin(update):
            await self.lists.roles(update, ctx)

    async def cmd_list_admins(self, update, ctx):
        if await self._admin(update):
            await self.lists.admins(update, ctx)

    async def cmd_list_owners(self, update, ctx):
        if await self._admin(update):
            await self.lists.owners(update, ctx)

    async def cmd_list_bans(self, update, ctx):
        if await self._admin(update):
            await self.lists.bans(update, ctx)

    async def cmd_list_mutes(self, update, ctx):
        if await self._admin(update):
            await self.lists.mutes(update, ctx)

    async def cmd_list_special(self, update, ctx):
        if await self._admin(update):
            await self.lists.special(update, ctx)

    async def cmd_special_add(self, update, ctx):
        if await self._admin(update):
            await self.lists.set_special(update, ctx, enable=True)

    async def cmd_special_remove(self, update, ctx):
        if await self._admin(update):
            await self.lists.set_special(update, ctx, enable=False)

    async def cmd_delete(self, update, ctx):
        await self.extras.delete(update, ctx)

    async def cmd_spam(self, update, ctx):
        await self.extras.repeated_text(update, ctx)

    async def maybe_persian(self, update, ctx) -> bool:
        """فرمان‌های متنیِ دو‌زبانه؛ دسترسی فقط مدیران واقعی همین گروه."""
        if (not self.active_group(update) or not update.effective_message.text
                or not await self.auth.is_group_staff(update.effective_chat.id, update.effective_user.id)):
            return False
        text = update.effective_message.text or ""
        # اسلش‌فرمان‌های انگلیسی را CommandHandler اجرا می‌کند، نه این مسیر.
        if text.lstrip().startswith("/"):
            return False
        action, args, alias = parse_group_text(text)
        if not action:
            return False
        # «باز کردن لینک» یعنی خاموش کردن قفل لینک، نه نمایش وضعیت.
        if action == "antilink" and alias == norm("باز کردن لینک") and not args:
            args = ["off"]
        func = getattr(self, "cmd_" + action)
        old_args = ctx.args
        try:
            ctx.args = args
            await func(update, ctx)
        finally:
            ctx.args = old_args
        return True

    async def _is_telegram_group_admin(self, ctx, chat_id: int, user_id: int) -> bool:
        try:
            member = await ctx.bot.get_chat_member(chat_id, user_id)
            return member.status in ("creator", "owner", "administrator")
        except TelegramError:
            return False

    async def has_group_rank(self, ctx, chat_id: int, user_id: int) -> bool:
        if self.auth.is_owner(user_id) or self.store.is_bot_admin(chat_id, user_id):
            return True
        if await self._is_telegram_group_admin(ctx, chat_id, user_id):
            return True
        if self.lists.is_deputy(chat_id, user_id):
            return True
        return bool(
            self.store.db.one("SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?",
                              (chat_id, user_id))
            or self.store.db.one("SELECT 1 FROM group_special_members WHERE chat_id=? AND user_id=?",
                                 (chat_id, user_id))
        )

    def _add_link_strike(self, chat_id: int, user_id: int) -> int:
        now = int(time.time())
        db = self.store.db
        with db.tx():
            row = db.one("SELECT count FROM group_link_strikes WHERE chat_id=? AND user_id=?",
                         (chat_id, user_id))
            count = int(row["count"]) + 1 if row else 1
            db.execute(
                "INSERT INTO group_link_strikes(chat_id,user_id,count,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(chat_id,user_id) DO UPDATE SET count=excluded.count,updated_at=excluded.updated_at",
                (chat_id, user_id, count, now),
            )
        return count

    async def inspect(self, update, ctx) -> bool:
        """پاک‌سازی لینک‌ها و استیکرهای غیرمجاز، سپس بررسی ضداسپم و استیکرهای ممنوع."""
        if not self.active_group(update):
            return False
        m, chat, u = update.effective_message, update.effective_chat, update.effective_user
        text = m.text or m.caption or ""
        entities = list(m.entities or ()) + list(m.caption_entities or ())
        contains_link = has_link(text) or any(e.type in ("url", "text_link") for e in entities)

        # قفل لینک: فقط مدیران واقعی تلگرام مجازند؛ تخلف چهارم باعث بن می‌شود.
        if contains_link and self.store.feature_enabled(chat.id, "anti_link"):
            if not await self._is_telegram_group_admin(ctx, chat.id, u.id):
                strike = self._add_link_strike(chat.id, u.id)
                try:
                    bot_perms = await self.gw.bot_permissions(chat.id)
                except Exception:
                    log.exception("could not read bot permissions for link moderation")
                    bot_perms = None

                deleted = False
                if bot_perms and bot_perms.can_delete:
                    try:
                        await ctx.bot.delete_message(chat_id=chat.id, message_id=m.message_id)
                        self.store.db.execute(
                            "DELETE FROM group_recent_messages WHERE chat_id=? AND message_id=?",
                            (chat.id, m.message_id),
                        )
                        deleted = True
                    except TelegramError:
                        log.exception("unable to delete link in %s", chat.id)

                banned = False
                if strike > 3:
                    if bot_perms and bot_perms.can_restrict:
                        try:
                            await ctx.bot.ban_chat_member(chat.id, u.id)
                            self.lists.save_action(chat.id, u.id, "ban", ctx.bot.id or 0)
                            banned = True
                        except TelegramError:
                            log.exception("unable to ban repeated link sender %s in %s", u.id, chat.id)

                if banned:
                    notice = f"🚫 {u.full_name} برای فرستادن لینک در چهارمین بار از گروه بن شد."
                elif strike > 3:
                    notice = "⛔ تخلف چهارم لینک ثبت شد، اما ربات دسترسی بن ندارد یا تلگرام بن را نپذیرفت."
                else:
                    notice = f"⚠️ ارسال لینک ممنوع است؛ اخطار {strike}/3."
                if not deleted:
                    notice += " پیام پاک نشد."
                try:
                    await ctx.bot.send_message(chat_id=chat.id, text=notice)
                except TelegramError:
                    log.exception("unable to send link moderation notice in %s", chat.id)
                return True

        # قفل استیکر: مدیر تلگرام، مالک افتخاری، معاون و عضو ویژه مجازند.
        if (getattr(m, "sticker", None) and self.store.feature_enabled(chat.id, "sticker_lock")
                and not await self.has_group_rank(ctx, chat.id, u.id)):
            try:
                bot_perms = await self.gw.bot_permissions(chat.id)
            except Exception:
                log.exception("could not read bot permissions for sticker moderation")
                bot_perms = None
            if bot_perms and bot_perms.can_delete:
                try:
                    await ctx.bot.delete_message(chat_id=chat.id, message_id=m.message_id)
                    self.store.db.execute(
                        "DELETE FROM group_recent_messages WHERE chat_id=? AND message_id=?",
                        (chat.id, m.message_id),
                    )
                except TelegramError:
                    log.exception("unable to delete unauthorized sticker in %s", chat.id)
                    try:
                        await ctx.bot.send_message(chat_id=chat.id,
                                                   text="⚠️ پاک‌کردن استیکر نامجاز انجام نشد.")
                    except TelegramError:
                        pass
            else:
                try:
                    await ctx.bot.send_message(
                        chat_id=chat.id,
                        text="⚠️ قفل استیکر فعال است، اما ربات برای حذف استیکر به مجوز «حذف پیام‌ها» نیاز دارد.",
                    )
                except TelegramError:
                    pass
            return True

        locked = any(self.store.feature_enabled(chat.id, key) for key in matching_locks(m, text, entities))
        if locked and not await self.has_group_rank(ctx, chat.id, u.id):
            try:
                await ctx.bot.delete_message(chat_id=chat.id, message_id=m.message_id)
            except TelegramError:
                log.warning("Could not delete locked content in group %s", chat.id)
            return True

        reason = None
        if self.store.feature_enabled(chat.id, "anti_spam"):
            limit = self.store.setting_value(chat.id, "anti_spam", "max_messages")
            reason = self.spam.check(chat.id, u.id, text, limit=max(3, int(limit)))
        if reason and not await self.auth.is_group_staff(chat.id, u.id):
            try:
                perms = await self.gw.bot_permissions(chat.id)
                if perms.can_delete:
                    await self.gw.delete_message(chat.id, m.message_id)
                    self.store.db.execute(
                        "DELETE FROM group_recent_messages WHERE chat_id=? AND message_id=?",
                        (chat.id, m.message_id),
                    )
                    log.info("group moderation: deleted %s in %s", reason, chat.id)
                    return True
            except Exception:
                log.exception("unable to remove spam")
        return False
