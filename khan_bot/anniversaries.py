"""Group anniversaries verified by Telegram creation service messages."""
from calendar import monthrange
import logging
from datetime import datetime, timedelta, timezone
from html import escape

from telegram import ReplyParameters
from telegram.error import BadRequest, TelegramError

from .premium_emoji import custom_id, replace_emoji_html

log = logging.getLogger(__name__)


class Anniversaries:
    def __init__(self, store):
        self.store = store
        self.zone = timezone(timedelta(minutes=store.tz))

    async def observe(self, update, ctx):
        m = update.effective_message
        db = self.store.db
        if m.migrate_to_chat_id or m.migrate_from_chat_id:
            old, new = (m.chat_id, m.migrate_to_chat_id) if m.migrate_to_chat_id else (m.migrate_from_chat_id, m.chat_id)
            db.execute("UPDATE OR REPLACE group_birthdays SET chat_id=? WHERE chat_id=?", (new, old))
            return
        evidence = m if m.group_chat_created or m.supergroup_chat_created else m.reply_to_message
        self.record_creation(m.chat_id, evidence)

    def record_creation(self, cid, evidence):
        if (evidence and evidence.chat_id == cid and not evidence.forward_origin
                and (evidence.group_chat_created or evidence.supergroup_chat_created)):
            birth = evidence.date.astimezone(self.zone).date().isoformat()
            self.store.db.execute("INSERT OR IGNORE INTO group_birthdays(chat_id,born) VALUES(?,?)", (cid, birth))

    def known_date(self, cid):
        row = self.store.db.one("SELECT born FROM group_birthdays WHERE chat_id=?", (cid,))
        return f"تاریخ تأییدشدهٔ ساخت گروه (میلادی): {row['born']}" if row else None

    async def status(self, update, ctx):
        m = update.effective_message
        known = self.known_date(m.chat_id)
        if known:
            await m.reply_text(known)
            return
        unavailable = "تاریخ دقیق ساخت این گروه از پیام آغازین قابل تأیید نیست."
        try:
            probe = await ctx.bot.send_message(
                chat_id=m.chat_id, text="در حال بررسی تاریخ ساخت گروه…",
                reply_parameters=ReplyParameters(message_id=1, allow_sending_without_reply=False),
                disable_notification=True)
        except BadRequest:
            await m.reply_text(unavailable)
            return
        except TelegramError:
            await m.reply_text("ارتباط با تلگرام برقرار نشد. کمی بعد دوباره امتحان کن.")
            return
        self.record_creation(m.chat_id, probe.reply_to_message)
        await probe.edit_text(self.known_date(m.chat_id) or unavailable)

    async def check(self, ctx):
        today = datetime.fromtimestamp(self.store.now(), self.zone).date()
        for group in self.store.list_groups(active_only=True):
            row = self.store.db.one("SELECT * FROM group_birthdays WHERE chat_id=?", (group.chat_id,))
            if not row:
                continue
            born = datetime.fromisoformat(row["born"]).date()
            anniversary_day = min(born.day, monthrange(today.year, born.month)[1])
            if today.year <= born.year or (born.month, anniversary_day) != (today.month, today.day):
                continue
            try:
                await self.celebrate(ctx.bot, group, row, today.year, today.year - born.year)
            except TelegramError as err:
                log.warning("Anniversary unavailable for %s: %s", group.chat_id, type(err).__name__)

    async def celebrate(self, bot, group, row, year, age):
        db = self.store.db
        cid = group.chat_id
        if row["sent_year"] != year:
            text = (f"سالگرد گروه «{group.title}» مبارک!\n\n"
                    f"امروز {age} سال از روزی می‌گذرد که این گروه ساخته شد. "
                    "به همهٔ شما که اینجا را با گپ‌ها و خاطره‌هایتان زنده نگه داشته‌اید، تبریک! 💛")
            icon, matched = replace_emoji_html("🎉")
            eid = custom_id("FUN")
            if eid and not matched:
                icon = f'<tg-emoji emoji-id="{eid}">🎉</tg-emoji>'
            try:
                sent = await bot.send_message(cid, f"<b>{icon} {replace_emoji_html(text)[0]}</b>", parse_mode="HTML")
            except BadRequest as err:
                if not any(word in str(err).lower() for word in ("emoji", "entity", "entities")):
                    raise
                sent = await bot.send_message(cid, f"<b>🎉 {escape(text)}</b>", parse_mode="HTML")
            mid = sent.message_id
            db.execute("UPDATE group_birthdays SET sent_year=?,message_id=?,pinned=0 WHERE chat_id=?", (year, mid, cid))
        elif not row["pinned"]:
            mid = row["message_id"]
        else:
            return
        await bot.pin_chat_message(cid, mid)
        db.execute("UPDATE group_birthdays SET pinned=1 WHERE chat_id=? AND sent_year=? AND message_id=?", (cid, year, mid))
