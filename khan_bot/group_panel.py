"""پنل کوچک مدیران گروه (داخل خود گروه). هیچ دسترسی سراسری ندارد."""
from __future__ import annotations

from .admin_guide import TOPICS
from .content_locks import LOCKS
from .start_menu import SELLER
from .gateway import GatewayError
from .engine import Engine
from .panel_base import B, Reply
from .registry import REG
from .store import Actor, Store, k_enabled, k_setting


class GroupPanel:
    def __init__(self, store: Store, engine: Engine):
        self.store, self.engine, self.auth = store, engine, engine.auth

    async def _allowed(self, chat_id: int, uid: int) -> bool:
        return await self.auth.is_group_staff(chat_id, uid)   # بررسی تازه در هر بار

    def _editable(self, chat_id: int) -> list:
        return [f for f in REG.features.values() if self.store.feature_admin_edit(chat_id, f.key)]

    async def open(self, chat_id: int, user: Actor) -> Reply:
        if not await self._allowed(chat_id, user.id):
            return Reply(alert="فقط مدیران گروه می‌توانند این بخش را باز کنند.")
        return self.home(chat_id)

    def home(self, cid: int) -> Reply:
        return Reply("**┈┅━━⊷⊰ پنل ربات ⊱⊶━━┅┈**\n\n✍دکمه مورد نظر را انتخاب کنید :", [
            [B("🛡 مدیریت", f"g:{cid}:manage", style="success"), B("⚙️ تنظیمات", f"g:{cid}:settings", style="danger")],
            [B("💬 پشتیبانی", f"g:{cid}:support", style="success"), B("📖 راهنما", f"g:{cid}:help", style="danger")],
            [B("❌ بستن پنل", f"g:{cid}:x", style="primary")],
        ])

    def screen(self, chat_id: int, note: str = "") -> Reply:
        feats = self._editable(chat_id)
        lines = [f"⚙️ پنل گروه «{self.store.group_title(chat_id)}»"]
        if note:
            lines.append(note)
        if not feats:
            lines.append("یک گزینه را انتخاب کن.")
        locks = []
        for feature in feats:
            if feature.key in LOCKS:
                locked = self.store.feature_enabled(chat_id, feature.key)
                icon = "🔒" if locked else "🔓"
                locks.append(B(f"{icon} {feature.label}", f"g:{chat_id}:t:{feature.key}",
                               style="danger" if locked else "success"))
        if locks:
            lines.append("🔒 بسته   •   🔓 باز")
        buttons = locks + [B("🔐 عضویت اجباری", "join:menu", style="primary")]
        adjustments = []
        for feature in feats:
            if feature.key in LOCKS:
                continue
            on = self.store.feature_enabled(chat_id, feature.key)
            icon = "✅" if on else "⛔"
            buttons.append(B(f"{icon} {feature.label}", f"g:{chat_id}:t:{feature.key}",
                             style="success" if on else "danger"))
            for setting in feature.settings:
                value = self.store.setting_value(chat_id, feature.key, setting.key)
                lines.append(f"{setting.label} • {value}")
                label = "حد پیام" if feature.key == "anti_spam" else setting.label
                prefix = f"g:{chat_id}:n:{feature.key}:{setting.key}"
                adjustments.append([
                    B(f"➖ {label} {value}", f"{prefix}:-", style="danger"),
                    B(f"➕ {label} {value}", f"{prefix}:+", style="success"),
                ])
        buttons.append(B("↩️ بازگشت به پنل", f"g:{chat_id}:back", style="primary"))
        kb = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        kb[-1:-1] = adjustments
        return Reply("\n".join(lines), kb)

    async def callback(self, msg_chat_id: int, user: Actor, data: str) -> Reply:
        parts = data.split(":")
        try:
            cid = int(parts[1])
        except (IndexError, ValueError):
            return Reply(alert="دکمه معتبر نیست.")
        if cid != msg_chat_id:
            return Reply(alert="این دکمه مال گروه دیگری است و اینجا کار نمی‌کند.")
        if not await self._allowed(cid, user.id):
            return Reply(alert="فقط مدیران همین گروه می‌توانند این را تغییر دهند.")
        cmd = parts[2] if len(parts) > 2 else ""
        actor = user
        back = [B("↩️ بازگشت به پنل", f"g:{cid}:back")]
        if cmd == "back":
            return self.home(cid)
        if cmd == "settings":
            return self.screen(cid)
        if cmd in ("manage", "help"):
            keys = ("roles", "moderation", "access", "stats") if cmd == "manage" else tuple(TOPICS)
            buttons = [B(TOPICS[key][0], f"g:{cid}:topic:{cmd}:{key}") for key in keys]
            rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
            if cmd == "manage":
                rows.insert(0, [B("🔐 عضویت اجباری", "join:menu")])
            return Reply("مدیریت گروه" if cmd == "manage" else "راهنمای گروه", rows + [back])
        if cmd == "topic" and len(parts) == 5 and parts[3] in ("manage", "help") and parts[4] in TOPICS:
            title, body = TOPICS[parts[4]]
            return Reply(f"{title}\n\n{body}", [[B("↩️ بازگشت", f"g:{cid}:{parts[3]}")]])
        if cmd == "support":
            url = self.store.get(None, "start.support")
            label = "ورود به گروه پشتیبانی" if url else "تماس با سازنده"
            return Reply("💬 پشتیبانی", [[B(label, f"g:{cid}:contact")], back])
        if cmd == "contact":
            url = self.store.get(None, "start.support") or SELLER
            try:
                await self.engine.gw.send_message(user.id, "💬 پشتیبانی", buttons=[[{"text": "تماس با پشتیبانی", "url": url}]])
            except GatewayError:
                return Reply(alert="اول در چت خصوصی ربات /start را بزن.")
            return Reply(alert="لینک پشتیبانی در چت خصوصی‌ات فرستاده شد.")
        if cmd == "x":
            return Reply(delete_message=True)
        if cmd == "o":
            return Reply(alert="برای تغییر مقدار، ➖ یا ➕ را بزنید.")
        if cmd in ("t", "n"):
            fkey = parts[3] if len(parts) > 3 else ""
            f = REG.features.get(fkey)
            if not f or not self.store.feature_admin_edit(cid, fkey):   # اجازه هنگام اجرا هم سنجیده می‌شود
                return Reply(alert="صاحب ربات اجازهٔ تغییر این قابلیت را به مدیران گروه نداده است.")
            if cmd == "t":
                new = not self.store.feature_enabled(cid, fkey)
                self.store.apply_settings(str(cid), {k_enabled(fkey): new}, actor,
                                          f"مدیر گروه «{f.label}» را در «{self.store.group_title(cid)}» {'روشن' if new else 'خاموش'} کرد")
                return self.screen(cid)
            s = next((x for x in f.settings if x.key == parts[4]), None)
            if not s:
                return Reply(alert="تنظیم معتبر نیست.")
            cur = int(self.store.setting_value(cid, fkey, s.key))
            new = max(s.min, min(s.max, cur + (s.step if parts[5] == "+" else -s.step)))
            if new != cur:
                self.store.apply_settings(str(cid), {k_setting(fkey, s.key): new}, actor,
                                          f"مدیر گروه «{s.label}» را در «{self.store.group_title(cid)}» از {cur} به {new} تغییر داد")
            return self.screen(cid)
        return Reply(alert="دکمه معتبر نیست.")

    async def set_message(self, chat_id: int, user: Actor, key: str, text: str) -> str:
        """/setrules و /setwelcome: فقط برای همین گروه، فقط اگر صاحب ربات اجازه داده باشد."""
        if key not in ("rules", "welcome"):
            return "این پیام را مدیر گروه نمی‌تواند تغییر دهد."
        if not await self._allowed(chat_id, user.id):
            return "فقط مدیران گروه می‌توانند این را تغییر دهند."
        fkey = "rules_cmd" if key == "rules" else "welcome"
        if not self.store.feature_admin_edit(chat_id, fkey):
            return "صاحب ربات اجازهٔ تغییر این پیام را به مدیران گروه نداده است."
        text = (text or "").strip()
        if not text:
            return "متن را بعد از فرمان بنویسید. مثال:\n/%s متن تازه" % ("setrules" if key == "rules" else "setwelcome")
        if len(text) > 3500:
            return "متن خیلی بلند است."
        cur, _ = self.store.resolve_message(key, chat_id)
        self.store.save_message(key, str(chat_id), text, cur.photo if cur else None, cur.buttons if cur else [], user)
        return "✅ ذخیره شد و فقط برای همین گروه اعمال می‌شود."
