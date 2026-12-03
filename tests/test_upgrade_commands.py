"""آزمایش آفلاین ترفیع و گزارش ایدی بدون درخواست واقعی به تلگرام."""
import asyncio
import sys
import types
import unittest
from types import SimpleNamespace as NS

try:
    import telegram
except ImportError:
    telegram = types.ModuleType("telegram")
    telegram.ChatPermissions = type("ChatPermissions", (), {"__init__": lambda self, **kw: self.__dict__.update(kw)})
    telegram.Update = type("Update", (), {})
    telegram.InlineKeyboardButton = type("InlineKeyboardButton", (), {"__init__": lambda self, text, **kw: self.__dict__.update(text=text, **kw)})
    telegram.InlineKeyboardMarkup = type("InlineKeyboardMarkup", (), {"__init__": lambda self, rows: setattr(self, "inline_keyboard", rows)})
    telegram_error = types.ModuleType("telegram.error")
    telegram_error.TelegramError = type("TelegramError", (Exception,), {})
    telegram.error = telegram_error
    sys.modules["telegram"] = telegram
    sys.modules["telegram.error"] = telegram_error

from khan_bot.advanced_handlers import AdvancedHandlers
from khan_bot.db import DB
from khan_bot.group_features import record_activity
from tests.fakes import OWNER_ACTOR
from khan_bot.store import Store


def user(uid, name, *, username=None, is_bot=False):
    return NS(id=uid, full_name=name, first_name=name, username=username, is_bot=is_bot)


class FakeBot:
    def __init__(self):
        self.id = 5
        self.people = {1: NS(status="creator", user=user(1, "مالک")),
                       2: NS(status="member", user=user(2, "حسین", username="hosein")),
                       4: NS(status="member", user=user(4, "کاربر عادی")),
                       5: NS(status="administrator", can_promote_members=True, user=user(5, "KHAN BOT", is_bot=True))}
        self.calls = []

    async def get_me(self):
        return user(5, "KHAN BOT", is_bot=True)

    async def get_chat_member(self, chat_id, uid):
        return self.people[uid]

    async def promote_chat_member(self, *, can_manage_chat=False, **kwargs):
        kwargs["can_manage_chat"] = can_manage_chat
        self.people[kwargs["user_id"]].status = "administrator" if can_manage_chat else "member"
        self.calls.append(kwargs)
        return True

    async def get_user_profile_photos(self, uid, limit=1):
        return NS(total_count=0, photos=[])


from itertools import count


class FakeMessage:
    sent_ids = count(1)

    def __init__(self, text, reply_to=None):
        self.text = text
        self.reply_to_message = NS(from_user=reply_to, text=None, caption=None) if reply_to else None
        self.replies = []

    async def reply_text(self, value=None, **kwargs):
        value = kwargs.get("text", value)
        self.replies.append(value)
        if "reply_markup" in kwargs:
            self.menu = kwargs["reply_markup"]
        return NS(message_id=next(self.sent_ids))

    async def reply_photo(self, photo, caption):
        self.replies.append(caption)


class UpgradeCommandsTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.store = Store(self.db)
        self.bot = FakeBot()
        class FakeAuth:
            def panel_level(_, uid):
                return {1: "owner", 4: "manager"}.get(uid)

            def is_owner(_, uid):
                return uid == 1

            async def is_group_staff(_, chat_id, uid):
                return _.is_owner(uid) or self.bot.people[uid].status in ('creator', 'owner', 'administrator')
        self.handlers = AdvancedHandlers(self.store, FakeAuth(), NS())
        self.chat = NS(id=-111, type="supergroup", title="گروه آزمون")
        self.store.upsert_group(self.chat.id, self.chat.title)
        self.store.set_group_access(self.chat.id, "approved", OWNER_ACTOR, 30)

    def tearDown(self):
        self.db.close()

    def update(self, cmd, caller=1, target=2):
        m = FakeMessage(cmd, reply_to=self.bot.people[target].user if target else None)
        return NS(effective_message=m, effective_chat=self.chat, effective_user=self.bot.people[caller].user)

    def test_persian_promote_by_owner_succeeds(self):
        up = self.update("افزودن ادمین")
        ctx = NS(bot=self.bot, args=[])
        done = asyncio.run(self.handlers.maybe_persian(up, ctx))
        self.assertTrue(done)
        self.assertEqual(self.bot.calls[0]["user_id"], 2)
        self.assertFalse(self.bot.calls[0]["can_promote_members"])
        self.assertIn("ارتقا یافت", up.effective_message.replies[-1])

    def test_non_admin_cannot_promote(self):
        up = self.update("ادمین کن", caller=4)
        asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertEqual(self.bot.calls, [])
        self.assertEqual(up.effective_message.replies, [])

    def test_bot_creator_can_promote_as_group_member(self):
        self.bot.people[1].status = "member"
        up = self.update("افزودن ادمین")
        asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertEqual(len(self.bot.calls), 1)
        self.assertEqual(self.bot.calls[0]["user_id"], 2)

    def test_bot_creator_can_demote_editable_admin_as_group_member(self):
        self.bot.people[1].status = "member"
        self.bot.people[2].status = "administrator"
        self.bot.people[2].can_be_edited = True
        up = self.update("عزل ادمین")
        up.effective_message.reply_to_message.text = "@another_user"
        asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertEqual(len(self.bot.calls), 1)
        self.assertEqual(self.bot.calls[0]["user_id"], 2)
        self.assertFalse(self.bot.calls[0]["can_manage_chat"])

        self.bot.people[2].status = "administrator"
        self.bot.people[2].can_be_edited = False
        up = self.update("عزل")
        asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertEqual(len(self.bot.calls), 1)
        self.assertIn("ربات اجازه", up.effective_message.replies[-1])

    def test_admin_without_promote_permission_cannot_promote(self):
        self.handlers.auth.is_owner = lambda uid: False
        self.bot.people[1] = NS(status="administrator", can_promote_members=False, user=user(1, "مدیر"))
        up = self.update("افزودن ادمین")
        asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertEqual(self.bot.calls, [])
        self.assertEqual(up.effective_message.replies, [])

    def test_persian_id_reports_target_data(self):
        record_activity(self.store, -111, 2, "حسین", "hosein")
        up = self.update("ایدی")
        done = asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertTrue(done)
        reply = up.effective_message.replies[-1]
        self.assertIn("حسین", reply)
        self.assertIn("شناسه : 2", reply)
        self.assertIn("فعالیت کل : 1", reply)
        self.assertNotIn("مالک ربات", reply)
        own = self.update("ایدی", target=None)
        asyncio.run(self.handlers.cmd_profile(own, NS(bot=self.bot, args=[])))
        self.assertIn("مالک ربات", own.effective_message.replies[-1])

    def test_non_admin_cannot_read_profile(self):
        up = self.update("آیدی", caller=4)
        asyncio.run(self.handlers.maybe_persian(up, NS(bot=self.bot, args=[])))
        self.assertEqual(up.effective_message.replies, [])


if __name__ == "__main__":
    unittest.main()
