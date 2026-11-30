"""One group reminder per continuous day-long absence."""
import logging
from html import escape

from telegram.error import TelegramError

log = logging.getLogger(__name__)
DAY = 86400


class AdminIdle:
    def __init__(self, store):
        self.store = store

    def activity(self, cid, uid, when):
        self.store.db.execute(
            "UPDATE admin_idle SET last_activity=?,reminded=0 "
            "WHERE chat_id=? AND user_id=? AND last_activity<?", (when, cid, uid, when))

    async def check(self, ctx):
        groups = self.store.list_groups(active_only=True)
        db = self.store.db
        db.execute("DELETE FROM admin_idle WHERE chat_id NOT IN "
                   "(SELECT chat_id FROM groups WHERE present=1 AND active=1 AND access_status='approved' "
                   "AND (access_until IS NULL OR access_until>?))", (self.store.now(),))
        for group in groups:
            try:
                await self.check_group(ctx.bot, group.chat_id)
            except TelegramError as error:
                log.info("Admin reminder unavailable in %s: %s", group.chat_id, type(error).__name__)

    async def check_group(self, bot, cid):
        roster = await bot.get_chat_administrators(cid)
        admins = {m.user.id: m.user for m in roster if not m.user.is_bot and not m.is_anonymous}
        now = self.store.now()
        db = self.store.db
        with db.tx():
            rows = db.all("SELECT * FROM admin_idle WHERE chat_id=?", (cid,))
            for row in rows:
                if row["user_id"] not in admins:
                    db.execute("DELETE FROM admin_idle WHERE chat_id=? AND user_id=?", (cid, row["user_id"]))
            for uid in admins:
                db.execute("INSERT OR IGNORE INTO admin_idle(chat_id,user_id,last_activity) VALUES(?,?,?)",
                           (cid, uid, now))
        for uid, user in admins.items():
            claimed = db.execute(
                "UPDATE admin_idle SET reminded=1 WHERE chat_id=? AND user_id=? AND reminded=0 AND last_activity<?",
                (cid, uid, now - DAY))
            if not claimed.rowcount:
                continue
            try:
                await bot.send_message(cid, f'<a href="tg://user?id={uid}">{escape(user.full_name)}</a>، چلا آفلاین هشتی 😔',
                                       parse_mode="HTML")
            except TelegramError:
                db.execute("UPDATE admin_idle SET reminded=0 WHERE chat_id=? AND user_id=?", (cid, uid))
                raise
