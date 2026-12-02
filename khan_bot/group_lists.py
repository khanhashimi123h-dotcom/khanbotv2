"""Live admin roster and bot-managed ban, mute and honorary/special rosters.

Telegram's Bot API cannot enumerate every banned/restricted member. We record only
successful actions performed by this bot from the installation of this update.
"""
from __future__ import annotations

import time
import logging
from html import escape
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, TelegramError
from .message_style import reply_ui

log = logging.getLogger("khan_bot.group_lists")


class GroupLists:
    def __init__(self, store):
        self.store = store
        self.db = store.db

    def deputy_id(self, chat_id):
        """Deputy appointed by the Telegram creator, or None."""
        row = self.db.one("SELECT user_id FROM group_deputies WHERE chat_id=?", (chat_id,))
        return row["user_id"] if row else None

    def is_deputy(self, chat_id, user_id):
        return self.deputy_id(chat_id) == user_id

    def save_action(self, chat_id, user_id, action, by_user, *, expires_at=0):
        now = int(time.time())
        self.db.execute(
            "INSERT INTO group_actions(chat_id,user_id,action,expires_at,by_user,updated_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(chat_id,user_id,action) DO UPDATE SET "
            "expires_at=excluded.expires_at,by_user=excluded.by_user,updated_at=excluded.updated_at",
            (chat_id, user_id, action, expires_at, by_user, now))

    def remove_action(self, chat_id, user_id, action):
        self.db.execute("DELETE FROM group_actions WHERE chat_id=? AND user_id=? AND action=?",
                        (chat_id, user_id, action))

    def _display(self, chat_id, user_id):
        p = self.db.one("SELECT name FROM member_profiles WHERE chat_id=? AND user_id=?",
                        (chat_id, user_id))
        name = (p["name"] if p else "") or "کاربر"
        # Avoid newlines or huge user-controlled display names.
        name = " ".join(name.split())[:55]
        return f"{name} — {user_id}"

    async def can_view_role_buttons(self, ctx, cid, uid):
        try:
            member = await ctx.bot.get_chat_member(cid, uid)
        except TelegramError:
            return False
        return member.status in ("creator", "owner") or (
            member.status == "administrator" and (self.is_deputy(cid, uid) or bool(self.db.one(
                "SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (cid, uid)))))

    async def duplicate_role(self, update, ctx, user, role):
        cid, uid = update.effective_chat.id, update.effective_user.id
        notice = f"⑉ کاربر {' '.join(user.full_name.split())} در لیست {role} وجود دارد !"
        await reply_ui(update.effective_message, notice)
        if not await self.can_view_role_buttons(ctx, cid, uid):
            return
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("لیست مدیران", callback_data=f"roster:admins:{cid}"),
            InlineKeyboardButton("لیست مالکین", callback_data=f"roster:owners:{cid}"),
        ]])
        try:
            await ctx.bot.send_message(uid, notice, reply_markup=keyboard, protect_content=True)
        except TelegramError:
            await reply_ui(update.effective_message, "برای دریافت دکمه‌ها، چت خصوصی ربات را باز کن، Start بزن و دستور را دوباره بفرست.")

    async def private_roster(self, update, ctx):
        q = update.callback_query
        parts = (q.data or "").split(":")
        if (not q.message or q.message.chat.type != "private" or q.message.chat.id != q.from_user.id
                or len(parts) != 3 or parts[1] not in ("admins", "owners")
                or not parts[2].startswith("-") or not parts[2][1:].isdigit()):
            await q.answer()
            return
        cid = int(parts[2])
        if not await self.can_view_role_buttons(ctx, cid, q.from_user.id):
            await q.answer("دسترسی به این فهرست را نداری.", show_alert=True)
            return
        await q.answer()
        show = self.admins if parts[1] == "admins" else self.owners
        await show(update, ctx, chat_id=cid)

    async def admin_page(self, bot, cid, page):
        members = sorted(await bot.get_chat_administrators(cid), key=lambda member: member.user.id)
        total = len(members)
        page = min(page, max(0, (total - 1) // 20))
        start = page * 20
        lines = [f"<b>⑉ لیست مدیران به تعداد {total} است :</b>", ""]
        for member in members[start:start + 20]:
            user = member.user
            name = " ".join((user.full_name or "").split())[:80] or str(user.id)
            lines.append(f"🅼 {user.id} • {escape(name)}")

        def button(label, action):
            return InlineKeyboardButton(label, callback_data=f"admins:{cid}:{action}")

        nav = []
        if page:
            nav.append(button("قبلی", page - 1))
        if start + 20 < total:
            nav.append(button("بعدی", page + 1))
        rows = [nav] if nav else []
        rows.append([button("❌ بستن", "close")])
        return {"text": "\n".join(lines), "parse_mode": "HTML", "reply_markup": InlineKeyboardMarkup(rows)}

    async def admins(self, update, ctx, *, chat_id=None):
        cid = chat_id or update.effective_chat.id
        try:
            page = await self.admin_page(ctx.bot, cid, 0)
        except TelegramError:
            await reply_ui(update.effective_message, "⚠️ گرفتن لیست مدیران از تلگرام ممکن نشد.")
            return
        sent = await update.effective_message.reply_text(**page)
        self.store.bind_command_message(update.effective_chat.id, sent.message_id, update.effective_user.id)

    async def admin_navigation(self, update, ctx, auth):
        q = update.callback_query
        parts = q.data.split(":")
        msg = q.message
        if not msg or len(parts) != 3 or not parts[1].startswith("-") or not parts[1][1:].isdigit():
            await q.answer()
            return
        cid, action = int(parts[1]), parts[2]
        if not self.store.owns_command_message(msg.chat.id, msg.message_id, q.from_user.id):
            await q.answer("برای دیدن فهرست خودت «لیست مدیران» را بفرست.", show_alert=True)
            return
        if msg.chat.type == "private":
            allowed = msg.chat.id == q.from_user.id and await self.can_view_role_buttons(ctx, cid, q.from_user.id)
        else:
            group = self.store.get_group(cid)
            allowed = cid == msg.chat.id and group and group.active and await auth.is_group_staff(cid, q.from_user.id)
        if not allowed:
            await q.answer("دسترسی به این فهرست را نداری.", show_alert=True)
            return
        try:
            if action == "close":
                await msg.delete()
            elif action.isascii() and action.isdigit():
                await q.edit_message_text(**await self.admin_page(ctx.bot, cid, int(action)))
        except BadRequest as err:
            if not any(text in str(err).lower() for text in ("message is not modified", "message to delete not found")):
                await q.answer("انجام نشد. دوباره امتحان کن.", show_alert=True)
                return
        except TelegramError:
            await q.answer("انجام نشد. دوباره امتحان کن.", show_alert=True)
            return
        await q.answer()

    async def owners(self, update, ctx, *, chat_id=None):
        chat_id = chat_id or update.effective_chat.id
        try:
            admins = await ctx.bot.get_chat_administrators(chat_id)
        except TelegramError:
            await reply_ui(update.effective_message, "⚠️ دریافت مالک اصلی گروه ممکن نشد.")
            return
        lines = ["👑 لیست مقام‌های بالای گروه:"]
        for admin in admins:
            if admin.status in ("creator", "owner"):
                lines.append(f"👑 مالک اصلی (مالک واقعی تلگرام): {' '.join(admin.user.full_name.split())[:55]} — {admin.user.id}")
        deputy = self.deputy_id(chat_id)
        if deputy:
            lines.append(f"🔰 معاون: {self._display(chat_id, deputy)}")
        rows = self.db.all("SELECT user_id,title FROM group_honorary_roles WHERE chat_id=? ORDER BY updated_at DESC",
                           (chat_id,))
        for row in rows[:50]:
            lines.append(f"🏵️ {row['title'][:35]} داخل ربات: {self._display(chat_id, row['user_id'])}")
        if len(lines) == 1:
            lines.append("هنوز مالکی شناسایی نشده است.")
        lines.append("ℹ️ عنوان افتخاری، مالکیت واقعی تلگرام نیست.")
        await reply_ui(update.effective_message, "\n".join(lines)[:4000])

    async def roles(self, update, ctx):
        """Show actual Telegram creator/admins plus bot-managed honorary ranks."""
        chat_id = update.effective_chat.id
        try:
            admins = await ctx.bot.get_chat_administrators(chat_id)
        except TelegramError:
            await reply_ui(update.effective_message, "⚠️ دریافت مدیران گروه از تلگرام ممکن نشد.")
            return
        creator = [a for a in admins if a.status in ("creator", "owner")]
        deputy = self.deputy_id(chat_id)
        honorary = self.db.all(
            "SELECT user_id FROM group_honorary_roles WHERE chat_id=? ORDER BY updated_at DESC", (chat_id,))
        special = self.db.all(
            "SELECT user_id FROM group_special_members WHERE chat_id=? ORDER BY updated_at DESC LIMIT 60", (chat_id,))
        lines = ["🏅 ترتیب مقام‌های گروه"]
        lines.append("۱. 👑 مالک اصلی")
        for x in creator:
            lines.append(f"   • {' '.join(x.user.full_name.split())[:55]} — {x.user.id}")
        lines.append("۲. 🔰 معاون")
        lines.append(f"   • {self._display(chat_id, deputy)}" if deputy else "   • تعیین نشده")
        lines.append("۳. 🏵️ مالک افتخاری")
        honorary_ids = {r["user_id"] for r in honorary}
        lines.extend(f"   • {self._display(chat_id, r['user_id'])}" for r in honorary[:40])
        if not honorary:
            lines.append("   • تعیین نشده")
        lines.append("۴. 🛡️ مدیر")
        managers = [a for a in admins if a.status == "administrator"
                    and a.user.id != deputy and a.user.id not in honorary_ids]
        lines.extend(f"   • {' '.join(a.user.full_name.split())[:55]} — {a.user.id}" for a in managers[:40])
        if not managers:
            lines.append("   • تعیین نشده")
        lines.append("۵. ⭐ ویژه")
        lines.extend(f"   • {self._display(chat_id, r['user_id'])}" for r in special[:40])
        if not special:
            lines.append("   • تعیین نشده")
        lines.append("۶. 👤 عضو عادی")
        lines.append("ℹ️ معاون/مالک افتخاری/ویژه مقام داخلی ربات‌اند؛ فقط مدیر و مالک اصلی مجوز واقعی تلگرام دارند.")
        await reply_ui(update.effective_message, "\n".join(lines)[:4000])

    async def bans(self, update, ctx):
        cid = update.effective_chat.id
        rows = self.db.all("SELECT user_id FROM group_actions WHERE chat_id=? AND action='ban' "
                           "ORDER BY updated_at DESC LIMIT 60", (cid,))
        lines = ["🚫 لیست بن‌های ثبت‌شده توسط ربات:"]
        lines.extend(f"{i}. {self._display(cid, r['user_id'])}" for i, r in enumerate(rows, 1))
        if not rows:
            lines.append("هنوز موردی از زمان این به‌روزرسانی ثبت نشده است.")
        lines.append("ℹ️ بن‌های قبلی یا انجام‌شده توسط مدیران دیگر ممکن است اینجا نباشند.")
        await reply_ui(update.effective_message, "\n".join(lines)[:4000])

    async def mutes(self, update, ctx):
        cid, now = update.effective_chat.id, int(time.time())
        self.db.execute("DELETE FROM group_actions WHERE chat_id=? AND action='mute' "
                        "AND expires_at>0 AND expires_at<=?", (cid, now))
        rows = self.db.all("SELECT user_id,expires_at FROM group_actions WHERE chat_id=? AND action='mute' "
                           "ORDER BY updated_at DESC LIMIT 60", (cid,))
        lines = ["🔇 لیست سکوت‌های ثبت‌شده توسط ربات:"]
        for i, r in enumerate(rows, 1):
            remain = "نامحدود" if not r["expires_at"] else f"حدود {max(1, (r['expires_at']-now+59)//60)} دقیقه باقی"
            lines.append(f"{i}. {self._display(cid, r['user_id'])} — {remain}")
        if not rows:
            lines.append("مورد فعالی از زمان این به‌روزرسانی ثبت نشده است.")
        lines.append("ℹ️ سکوت‌های قبلی یا انجام‌شده توسط مدیران دیگر ممکن است اینجا نباشند.")
        await reply_ui(update.effective_message, "\n".join(lines)[:4000])

    async def special(self, update, ctx):
        cid = update.effective_chat.id
        rows = self.db.all("SELECT user_id FROM group_special_members WHERE chat_id=? ORDER BY updated_at DESC LIMIT 60", (cid,))
        lines = ["⭐ لیست اعضای ویژه:"]
        lines.extend(f"{i}. {self._display(cid, r['user_id'])}" for i, r in enumerate(rows, 1))
        if not rows:
            lines.append("هنوز کسی ویژه نشده است. مالک گروه روی پیام فرد ریپلای کند و بنویسد «ویژه کن».")
        lines.append("ℹ️ ویژه بودن فقط عنوان داخل ربات است؛ مجوز مدیریتی نمی‌دهد.")
        await reply_ui(update.effective_message, "\n".join(lines)[:4000])

    async def set_special(self, update, ctx, *, enable):
        try:
            actor = await ctx.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
        except TelegramError:
            await reply_ui(update.effective_message, "⚠️ نتوانستم مالک گروه را بررسی کنم.")
            return
        if actor.status not in ("creator", "owner", "administrator"):
            return
        reply = getattr(update.effective_message, "reply_to_message", None)
        target = getattr(getattr(reply, "from_user", None), "id", None)
        if not target:
            await reply_ui(update.effective_message, "روی پیام شخص ریپلای کن و «ویژه کن» یا «رفع ویژه» بنویس.")
            return
        cid = update.effective_chat.id
        if enable:
            if self.is_deputy(cid, target) or self.db.one(
                "SELECT 1 FROM group_honorary_roles WHERE chat_id=? AND user_id=?", (cid, target)):
                await reply_ui(update.effective_message, "⚠️ فرد مقام بالاتر دارد؛ نمی‌تواند هم‌زمان ویژه باشد.")
                return
            try:
                target_member = await ctx.bot.get_chat_member(cid, target)
            except TelegramError:
                await reply_ui(update.effective_message, "⚠️ وضعیت عضویت فرد قابل بررسی نیست.")
                return
            if target_member.status != "member" or getattr(target_member.user, "is_bot", False):
                await reply_ui(update.effective_message, "⚠️ مقام ویژه فقط برای عضو عادی غیرربات است.")
                return
            inserted = self.db.execute("INSERT INTO group_special_members(chat_id,user_id,by_user,updated_at) VALUES(?,?,?,?) "
                            "ON CONFLICT(chat_id,user_id) DO NOTHING",
                            (cid, target, update.effective_user.id, int(time.time())))
            if not inserted.rowcount:
                await self.duplicate_role(update, ctx, target_member.user, "ویژه")
                return
            msg = "⭐ عضو به لیست ویژه اضافه شد."
        else:
            self.db.execute("DELETE FROM group_special_members WHERE chat_id=? AND user_id=?", (cid, target))
            msg = "✅ عضو از لیست ویژه برداشته شد."
        await reply_ui(update.effective_message, msg)
