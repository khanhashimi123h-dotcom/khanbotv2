"""پنل کوچک مدیران گروه (داخل خود گروه). هیچ دسترسی سراسری ندارد."""
from __future__ import annotations

from .engine import Engine
from .panel_base import B, Reply
from .registry import REG
from .store import Actor, Store, k_admin, k_enabled, k_setting
from .text import used_vars, vars_for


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
        return self.screen(chat_id)

    def screen(self, chat_id: int, note: str = "") -> Reply:
        feats = self._editable(chat_id)
        lines = [f"⚙️ تنظیمات گروه «{self.store.group_title(chat_id)}»"]
        if note:
            lines.append(note)
        if not feats:
            lines.append("صاحب ربات هنوز اجازهٔ تغییر هیچ قابلیتی را به مدیران گروه نداده است.")
        kb = [[B("🔐 عضویت اجباری", "join:menu")]]
        for f in feats:
            on = self.store.feature_enabled(chat_id, f.key)
            kb.append([B(f"{'✅' if on else '⛔'} {f.label}", f"g:{chat_id}:t:{f.key}")])
            for s in f.settings:
                v = self.store.setting_value(chat_id, f.key, s.key)
                kb.append([B("➖", f"g:{chat_id}:n:{f.key}:{s.key}:-"), B(f"{s.label}: {v}", f"g:{chat_id}:o"),
                           B("➕", f"g:{chat_id}:n:{f.key}:{s.key}:+")])
        kb.append([B("بستن", f"g:{chat_id}:x")])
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
        if cmd == "back":
            return self.screen(cid)
        if cmd == "x":
            return Reply("بسته شد.")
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
