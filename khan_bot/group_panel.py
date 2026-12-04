"""پنل کوچک مدیران گروه (داخل خود گروه). هیچ دسترسی سراسری ندارد."""
from __future__ import annotations

from urllib.parse import urlencode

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
        return await self.auth.can_edit_group_settings(chat_id, uid)   # بررسی تازه در هر بار

    def _editable(self, chat_id: int) -> list:
        return [f for f in REG.features.values() if f.key != "fun" and self.store.feature_admin_edit(chat_id, f.key)]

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
        kb = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        kb.extend(adjustments)
        kb.append([B("↩️ بازگشت به پنل", f"g:{chat_id}:back", style="primary")])
        kb.append([B("❌ بستن پنل", f"g:{chat_id}:x", style="danger")])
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
        if cmd in ("manage", "manage2"):
            first = cmd == "manage"
            rows = (
                [[("⚙️ پیکربندی", "settings")],
                 [("👑 مالک‌ها", "run:owners"), ("🛡 ادمین‌ها", "run:admins")],
                 [("📊 فعالیت ادمین‌ها", "run:staff")],
                 [("⭐ عضوهای ویژه", "run:special")],
                 [("⛔ لیست بن", "run:bans"), ("⚠️ لیست سکوت", "run:mutes")],
                 [("⚠️ نمایش اخطار اعضا", "run:warns")]]
                if first else
                [[("📝 قوانین", "run:rules"), ("🔗 اشتراک لینک", "run:invite")],
                 [("🔎 لیست تگ", "run:tags")],
                 [("⬇️ آمار ادد", "run:adds"), ("💬 آمار چت", "run:chat")],
                 [("➕ معافیت ادد", "exempt_add")],
                 [("🟢 معافیت جوین", "exempt_join")],
                 [("🔑 مجوز و دسترسی", "run:permissions")],
                 [("⛔ ورود ممنوع", "run:bans"), ("🔤 فیلتر کلمات", "filter")]]
            )
            kb = [[B(label, f"g:{cid}:{action}", style="success" if (i + j) % 2 == 0 else "danger")
                   for j, (label, action) in enumerate(row)] for i, row in enumerate(rows)]
            nav = B("صفحه بعد »" if first else "« صفحه قبل",
                    f"g:{cid}:{'manage2' if first else 'manage'}", style="success" if first else "danger")
            kb.append([B("↩️ برگشت", f"g:{cid}:back", style="primary"), nav])
            return Reply(f"**💎 مدیریت گروه · صفحهٔ {'۱' if first else '۲'}**\n\nیک گزینه را انتخاب کنید.", kb)
        if cmd in ("exempt_add", "exempt_join", "filter"):
            if cmd == "filter":
                locked = self.store.feature_enabled(cid, "profanity_lock")
                label = "🔒 قفل فحش فعال است" if locked else "🔓 قفل فحش غیرفعال است"
                return Reply(label, [[B("تغییر قفل فحش", f"g:{cid}:t:profanity_lock", style="primary")],
                                     [B("↩️ برگشت", f"g:{cid}:manage2")]])
            body = ("ربات برای ادد کردن عضو سهمیه تعیین نمی‌کند."
                    if cmd == "exempt_add" else "مدیران و مالک گروه از عضویت اجباری معاف‌اند.")
            return Reply(body, [[B("عضویت اجباری", "join:menu")], [B("↩️ برگشت", f"g:{cid}:manage2")]])
        guide = {
            "content": ("🔒 مدیریت محتوا و قفل", "پنل ← تنظیمات\nروی دکمهٔ قفل بزن تا وضعیتش تغییر کند. 🔒 فعال است و 🔓 غیرفعال."),
            "ranks": ("👑 مقام و معافیت اعضا", TOPICS["roles"][1] + "\n\nمدیران گروه از عضویت اجباری معاف‌اند."),
            "group": ("⚙️ مدیریت گروه", "پنل ← مدیریت\nفهرست مدیران، مالک‌ها، اخطارها و آمار را از این بخش ببین.\nپین — روی پیام ریپلای کن تا سنجاق شود."),
            "fun": ("🎮 سرگرمی", TOPICS["fun"][1]),
            "join": ("⬇️ اجباری", TOPICS["access"][1]),
            "perm": ("✉️ محدود و مجوز اعضا", TOPICS["moderation"][1]),
            "clean": ("🗑 پاکسازی پیام و داده", "حذف — روی پیام مورد نظر ریپلای کن.\nحذف ۲۰ — برای حذف ۲۰ پیام اخیر ثبت‌شده.\nربات می‌تواند پیام‌های کمتر از ۴۸ ساعت را حذف کند."),
            "main": ("🏠 دستورات اصلی", TOPICS["stats"][1] + "\n\n" + TOPICS["tools"][1]),
            "owners": ("✏️ دستورات مالکان", "معاون / رفع معاون — فقط مالک اصلی.\nمالک / رفع مالک — برای تعیین یا برداشتن مقام مالک افتخاری.\nبرای تغییر مقام، روی پیام عضو ریپلای کن."),
        }
        if cmd == "help":
            def guide_button(key, style):
                return B(guide[key][0], f"g:{cid}:guide:{key}", style=style)

            return Reply("**💎 به بخش راهنمای ربات خوش آمدید!**\n\nدکمهٔ مورد نظر را انتخاب کنید.", [
                [guide_button("content", "success")],
                [guide_button("ranks", "danger")],
                [guide_button("group", "success")],
                [guide_button("join", "danger"), guide_button("fun", "success")],
                [guide_button("perm", "danger")],
                [guide_button("clean", "success")],
                [guide_button("main", "danger")],
                [guide_button("owners", "success")],
                [B("↩️ تأیید و برگشت", f"g:{cid}:back", style="primary")],
            ])
        if cmd == "guide" and len(parts) == 4 and parts[3] in guide:
            title, body = guide[parts[3]]
            return Reply(f"**{title}**\n\n{body}",
                         [[B("↩️ برگشت به راهنما", f"g:{cid}:help", style="primary")]])
        if cmd == "topic" and len(parts) == 5 and parts[3] in ("manage", "help") and parts[4] in TOPICS:
            title, body = TOPICS[parts[4]]
            return Reply(f"{title}\n\n{body}", [[B("↩️ بازگشت", f"g:{cid}:{parts[3]}")]])
        if cmd == "support":
            return Reply("**💎 پشتیبانی ربات و ارسال تیکت**\n\nدکمهٔ مورد نظر را انتخاب کنید.", [
                [B("گروه پشتیبانی", f"g:{cid}:support_group", style="success")],
                [B("سازنده ربات", f"g:{cid}:support_creator", style="danger")],
                [B("✏️ کانال دستورات", f"g:{cid}:support_channel", style="success")],
                [B("📩 ارسال تیکت", f"g:{cid}:support_ticket", style="danger")],
                [B("↩️ تأیید و برگشت", f"g:{cid}:back", style="primary")],
            ])
        destinations = {
            "support_group": ("گروه پشتیبانی", "start.support"),
            "support_creator": ("سازنده ربات", None),
            "support_channel": ("کانال دستورات", "start.channel"),
            "support_ticket": ("نوشتن تیکت برای سازنده", None),
            "contact": ("تماس با پشتیبانی", "start.support"),
        }
        if cmd in destinations:
            label, key = destinations[cmd]
            url = self.store.get(None, key) if key else SELLER
            if cmd == "contact":
                url = url or SELLER
            if not url:
                return Reply(alert=f"لینک {label} هنوز ثبت نشده است.")
            if cmd == "support_ticket":
                url += "?" + urlencode({"text": "سلام، برای ربات محافظ درخواست پشتیبانی دارم.\nموضوع: \nتوضیحات: "})
            try:
                await self.engine.gw.send_message(user.id, f"💬 {label}",
                                                  buttons=[[{"text": label, "url": url, "style": "primary"}]])
            except GatewayError:
                return Reply(alert="اول در چت خصوصی ربات /start را بزن.")
            return Reply(alert="دکمه در چت خصوصی‌ات فرستاده شد.")
        if cmd == "x":
            return Reply(delete_message=True)
        if cmd == "o":
            return Reply(alert="برای تغییر مقدار، ➖ یا ➕ را بزنید.")
        if cmd in ("t", "n"):
            fkey = parts[3] if len(parts) > 3 else ""
            f = REG.features.get(fkey)
            if not f or fkey == "fun" or not self.store.feature_admin_edit(cid, fkey):   # اجازه هنگام اجرا هم سنجیده می‌شود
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

    async def set_message(self, chat_id: int, user: Actor, key: str, text: str,
                          photo: str | None = None, replace_photo: bool = False) -> str:
        """/setrules و /setwelcome: فقط برای همین گروه، فقط اگر صاحب ربات اجازه داده باشد."""
        if key not in ("rules", "welcome"):
            return "این پیام را مدیر گروه نمی‌تواند تغییر دهد."
        if not await self._allowed(chat_id, user.id):
            return "فقط مدیران گروه می‌توانند این را تغییر دهند."
        fkey = "rules_cmd" if key == "rules" else "welcome"
        if key == "rules" and not self.store.feature_admin_edit(chat_id, fkey):
            return "صاحب ربات اجازهٔ تغییر این پیام را به مدیران گروه نداده است."
        text = (text or "").strip()
        if not text and not photo:
            return "متن را بعد از فرمان بنویسید. مثال:\n/%s متن تازه" % ("setrules" if key == "rules" else "setwelcome")
        if len(text) > 3500:
            return "متن خیلی بلند است."
        cur, _ = self.store.resolve_message(key, chat_id)
        saved_photo = photo if replace_photo else cur.photo if cur else None
        self.store.save_message(key, str(chat_id), text, saved_photo, cur.buttons if cur else [], user)
        return "✅ ذخیره شد و فقط برای همین گروه اعمال می‌شود."
