import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from tests.fakes import make_env, OWNER_ACTOR
from khan_bot.advanced_handlers import AdvancedHandlers
from khan_bot.content_locks import LOCKS, matching_locks
from khan_bot.gateway import BotPerms
from khan_bot.group_panel import GroupPanel


class LockTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_switches_enforce_each_lock(self):
        db, store, gw, auth, engine = make_env()
        self.addCleanup(db.close)
        panel = GroupPanel(store, engine)
        handlers = AdvancedHandlers(store, auth, gw)
        chat = NS(id=-100, title="گروه", type="supergroup")
        store.upsert_group(chat.id, chat.title)
        store.set_group_access(chat.id, "approved", OWNER_ACTOR, 30)
        gw.status[chat.id, OWNER_ACTOR.id] = "administrator"
        gw.perms[chat.id] = BotPerms(True, True, True)
        bot = NS(delete_message=AsyncMock(), send_message=AsyncMock(), get_chat_member=AsyncMock())
        ctx = NS(bot=bot)
        examples = {
            "anti_link": dict(text="https://example.org"),
            "username_lock": dict(caption="@test_user"),
            "hashtag_lock": dict(text="#کابل"),
            "forward_lock": dict(forward_origin=object()),
            "music_lock": dict(audio=object()),
            "sticker_lock": dict(sticker=NS(file_unique_id="x")),
            "gif_lock": dict(animation=object(), document=object()),
            "profanity_lock": dict(caption="بی‌شرف"),
            "file_lock": dict(document=object()),
            "selfie_lock": dict(video_note=object()),
            "photo_lock": dict(photo=[object()]),
            "video_lock": dict(video=object()),
        }
        self.assertEqual(set(examples), set(LOCKS))
        rows = panel.screen(chat.id).kb[:6]
        self.assertEqual([len(row) for row in rows], [2] * 6)
        for uid, (key, fields) in enumerate(examples.items(), 30):
            with self.subTest(key=key):
                data = f"g:{chat.id}:t:{key}"
                self.assertIn(data, [b["data"] for row in rows for b in row])
                default = store.feature_enabled(chat.id, key)
                if not default:
                    await panel.callback(chat.id, OWNER_ACTOR, data)
                fields = {"text": "", "caption": "", "entities": [], "caption_entities": [], **fields}
                msg = NS(message_id=uid, **fields)
                update = NS(effective_chat=chat, effective_message=msg, effective_user=NS(id=uid))
                bot.get_chat_member.return_value = NS(status="administrator")
                self.assertFalse(await handlers.inspect(update, ctx))
                bot.get_chat_member.return_value = NS(status="member")
                self.assertTrue(await handlers.inspect(update, ctx))
                bot.delete_message.assert_awaited_once_with(chat_id=chat.id, message_id=uid)
                await panel.callback(chat.id, OWNER_ACTOR, data)
                self.assertFalse(await handlers.inspect(update, ctx))
                self.assertEqual(store.feature_enabled(-200, key), default)
                bot.delete_message.reset_mock()

    def test_independent_media_and_text(self):
        self.assertEqual(list(matching_locks(NS(animation=True, document=True), "", [])), ["gif_lock"])
        self.assertEqual(list(matching_locks(NS(voice=True), "abc@example.org", [])), [])
        self.assertEqual(list(matching_locks(NS(photo=True), "#کابل", [])), ["hashtag_lock", "photo_lock"])
