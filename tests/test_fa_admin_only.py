"""Regression tests for Persian commands, role changes, no replies to members."""
import asyncio
import unittest
from types import SimpleNamespace as NS
from datetime import datetime, timezone

from tests.test_upgrade_commands import FakeBot, FakeMessage, user  # supplies telegram stub offline
from khan_bot.advanced_handlers import AdvancedHandlers
from khan_bot.db import MIGRATIONS, DB
from tests.fakes import OWNER_ACTOR
from khan_bot.store import Store


class FAAdminOnlyTests(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.store = Store(self.db)
        self.bot = FakeBot()
        self.chat = NS(id=-44, title='گروه تست', type='supergroup')
        self.store.upsert_group(self.chat.id, self.chat.title)
        self.store.set_group_access(self.chat.id, "approved", OWNER_ACTOR, 30)
        self.bot.people[6] = NS(status='administrator', user=user(6, 'ادمین محدود'),
                                can_restrict_members=False, can_promote_members=False)
        self.bot.people[7] = NS(status='administrator', user=user(7, 'ادمین مدیر'),
                                can_restrict_members=True, can_promote_members=True)
        self.calls = []
        self.bot.ban_chat_member = self.record('ban')
        self.bot.unban_chat_member = self.record('unban')
        self.bot.restrict_chat_member = self.record('restrict')
        self.bot.set_chat_permissions = self.record('setpermissions')
        async def get_chat(cid):
            return NS(permissions=NS(can_send_messages=True, can_send_photos=True))
        self.bot.get_chat = get_chat
        self.gw = NS(member_status=self.status, bot_permissions=self.perms)
        self.auth = NS(is_group_staff=self.is_staff, is_owner=lambda uid: uid == OWNER_ACTOR.id)
        self.adv = AdvancedHandlers(self.store, self.auth, self.gw)

    async def status(self, chat_id, uid):
        return self.bot.people[uid].status

    async def perms(self, chat_id):
        return NS(can_restrict=True, can_delete=True)

    async def is_staff(self, chat_id, uid):
        return self.bot.people[uid].status in ('creator', 'administrator', 'owner')

    def record(self, label):
        async def record(*args, **kwargs):
            self.calls.append((label, args, kwargs))
        return record

    def update(self, command, caller=1, target=2):
        m = FakeMessage(command, reply_to=self.bot.people[target].user if target is not None else None)
        return NS(callback_query=None, effective_message=m, effective_chat=self.chat, effective_user=self.bot.people[caller].user)

    def invoke(self, cmd, caller=1, target=2):
        up = self.update(cmd, caller, target)
        result = asyncio.run(self.adv.maybe_persian(up, NS(bot=self.bot, args=[])))
        return result, up.effective_message

    def tearDown(self):
        self.db.close()

    def test_plain_user_is_silent_for_all_commands(self):
        for command in ('بن', 'ترفیع', 'مالک', 'سکوت', 'رفع بن', 'جوک', 'بازی', 'کاربرد', 'قفل گروه', 'رفع قفل'):
            result, msg = self.invoke(command, caller=4)
            self.assertFalse(result, command)
            self.assertEqual(msg.replies, [], command)
        self.assertEqual(self.calls, [])

    def test_role_requests_in_conversation_are_silent_even_on_reply(self):
        for text in ("مرا ترفیع بزن", "ترفیع بزن لطفاً", "ادمین کن مرا", "مالک گروه کیست؟",
                     "ویژه کن این شخص را", "ترفیع @ahmad لطفاً"):
            with self.subTest(text=text):
                handled, message = self.invoke(text, caller=1)
                self.assertFalse(handled)
                self.assertEqual(message.replies, [])
        self.assertEqual(self.calls, [])

    def test_persian_ban_and_unban(self):
        _, m = self.invoke('بن')
        self.assertIn('بن شد', m.replies[0])
        _, m = self.invoke('رفع بن')
        self.assertIn('رفع بن', m.replies[0])
        self.assertEqual([x[0] for x in self.calls], ['ban', 'unban'])

    def test_caller_admin_lacks_restrict_permission(self):
        _, m = self.invoke('بن', caller=6)
        self.assertEqual(self.calls, [])
        self.assertIn('مجوز', m.replies[0])

    def test_persian_mute_and_unmute(self):
        _, m = self.invoke('سکوت 10')
        self.assertIn('10 دقیقه', m.replies[0])
        call = self.calls[-1]
        self.assertEqual(call[0], 'restrict')
        self.assertEqual(call[2]['user_id'], 2)
        self.assertTrue(call[2]['until_date'] > datetime.now(timezone.utc))
        _, m = self.invoke('رفع سکوت')
        self.assertIn('سکوت عضو', m.replies[0])
        self.assertEqual(self.calls[-1][0], 'restrict')

    def test_persian_lock_unlock(self):
        _, m = self.invoke('قفل گروه')
        self.assertTrue(self.store.get(-44, 'security.locked'))
        self.assertEqual(self.calls[-1][0], 'setpermissions')
        _, m = self.invoke('رفع قفل')
        self.assertFalse(self.store.get(-44, 'security.locked'))
        self.assertIn('قفل برداشته شد', m.replies[0])

    def test_owner_honorary_assignment_only_from_group_creator(self):
        self.bot.people[2] = NS(status='administrator', user=user(2, 'حسین'))
        _, m = self.invoke('مالک', caller=7)
        self.assertEqual(m.replies, [])
        _, m = self.invoke('مالک', caller=1)
        self.assertIn('مالک افتخاری', m.replies[-1])
        r = self.db.one('SELECT title FROM group_honorary_roles WHERE chat_id=-44 AND user_id=2')
        self.assertEqual(r['title'], 'مالک افتخاری')

    def test_owner_does_not_assign_to_plain_member(self):
        _, m = self.invoke('مالک', caller=1, target=2)
        self.assertIn('اول عضو', m.replies[-1])
        self.assertEqual(self.db.one('SELECT COUNT(*) n FROM group_honorary_roles')['n'], 0)

    def test_deputy_and_honorary_owner_lifecycle(self):
        self.invoke("معاون", caller=7, target=6)
        self.assertIsNone(self.adv.lists.deputy_id(-44))
        self.invoke("معاون", target=6)
        self.invoke("معاون", target=7)
        self.assertEqual(self.adv.lists.deputy_id(-44), 6)

        self.bot.people[2].status = "administrator"
        self.invoke("مالک", caller=6, target=2)
        sql = "SELECT 1 FROM group_honorary_roles WHERE chat_id=-44 AND user_id=2"
        self.assertTrue(self.db.one(sql))
        self.invoke("رفع مالک", caller=7, target=2)
        self.assertTrue(self.db.one(sql))
        self.invoke("رفع مالک", caller=6, target=2)
        self.assertIsNone(self.db.one(sql))
        self.assertEqual(self.bot.people[2].status, "administrator")

        self.invoke("رفع معاون", caller=6, target=None)
        self.invoke("رفع معاون", target=7)
        self.assertEqual(self.adv.lists.deputy_id(-44), 6)
        self.invoke("رفع معاون", target=None)
        self.assertIsNone(self.adv.lists.deputy_id(-44))
        self.assertEqual(self.bot.people[6].status, "administrator")

    def test_promote_uses_phrase(self):
        _, m = self.invoke('ترفیع')
        self.assertIn('ارتقا یافت', m.replies[-1])
        self.assertEqual(self.bot.calls[-1]['user_id'], 2)

    def test_fun_quiz_and_riddle_admin_only(self):
        for command in ('سرگرمی', 'چیستان'):
            _, m = self.invoke(command)
            self.assertTrue(m.replies)

    def test_help_has_inline_menu(self):
        _, m = self.invoke('کاربرد')
        self.assertTrue(m.replies)
        self.assertTrue(getattr(m, 'menu').inline_keyboard)

    def test_typo_kabord_is_supported(self):
        _, m = self.invoke('کابرد')
        self.assertTrue(m.replies)

    def test_migration_keeps_existing_records(self):
        self.db.execute('INSERT INTO groups(chat_id,title,active) VALUES(-45,?,1)', ('اصلی',))
        self.assertEqual(self.db.version(), MIGRATIONS[-1][0])
        self.assertEqual(self.db.one('SELECT title FROM groups WHERE chat_id=-45')['title'], 'اصلی')


if __name__ == '__main__':
    unittest.main()
