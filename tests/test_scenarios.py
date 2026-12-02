"""سناریوهای تحویل (الف تا هـ) و آزمون‌های اصلی؛ بدون نیاز به توکن یا اینترنت."""
import os
import tempfile
import unittest

from khan_bot.buttons import handle_callback_data
from khan_bot.group_panel import GroupPanel
from khan_bot.gateway import BotPerms
from khan_bot.panel import Panel
from khan_bot.registry import Event
from khan_bot.store import Actor, GLOBAL
from khan_bot.text import norm
from tests.fakes import OWNER, OWNER_ACTOR, make_env

G1, G2 = -1001, -1002


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db, self.store, self.gw, self.auth, self.engine = make_env()
        self.panel = Panel(self.engine, self.gw)
        self.gp = GroupPanel(self.store, self.engine)
        self.store.upsert_group(G1, "گروه اول")
        self.store.upsert_group(G2, "گروه دوم")
        for cid in (G1, G2):
            self.store.set_group_access(cid, "approved", OWNER_ACTOR, 30)

    async def cb(self, data, uid=OWNER):
        return await self.panel.callback(Actor(uid, "u"), data)

    async def say(self, text=None, photo=None, uid=OWNER):
        return await self.panel.text_input(Actor(uid, "u"), text, photo)


class TestScenarios(Base):
    async def test_two_staff_can_only_close_their_own_group_panel(self):
        from types import SimpleNamespace as NS
        from unittest.mock import AsyncMock, Mock
        from khan_bot.handlers import Handlers

        h = Handlers.__new__(Handlers)
        h.store, h.gw, h.gpanel, h.auth = self.store, self.gw, self.gp, self.auth
        h.admin_idle = Mock()
        h.advanced = NS(has_group_rank=AsyncMock(return_value=True))
        chat = NS(id=G1, title="گروه", type="supergroup")
        first, second = [NS(id=uid, full_name=str(uid), is_bot=False) for uid in (71, 72)]
        messages = []
        for user in (first, second):
            self.gw.status[G1, user.id] = "administrator"
            await h.cmd_group_settings(NS(effective_chat=chat, effective_user=user), None)
            messages.append(NS(chat=chat, message_id=self.gw._mid, delete=AsyncMock()))
        for caller, message in ((second, messages[0]), (first, messages[1]), (first, messages[0]), (second, messages[1])):
            q = NS(data=f"g:{G1}:x", from_user=caller, message=message, answer=AsyncMock())
            await h.on_callback(NS(callback_query=q, effective_chat=chat, effective_user=caller), None)
            if (caller == first) == (message is messages[0]):
                message.delete.assert_awaited_once()
            else:
                message.delete.assert_not_awaited()
                self.assertTrue(q.answer.await_args.kwargs["show_alert"])

    async def test_group_panel_layout_and_access(self):
        admin = Actor(71, "احمد")
        self.gw.status[G1, admin.id] = "administrator"
        panel = await self.gp.open(G1, admin)
        self.assertEqual([[b["text"] for b in row] for row in panel.kb], [
            ["🛡 مدیریت", "⚙️ تنظیمات"], ["💬 پشتیبانی", "📖 راهنما"], ["❌ بستن پنل"],
        ])
        for row in panel.kb:
            for button in row:
                page = await self.gp.callback(G1, admin, button["data"])
                if button["data"].endswith(":x"):
                    self.assertTrue(page.delete_message)
                    self.assertFalse(page.text)
                else:
                    self.assertTrue(page.text)
                denied = await self.gp.callback(G1, Actor(72, "عضو"), button["data"])
                self.assertFalse(denied.delete_message)
                self.assertFalse(denied.kb)
                self.assertTrue(denied.alert)
        self.assertEqual((await self.gp.callback(G1, admin, f"g:{G1}:back")).kb, panel.kb)
        self.assertFalse((await self.gp.callback(G1, admin, f"g:{G1}:x")).kb)

    async def test_admin_list_paginates_and_only_requester_can_close(self):
        from types import SimpleNamespace as NS
        from unittest.mock import AsyncMock
        from khan_bot.group_lists import GroupLists

        lists = GroupLists(self.store)
        chat = NS(id=G1, type="supergroup")
        requested = NS(id=71)
        self.gw.status[G1, 71] = "administrator"
        self.gw.status[G1, 72] = "administrator"
        msg = NS(chat=chat, message_id=100, delete=AsyncMock())
        command = NS(reply_text=AsyncMock(return_value=msg))
        members = [NS(user=NS(id=i, full_name="<علی>" if i == 21 else "")) for i in range(22, 0, -1)]
        ctx = NS(bot=NS(get_chat_administrators=AsyncMock(return_value=members)))
        await lists.admins(NS(effective_chat=chat, effective_message=command, effective_user=requested), ctx)
        first = command.reply_text.await_args.kwargs
        self.assertEqual(first["text"].count("🅼"), 20)
        self.assertIn("به تعداد 22 است", first["text"])
        self.assertIn("🅼 1 • 1", first["text"])
        next_page = first["reply_markup"].inline_keyboard[0][0].callback_data
        q = NS(data=next_page, message=msg, from_user=requested, answer=AsyncMock(), edit_message_text=AsyncMock())
        update = NS(callback_query=q)
        await lists.admin_navigation(update, ctx, self.auth)
        last = q.edit_message_text.await_args.kwargs
        self.assertEqual(last["text"].count("🅼"), 2)
        self.assertIn("🅼 21 • &lt;علی&gt;", last["text"])
        self.assertEqual(last["reply_markup"].inline_keyboard[0][0].text, "قبلی")
        q.data = last["reply_markup"].inline_keyboard[-1][0].callback_data
        q.from_user = NS(id=72)
        await lists.admin_navigation(update, ctx, self.auth)
        msg.delete.assert_not_awaited()
        q.from_user = requested
        await lists.admin_navigation(update, ctx, self.auth)
        msg.delete.assert_awaited_once()

    async def test_private_start_greets_each_sender_by_name(self):
        for uid, name in ((21, "احمد"), (22, "حسنا")):
            event = Event("message", uid, "private", "", uid, name, None, text="/start")
            result = await self.engine.show_message("start", event)
            self.assertTrue(result.ok)
            body = self.gw.sent[-1]["text"]
            self.assertEqual(body.splitlines()[0], f"🌟 درود دوست من، {name}!")
            self.assertTrue(body.endswith("• همین حالا اقدام به خرید کن."))
            self.assertEqual(self.gw.sent[-1]["buttons"][0][0]["url"], "https://t.me/PASHTOON_02")

    async def test_A_start_message_changes_without_restart(self):
        await self.cb("p:mk:start")
        await self.cb("p:et")
        r = await self.say("سلام {نام}! خوش آمدی به نسخهٔ تازه")
        self.assertIn("ذخیره نشده", r.text)
        # پیش از «ذخیره» هیچ اثری ندارد
        self.assertNotIn("نسخهٔ تازه", self.store.get_message("start", GLOBAL).text)
        r = await self.cb("p:ms")
        self.assertIn("✅", r.text)
        ev = Event("message", 77, "private", "", 77, "رضا", None, text="/start")
        res = await self.engine.show_message("start", ev)
        self.assertTrue(res.ok)
        self.assertEqual(self.gw.sent[-1]["text"], "سلام رضا! خوش آمدی به نسخهٔ تازه")

    async def test_B_welcome_with_rules_button_per_group(self):
        # قوانین اختصاصی هر گروه
        self.store.save_message("rules", str(G1), "قوانین گروه اول", None, [], OWNER_ACTOR)
        self.store.save_message("rules", str(G2), "قوانین گروه دوم", None, [], OWNER_ACTOR)
        await self.cb(f"p:me:welcome:{G1}")
        await self.cb("p:et")
        await self.say("سلام {نام} جان، به {گروه} خوش آمدی 👋")
        await self.cb("p:eb")
        await self.cb("p:bA")
        await self.say("قوانین گروه")
        await self.cb("p:bk:m")
        await self.cb("p:bm:rules")
        await self.cb("p:bd:chat")
        await self.cb("p:bn:1")
        r = await self.cb("p:ev")
        self.assertEqual(r.outs[0].text, "سلام علی جان، به گروه نمونه خوش آمدی 👋")
        await self.cb("p:med")
        await self.cb("p:ms")
        ev = Event("member_join", G1, "group", "گروه اول", 55, "سارا", "sara")
        await self.engine.welcome(ev)
        sent = self.gw.sent[-1]
        self.assertEqual(sent["text"], "سلام سارا جان، به گروه اول خوش آمدی 👋")
        data = sent["buttons"][0][0]["data"]
        self.assertEqual(sent["buttons"][0][0]["text"], "قوانین گروه")
        res = await handle_callback_data(self.engine, data, 55, "سارا", "sara", G1, "group", "گروه اول", 9)
        self.assertIsNone(res.alert)
        self.assertEqual(self.gw.sent[-1]["text"], "قوانین گروه اول")
        # همان دکمه در گروه دیگر، قوانین همان گروه را نشان می‌دهد (نه گروه اول)
        await handle_callback_data(self.engine, data, 56, "علی", None, G2, "group", "گروه دوم", 10)
        self.assertEqual(self.gw.sent[-1]["text"], "قوانین گروه دوم")
        # گروه دوم خوش‌آمد سراسری را می‌بیند
        await self.engine.welcome(Event("member_join", G2, "group", "گروه دوم", 57, "نیما", None))
        self.assertIn("خوش آمدی", self.gw.sent[-1]["text"])
        self.assertIsNone(self.gw.sent[-1]["buttons"])

    async def test_B2_private_delivery_needs_started_bot(self):
        self.store.save_message("rules", GLOBAL, "قوانین", None, [], OWNER_ACTOR)
        btn = {"uid": "ab12", "label": "قوانین", "kind": "message", "target": "rules", "delivery": "private", "newrow": True}
        m = self.store.save_message("welcome", GLOBAL, "سلام", None, [btn], OWNER_ACTOR)
        self.gw.blocked_private.add(9)
        res = await handle_callback_data(self.engine, f"bt:{m.id}:ab12", 9, "x", None, G1, "group", "گ", 1)
        self.assertIn("استارت", res.alert)
        self.gw.blocked_private.clear()
        res = await handle_callback_data(self.engine, f"bt:{m.id}:ab12", 9, "x", None, G1, "group", "گ", 1)
        self.assertIn("خصوصی", res.alert)
        self.assertEqual(self.gw.sent[-1]["chat"], 9)
        res = await handle_callback_data(self.engine, f"bt:{m.id}:zzzz", 9, "x", None, G1, "group", "گ", 1)
        self.assertIn("دیگر فعال نیست", res.alert)

    async def test_C_persian_command_create_edit_disable(self):
        await self.cb("p:cnew")
        await self.say("ساعات کاری")
        await self.say("ساعات کاری ما ۸ تا ۴ است، {نام}")
        await self.cb("p:ctargetg")
        r = await self.cb(f"p:gp:{G1}")
        self.assertIn("فقط گروه «گروه اول»", r.text)
        # آزمایش: هیچ پیام واقعی نمی‌رود
        r = await self.cb("p:rtest:m")
        await self.say("ساعات كاري")      # ي و ك عربی
        self.assertEqual(self.gw.sent, [])
        await self.cb("p:rsave")
        rid = self.store.list_rules()[0].id
        ev = lambda chat, t: Event("message", chat, "group", "گ", 5, "علی", None, text=t, message_id=3)
        await self.engine.run(ev(G1, "ساعات کاری"))
        self.assertEqual(self.gw.sent[-1]["text"], "ساعات کاری ما ۸ تا ۴ است، علی")
        n = len(self.gw.sent)
        await self.engine.run(ev(G2, "ساعات کاری"))           # گروه دیگر: فعال نیست
        self.assertEqual(len(self.gw.sent), n)
        await self.engine.run(ev(G1, "/ساعات_کاری"))           # با اسلش و زیرخط (پس از فاصلهٔ cooldown نادیده)
        self.engine._last.clear()
        await self.engine.run(ev(G1, "/ساعات_کاری"))
        self.assertEqual(len(self.gw.sent), n + 1)
        # تغییر جواب
        await self.cb(f"p:redit:{rid}")
        await self.cb("p:ract")
        await self.cb("p:ractx:0")
        await self.cb("p:ractn")
        await self.cb("p:racta:send_text")
        await self.say("جواب تازه")
        await self.cb("p:fval:skip")
        await self.cb("p:fval:same")
        await self.cb("p:fval:1")
        await self.cb("p:rhub")
        await self.cb("p:rsave")
        self.engine._last.clear()
        await self.engine.run(ev(G1, "ساعات کاری"))
        self.assertEqual(self.gw.sent[-1]["text"], "جواب تازه")
        # خاموش
        await self.cb(f"p:rtog:{rid}")
        self.engine._last.clear()
        n = len(self.gw.sent)
        await self.engine.run(ev(G1, "ساعات کاری"))
        self.assertEqual(len(self.gw.sent), n)
        # بازگرداندن نسخهٔ قبلی
        await self.cb(f"p:rverr:{rid}:2")
        self.assertTrue(self.store.get_rule(rid).enabled)

    async def test_D_group_admin_isolation(self):
        self.gw.status[(G1, 77)] = "administrator"
        a = Actor(77, "مدیر")
        # بدون اجازهٔ صاحب ربات هیچ قابلیتی قابل تغییر نیست
        r = await self.gp.callback(G1, a, f"g:{G1}:t:welcome")
        self.assertIn("اجازه", r.alert)
        # با اجازه برای گروه ۱
        self.store.apply_settings(str(G1), {"f.welcome.admin_edit": True}, OWNER_ACTOR, "t")
        r = await self.gp.callback(G1, a, f"g:{G1}:t:welcome")
        self.assertIsNone(r.alert)
        self.assertFalse(self.store.feature_enabled(G1, "welcome"))
        self.assertTrue(self.store.feature_enabled(G2, "welcome"))
        # دکمهٔ قدیمی گروه ۱ داخل گروه ۲
        r = await self.gp.callback(G2, a, f"g:{G1}:t:welcome")
        self.assertIn("گروه دیگری", r.alert)
        # مدیر گروه ۱ در گروه ۲ مدیر نیست
        r = await self.gp.callback(G2, a, f"g:{G2}:t:welcome")
        self.assertIn("مدیران همین گروه", r.alert)
        # پیام سراسری /start و پنل سراسری
        self.assertIn("نمی‌تواند", await self.gp.set_message(G1, a, "start", "هک"))
        self.assertNotEqual(self.store.get_message("start", GLOBAL).text, "هک")
        self.assertIn("فقط", await self.gp.set_message(G2, a, "rules", "x"))
        self.store.apply_settings(str(G1), {"f.rules_cmd.admin_edit": True}, OWNER_ACTOR, "t")
        self.assertIn("✅", await self.gp.set_message(G1, a, "rules", "قانون تازه"))
        self.assertEqual(self.store.resolve_message("rules", G1)[0].text, "قانون تازه")
        self.assertNotEqual(self.store.resolve_message("rules", G2)[0].text, "قانون تازه")
        # مدیر گروه (حتی مالک گروه) به پنل سراسری راه ندارد
        for uid in (77,):
            r = await self.cb("p:main", uid)
            self.assertIn("دسترسی ندارید", r.alert)
            self.assertIsNone(await self.say("متن", uid=uid))
        self.gw.status[(G1, 78)] = "creator"
        self.assertIn("دسترسی ندارید", (await self.cb("p:msgs", 78)).alert)
        # پس از لغو مقام، دکمهٔ قدیمی کار نمی‌کند (بررسی تازه)
        self.gw.status[(G1, 77)] = "member"
        r = await self.gp.callback(G1, a, f"g:{G1}:t:welcome")
        self.assertIn("مدیران همین گروه", r.alert)

    async def test_D2_manager_without_global_cannot_publish_global(self):
        self.store.add_manager(500, "م", OWNER_ACTOR, can_global=False)
        r = await self.cb("p:me:welcome:G", 500)
        self.assertIn("دسترسی", r.alert)
        r = await self.cb(f"p:me:welcome:{G1}", 500)
        self.assertIsNone(r.alert)
        self.assertIn("صاحب ربات", (await self.cb("p:mgrs", 500)).alert)

    async def test_E_restart_persistence_and_honest_permission_errors(self):
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        db, store, gw, auth, engine = make_env(path)
        store.upsert_group(G1, "گ")
        store.set_group_access(G1, "approved", OWNER_ACTOR, 30)
        store.apply_settings(GLOBAL, {"f.welcome.enabled": False}, OWNER_ACTOR, "x")
        rule = {"name": "پاک", "enabled": True, "priority": 50, "target": "all",
                "trigger": {"key": "link", "params": {}}, "conditions": [],
                "actions": [{"key": "delete_message", "params": {}}], "stop_after": False, "cooldown": 0}
        store.save_rule(rule, OWNER_ACTOR)
        db.close()
        db, store, gw, auth, engine = make_env(path)
        self.assertFalse(store.feature_enabled(G1, "welcome"))
        self.assertEqual(len(store.list_rules()), 1)
        ev = Event("message", G1, "group", "گ", 5, "علی", None, text="https://x.com", message_id=8, has_link=True)
        runs = await engine.run(ev)
        self.assertFalse(runs[0].results[0].ok)
        self.assertIn("حذف پیام‌ها", runs[0].results[0].text)
        self.assertEqual(gw.deleted, [])
        gw.perms[G1] = BotPerms(True, True, False)
        engine._last.clear()
        runs = await engine.run(ev)
        self.assertTrue(runs[0].results[0].ok)
        self.assertEqual(gw.deleted, [(G1, 8)])


class TestCore(Base):
    def test_normalize(self):
        self.assertEqual(norm("ساعات كاري"), norm("ساعات کاری"))
        self.assertEqual(norm("می‌خواهم"), norm("می خواهم"))
        self.assertEqual(norm("۱۲٣"), "123")

    async def test_priority_order_and_stop(self):
        mk = lambda n, p, stop: {"name": n, "enabled": True, "priority": p, "target": "all",
                                 "trigger": {"key": "text", "params": {"phrase": "سلام", "mode": "contains"}},
                                 "conditions": [], "stop_after": stop, "cooldown": 0,
                                 "actions": [{"key": "send_text", "params": {"text": n, "where": "same"}}]}
        self.store.save_rule(mk("پایین", 10, False), OWNER_ACTOR)
        self.store.save_rule(mk("بالا", 90, False), OWNER_ACTOR)
        self.store.save_rule(mk("وسط", 50, True), OWNER_ACTOR)
        self.store.save_rule(mk("وسط۲", 50, False), OWNER_ACTOR)
        ev = Event("message", G1, "group", "گ", 5, "علی", None, text="سلام دوستان", message_id=1)
        await self.engine.run(ev)
        self.assertEqual([s["text"] for s in self.gw.sent], ["بالا", "وسط"])

    async def test_dry_run_has_no_side_effects(self):
        self.gw.perms[G1] = BotPerms(True, True, True)
        d = {"name": "x", "enabled": True, "priority": 50, "target": f"g:{G1}",
             "trigger": {"key": "link", "params": {}}, "conditions": [], "stop_after": False, "cooldown": 0,
             "actions": [{"key": "delete_message", "params": {}}, {"key": "restrict_user", "params": {"minutes": 5}},
                         {"key": "send_text", "params": {"text": "a", "where": "same"}}]}
        r = self.store.save_rule(d, OWNER_ACTOR)
        ev = Event("message", G1, "group", "گ", 5, "علی", None, text="x.com", message_id=1, has_link=True, role="member")
        runs = await self.engine.simulate(ev, r)
        self.assertTrue(all(x.ok and x.planned for x in runs[0].results))
        self.assertEqual((self.gw.sent, self.gw.deleted, self.gw.restricted), ([], [], []))

    async def test_no_restrict_of_admins_and_loop_guard(self):
        self.gw.perms[G1] = BotPerms(True, True, True)
        self.gw.status[(G1, 6)] = "administrator"
        d = {"name": "m", "enabled": True, "priority": 50, "target": "all", "trigger": {"key": "link", "params": {}},
             "conditions": [], "stop_after": False, "cooldown": 30,
             "actions": [{"key": "restrict_user", "params": {"minutes": 5}}]}
        self.store.save_rule(d, OWNER_ACTOR)
        ev = Event("message", G1, "group", "گ", 6, "ادمین", None, text="a.com", message_id=1, has_link=True)
        runs = await self.engine.run(ev)
        self.assertFalse(runs[0].results[0].ok)
        self.assertEqual(self.gw.restricted, [])
        ev2 = Event("message", G1, "group", "گ", 7, "عضو", None, text="a.com", message_id=2, has_link=True)
        await self.engine.run(ev2)
        await self.engine.run(ev2)            # cooldown: تکرار فوری اجرا نمی‌شود
        self.assertEqual(len(self.gw.restricted), 1)

    async def test_warn_flow_and_limit(self):
        self.gw.perms[G1] = BotPerms(True, True, True)
        self.store.apply_settings(GLOBAL, {"s.warn.limit": 2}, OWNER_ACTOR, "x")
        ev = Event("message", G1, "group", "گ", 8, "کاربر", None, text="", message_id=1)
        r1 = await self.engine.warn(ev)
        self.assertTrue(r1.ok)
        self.assertIn("1", self.gw.sent[-1]["text"])
        await self.engine.warn(ev)
        self.assertEqual(len(self.gw.restricted), 1)

    async def test_reserved_and_validation(self):
        await self.cb("p:cnew")
        r = await self.say("/panel")
        self.assertIn("رزرو", r.text)

    async def test_global_publish_shows_affected_count(self):
        self.store.apply_settings(str(G2), {"f.welcome.enabled": True}, OWNER_ACTOR, "x")
        await self.cb("p:fs:G")
        await self.cb("p:fT:welcome:en")
        r = await self.cb("p:fsave")
        self.assertIn("1 گروه فعال تغییر می‌کنند", r.text)
        self.assertIn("1 گروه استثنا", r.text)
        self.assertTrue(self.store.feature_enabled(G1, "welcome"))   # هنوز ذخیره نشده
        await self.cb("p:fok")
        self.assertFalse(self.store.feature_enabled(G1, "welcome"))
        self.assertTrue(self.store.feature_enabled(G2, "welcome"))
        # بازگشت به سراسری
        await self.cb(f"p:fs:{G2}")
        r = await self.cb("p:ff:welcome")
        self.assertIn("بازگشت به سراسری", r.text)
        await self.cb("p:fR:welcome:en")
        await self.cb("p:fsave")
        await self.cb("p:fok")
        self.assertFalse(self.store.feature_enabled(G2, "welcome"))

    async def test_history_and_versions(self):
        await self.cb("p:mk:rules")
        await self.cb(f"p:me:rules:G")
        await self.cb("p:et")
        await self.say("قوانین نسخه ۲")
        await self.cb("p:ms")
        await self.cb("p:msc")
        r = await self.cb("p:hist")
        self.assertIn("قوانین", r.text)
        vs = self.store.message_versions("rules", GLOBAL)
        self.assertEqual(len(vs), 2)
        self.store.restore_message("rules", GLOBAL, 1, OWNER_ACTOR)
        self.assertNotIn("نسخه ۲", self.store.get_message("rules", GLOBAL).text)

    async def test_plugin_module_appears_and_runs(self):
        from khan_bot.plugins import load_plugins
        from khan_bot.registry import REG
        self.assertIn("lucky_pick.py", load_plugins(os.path.join(os.path.dirname(__file__), "..", "plugins")))
        self.assertIn("lucky_pick", REG.actions)
        self.assertIn("lucky_pick", REG.features)
        r = await self.cb("p:fs:G")
        self.assertIn("نمونهٔ ماژول", str((await self.cb("p:fs:G")).kb))
        d = {"name": "قرعه", "enabled": True, "priority": 50, "target": "all", "trigger": {"key": "text", "params": {"phrase": "قرعه", "mode": "exact"}},
             "conditions": [], "stop_after": False, "cooldown": 0,
             "actions": [{"key": "lucky_pick", "params": {"items": "چای|قهوه", "prefix": "امروز:"}}]}
        self.store.save_rule(d, OWNER_ACTOR)
        await self.engine.run(Event("message", G1, "group", "گ", 5, "علی", None, text="قرعه", message_id=1))
        self.assertTrue(self.gw.sent[-1]["text"].startswith("امروز:"))

    def test_migration_keeps_data(self):
        from khan_bot.db import DB, MIGRATIONS, SCHEMA_V1
        path = os.path.join(tempfile.mkdtemp(), "m.db")
        db = DB(path, [(1, SCHEMA_V1)])
        db.execute("INSERT INTO groups(chat_id,title) VALUES(1,'x')")
        db.close()
        db = DB(path)
        self.assertEqual(db.version(), MIGRATIONS[-1][0])
        self.assertEqual(db.one("SELECT title FROM groups")["title"], "x")
        self.assertTrue(os.path.exists(path + ".backup-v1"))


if __name__ == "__main__":
    unittest.main()
