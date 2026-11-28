"""بخش «پیام‌ها» و «دکمه‌ها و منوها» در پنل."""
from __future__ import annotations

import secrets

from .engine import build_buttons
from .panel_base import B, Out, PanelError, PCtx, Reply, U, paginate, nav_row
from .registry import REG
from .store import GLOBAL, Msg
from .text import SAMPLE_VALUES, clip, render, safe_url, used_vars, vars_for, vars_hint

SCOPE_G = "G"


def _scope(arg: str) -> str:
    return GLOBAL if arg == SCOPE_G else arg


def _arg(scope: str) -> str:
    return SCOPE_G if scope == GLOBAL else scope


class MsgMixin:
    # ------------------------------------------------------------ استودیوی ساخت
    async def c_studio(self, ctx: PCtx) -> Reply:
        return Reply("🧰 استودیوی ساخت\nپیام خوش‌آمد، راهنما و متن‌های دیگر را ویرایش کنید؛ متن تازه بسازید، دکمه اضافه کنید و پیش‌نمایش بگیرید.\n\nقالب‌بندی: برای بولد کردن یک بخش، آن را بین دو جفت ستاره بگذارید؛ نمونه: **متن مهم**. ایموجی‌های پک فعال، در صورت پشتیبانی تلگرام، خودکار پرمیوم می‌شوند.",
                     [[B("✍️ پیام‌های موجود", "p:msgs"), B("➕ ساخت پیام تازه", "p:mnew")],
                      [B("🔘 ساخت و ویرایش دکمه‌ها", "p:btns")],
                      [B("🅱️ راهنمای قالب‌بندی", "p:mguide")],
                      [B("⬅️ پنل", "p:main")]])

    async def c_mguide(self, ctx: PCtx) -> Reply:
        return Reply("🅱️ قالب‌بندی پیام\nبرای برجسته‌کردن یک واژه یا جمله، دور آن **دو ستاره** بگذارید.\nنمونه: خوش آمدید **{نام}**!\n\n➕ «افزودن متن» متن تازه را به انتهای متن فعلی می‌چسباند.\n✨ ایموجی‌های معمولی که در پک فعال باشند، هنگام ارسال به ایموجی پرمیوم تبدیل می‌شوند. برای دیدن نتیجه از «پیش‌نمایش» استفاده کنید.",
                     [[B("✍️ پیام‌ها", "p:msgs"), B("🔘 دکمه‌ها", "p:btns")],
                      [B("⬅️ استودیو", "p:studio")]])

    # ------------------------------------------------------------ فهرست پیام‌ها
    async def c_msgs(self, ctx: PCtx) -> Reply:
        kb = [[B(f"📝 {t}", f"p:mk:{k}")] for k, t in self.store.list_message_keys()]
        kb.append([B("➕ پیام تازه (سفارشی)", "p:mnew")])
        kb.append([B("⬅️ برگشت", "p:main")])
        return Reply("📝 پیام‌ها\nکدام پیام را می‌خواهید ببینید یا عوض کنید؟", kb)

    async def c_mnew(self, ctx: PCtx) -> Reply:
        if not self.auth.can_global(ctx.user.id):
            raise PanelError("ساخت پیام تازه فقط برای صاحب ربات یا مدیر دارای دسترسی سراسری است.")
        ctx.st["await"] = "m_newtitle"
        return Reply("یک نام برای پیام تازه بنویسید (مثلاً: ساعات کاری):", [[B("✖️ لغو", "p:mx")]])

    async def i_m_newtitle(self, ctx, text, photo, fwd):
        title = (text or "").strip()
        if not title or len(title) > 40:
            return Reply("نام باید بین ۱ تا ۴۰ حرف باشد. دوباره بنویسید:", [[B("✖️ لغو", "p:mx")]])
        ctx.st.pop("await", None)
        m = self.store.create_custom_message(title, ctx.user)
        return await self.open_editor(ctx, m.key, GLOBAL)

    async def c_mk(self, ctx: PCtx, key: str) -> Reply:
        title = self.store.message_title(key)
        if key == "start":
            return await self.open_editor(ctx, key, GLOBAL)
        n = len(self.store.override_scopes(key))
        kb = []
        if self.auth.can_global(ctx.user.id):
            kb.append([B("🌐 همهٔ گروه‌ها (سراسری)", f"p:me:{key}:{SCOPE_G}")])
        kb.append([B("📍 یک گروه مشخص", f"p:mpick:{key}")])
        kb.append([B("⬅️ برگشت", "p:msgs")])
        return Reply(f"«{title}»\nاین پیام را برای کجا می‌خواهید عوض کنید؟\n(گروه‌هایی که نسخهٔ اختصاصی دارند: {n})", kb)

    async def c_mpick(self, ctx: PCtx, key: str) -> Reply:
        return await self.start_pick(ctx, "msg", f"p:mk:{key}", key=key)

    # ------------------------------------------------------------ ویرایشگر
    async def c_me(self, ctx: PCtx, key: str, scope: str) -> Reply:
        return await self.open_editor(ctx, key, _scope(scope))

    async def open_editor(self, ctx: PCtx, key: str, scope: str) -> Reply:
        if not self.auth.can_edit_scope(ctx.user.id, scope):
            raise PanelError("برای تغییر پیام‌های سراسری دسترسی ندارید.")
        if scope != GLOBAL and key == "start":
            raise PanelError("پیام /start فقط سراسری است.")
        msg, src = (self.store.resolve_message(key, int(scope)) if scope != GLOBAL
                    else (self.store.get_message(key, GLOBAL), "global"))
        if not msg:
            raise PanelError("این پیام پیدا نشد.")
        ctx.st["m"] = {"key": key, "scope": scope, "text": msg.text, "photo": msg.photo,
                       "buttons": msg.buttons, "src": src, "dirty": False}
        ctx.st.pop("await", None)
        return self.editor_screen(ctx)

    def _draft(self, ctx: PCtx) -> dict:
        d = ctx.st.get("m")
        if not d:
            raise PanelError("ویرایشی باز نیست؛ از «پیام‌ها» شروع کنید.")
        return d

    def editor_screen(self, ctx: PCtx, note: str = "") -> Reply:
        d = self._draft(ctx)
        title = self.store.message_title(d["key"])
        where = "🌐 همهٔ گروه‌ها (سراسری)" if d["scope"] == GLOBAL else f"📍 گروه «{self.store.group_title(d['scope'])}»"
        lines = [f"✏️ ویرایش «{title}»", f"محدوده: {where}"]
        if d["scope"] != GLOBAL:
            lines.append("منبع فعلی: " + ("نسخهٔ اختصاصی همین گروه" if d["src"] == "group"
                                         else "هنوز اختصاصی نیست؛ از متن سراسری شروع شده (با ذخیره، اختصاصی می‌شود)"))
        lines += ["", "—— متن ——", clip(d["text"], 500) or "(خالی)", "—————",
                  f"🖼 عکس: {'دارد' if d['photo'] else 'ندارد'}   🔘 دکمه‌ها: {len(d['buttons'])}",
                  "متغیرهای این پیام: " + vars_hint(vars_for(d["key"]))]
        bad = used_vars(d["text"]) - set(vars_for(d["key"])) - set(SAMPLE_VALUES)
        if bad:
            lines.append("⚠️ متغیر ناشناخته: " + " ".join("{%s}" % b for b in sorted(bad)))
        if d["dirty"]:
            lines.append("⚠️ تغییرات هنوز ذخیره نشده‌اند و روی هیچ گروهی اثر ندارند.")
        if note:
            lines.append(note)
        kb = [[B("✏️ بازنویسی متن", "p:et"), B("➕ افزودن متن", "p:ma")],
              [B("🖼 عکس", "p:ep"), B("🔘 دکمه‌ها", "p:eb")],
              [B("👁 پیش‌نمایش", "p:ev"), B("🅱️ قالب‌بندی", "p:mguide")],
              [B("💾 ذخیره", "p:ms"), B("🕘 نسخه‌ها", "p:mv")]]
        if d["scope"] != GLOBAL and d["src"] == "group":
            kb.append([B("↩️ بازگشت به تنظیم سراسری", "p:mrv")])
        kb.append([B("⬅️ برگشت", f"p:mk:{d['key']}" if d["key"] != "start" else "p:msgs"), B("✖️ لغو", "p:mx")])
        return Reply("\n".join(lines), kb)

    async def c_med(self, ctx: PCtx) -> Reply:
        ctx.st.pop("await", None)
        ctx.st.pop("tmp", None)
        return self.editor_screen(ctx)

    async def c_mx(self, ctx: PCtx) -> Reply:
        for k in ("m", "await", "tmp"):
            ctx.st.pop(k, None)
        return Reply("لغو شد؛ هیچ تغییری ذخیره نشد.", [[B("⬅️ پنل", "p:main")]])

    async def c_et(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        ctx.st["await"] = "m_text"
        return Reply("متن تازه را بفرستید (فارسی، چند خط و ایموجی مجاز است).\nمتغیرهای قابل استفاده در این پیام:\n"
                     + vars_hint(vars_for(d["key"])), [[B("⬅️ برگشت", "p:med"), B("✖️ لغو", "p:mx")]])

    async def i_m_text(self, ctx, text, photo, fwd):
        d = self._draft(ctx)
        if not text or not text.strip():
            return Reply("لطفاً متن را بنویسید:", [[B("⬅️ برگشت", "p:med"), B("✖️ لغو", "p:mx")]])
        if len(text) > 3800:
            return Reply("متن خیلی بلند است (حداکثر ۳۸۰۰ حرف). کوتاه‌تر بفرستید:", [[B("⬅️ برگشت", "p:med")]])
        d["text"], d["dirty"] = text, True
        ctx.st.pop("await", None)
        return self.editor_screen(ctx)

    async def c_ma(self, ctx: PCtx) -> Reply:
        self._draft(ctx)
        ctx.st["await"] = "m_append"
        return Reply("متنی را که می‌خواهید به انتهای پیام افزوده شود بفرستید:",
                     [[B("⬅️ برگشت", "p:med"), B("✖️ لغو", "p:mx")]])

    async def i_m_append(self, ctx, text, photo, fwd):
        d = self._draft(ctx)
        addition = (text or "").strip()
        if not addition:
            return Reply("لطفاً متن افزوده را بنویسید:", [[B("⬅️ برگشت", "p:med")]])
        combined = (d["text"].rstrip() + "\n" + addition).strip() if d["text"].strip() else addition
        if len(combined) > 3800:
            return Reply("پس از افزودن، متن از ۳۸۰۰ حرف بیشتر می‌شود. متن کوتاه‌تری بفرستید:",
                         [[B("⬅️ برگشت", "p:med")]])
        d["text"], d["dirty"] = combined, True
        ctx.st.pop("await", None)
        return self.editor_screen(ctx)

    async def c_ep(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        ctx.st["await"] = "m_photo"
        kb = [[B("⬅️ برگشت", "p:med"), B("✖️ لغو", "p:mx")]]
        if d["photo"]:
            kb.insert(0, [B("🗑 حذف عکس", "p:epx")])
        return Reply("یک عکس بفرستید. اگر برای عکس کپشن بنویسید و متن پیام خالی باشد، کپشن به‌عنوان متن می‌نشیند.", kb)

    async def i_m_photo(self, ctx, text, photo, fwd):
        d = self._draft(ctx)
        if not photo:
            return Reply("لطفاً یک عکس بفرستید (نه فایل).", [[B("⬅️ برگشت", "p:med")]])
        d["photo"], d["dirty"] = photo, True
        if text and not d["text"].strip():
            d["text"] = text
        ctx.st.pop("await", None)
        return self.editor_screen(ctx)

    async def c_epx(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        d["photo"], d["dirty"] = None, True
        ctx.st.pop("await", None)
        return self.editor_screen(ctx)

    async def c_ev(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        text = render(d["text"], SAMPLE_VALUES)
        rows = []
        for i, b in enumerate(d["buttons"]):
            item = U(b["label"], b["target"]) if b["kind"] == "url" else B(b["label"], f"p:pv:{i}")
            if not rows or b.get("newrow", True):
                rows.append([item])
            else:
                rows[-1].append(item)
        r = self.editor_screen(ctx, "👁 پیش‌نمایش در پیام بعدی فرستاده شد (با نام نمونهٔ «علی» و «گروه نمونه»).")
        r.outs.append(Out(text or "(بدون متن)", d["photo"], rows or None))
        return r

    async def c_pv(self, ctx: PCtx, i: str) -> Reply:
        d = self._draft(ctx)
        try:
            b = d["buttons"][int(i)]
        except (ValueError, IndexError):
            return Reply(alert="دکمه پیدا نشد.")
        return Reply(alert="پیش‌نمایش است. در پیام واقعی: " + self.describe_button(b, short=True))

    # ------------------------------------------------------------ ذخیره
    async def c_ms(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        if not d["text"].strip() and not d["photo"]:
            raise PanelError("پیام نباید کاملاً خالی باشد.")
        if not self.auth.can_edit_scope(ctx.user.id, d["scope"]):
            raise PanelError("برای این محدوده دسترسی ندارید.")
        if d["scope"] == GLOBAL and d["key"] != "start":
            follow = len([g for g in self.store.list_groups(True)
                          if not self.store.get_message(d["key"], str(g.chat_id))])
            over = len(self.store.list_groups(True)) - follow
            return Reply(f"📣 انتشار سراسری «{self.store.message_title(d['key'])}»\n"
                         f"• در {follow} گروه فعال دیده می‌شود (گروه‌هایی که نسخهٔ اختصاصی ندارند).\n"
                         f"• {over} گروه نسخهٔ اختصاصی دارند و تغییر نمی‌کنند.\nمنتشر شود؟",
                         [[B("✅ انتشار", "p:msc")], [B("⬅️ برگشت", "p:med"), B("✖️ لغو", "p:mx")]])
        return await self.c_msc(ctx)

    async def c_msc(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        if not self.auth.can_edit_scope(ctx.user.id, d["scope"]):
            raise PanelError("برای این محدوده دسترسی ندارید.")
        m = self.store.save_message(d["key"], d["scope"], d["text"], d["photo"], d["buttons"], ctx.user)
        for k in ("m", "await", "tmp"):
            ctx.st.pop(k, None)
        where = "برای همهٔ گروه‌ها" if d["scope"] == GLOBAL else f"فقط برای گروه «{self.store.group_title(d['scope'])}»"
        return Reply(f"✅ ذخیره و منتشر شد ({where}) — نسخهٔ {m.version}.", [[B("📝 پیام‌ها", "p:msgs"), B("⬅️ پنل", "p:main")]])

    async def c_mrv(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        g, _ = self.store.get_message(d["key"], GLOBAL), None
        return Reply("↩️ بازگشت به تنظیم سراسری\nنسخهٔ اختصاصی این گروه حذف می‌شود و این گروه از این پس همین متنِ سراسری را می‌بیند:\n\n«"
                     + clip(g.text, 200) + "»\n\n(نسخهٔ اختصاصی در «نسخه‌ها» می‌ماند و می‌توان برگرداند.)",
                     [[B("✅ بله، برگرد", "p:mrvok")], [B("⬅️ برگشت", "p:med")]])

    async def c_mrvok(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        if not self.auth.can_edit_scope(ctx.user.id, d["scope"]) or d["scope"] == GLOBAL:
            raise PanelError("این کار ممکن نیست.")
        self.store.delete_override(d["key"], d["scope"], ctx.user)
        ctx.st.pop("m", None)
        return Reply("✅ این گروه دوباره از پیام سراسری پیروی می‌کند.", [[B("📝 پیام‌ها", "p:msgs")]])

    async def c_mv(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        vs = self.store.message_versions(d["key"], d["scope"])
        kb = [[B(f"نسخهٔ {v['version']} — {self.store.t(v['ts'])}", f"p:mvv:{v['version']}")] for v in vs]
        kb.append([B("⬅️ برگشت", "p:med")])
        return Reply("🕘 نسخه‌های ذخیره‌شده (تازه‌ترین بالا):" if vs else "هنوز نسخه‌ای ذخیره نشده است.", kb)

    async def c_mvv(self, ctx: PCtx, ver: str) -> Reply:
        d = self._draft(ctx)
        v = next((x for x in self.store.message_versions(d["key"], d["scope"], 50) if x["version"] == int(ver)), None)
        if not v:
            raise PanelError("نسخه پیدا نشد.")
        return Reply(f"نسخهٔ {ver} — {self.store.t(v['ts'])}\n\n{clip(v['data']['text'], 600)}\n\n"
                     f"دکمه‌ها: {len(v['data'].get('buttons', []))}",
                     [[B("♻️ بازگردانی این نسخه", f"p:mvr:{ver}")], [B("⬅️ برگشت", "p:mv")]])

    async def c_mvr(self, ctx: PCtx, ver: str) -> Reply:
        d = self._draft(ctx)
        if not self.auth.can_edit_scope(ctx.user.id, d["scope"]):
            raise PanelError("دسترسی ندارید.")
        m = self.store.restore_message(d["key"], d["scope"], int(ver), ctx.user)
        if not m:
            raise PanelError("نسخه پیدا نشد.")
        return await self.open_editor(ctx, d["key"], d["scope"])

    # ------------------------------------------------------------ دکمه‌ها
    def describe_button(self, b: dict, short=False) -> str:
        where = ("پاسخ زیر همان پیام، در همان چت (برای همه دیده می‌شود)" if b.get("delivery", "chat") == "chat"
                 else "پاسخ فقط برای کسی که دکمه را زد، در چت خصوصی او")
        if b["kind"] == "url":
            return f"رفتن به لینک {b['target']}"
        if b["kind"] == "message":
            what = f"باز شدن پیام «{self.store.message_title(b['target'])}»"
        elif b["target"] in ("rules", "help"):
            what = f"اجرای فرمان /{b['target']}"
        else:
            r = self.store.get_rule(int(b["target"][5:])) if b["target"].startswith("rule:") else None
            what = f"اجرای فرمان «{r.name if r else 'حذف‌شده'}»"
        return f"{what} — {where}"

    def buttons_screen(self, ctx: PCtx, note="") -> Reply:
        d = self._draft(ctx)
        lines = ["🔘 دکمه‌های این پیام:"]
        kb = []
        for i, b in enumerate(d["buttons"]):
            lines.append(f"{i + 1}) «{b['label']}» ← {self.describe_button(b)}" + ("" if b.get("newrow", True) else "  (کنار دکمهٔ قبلی)"))
            kb.append([B(f"{i + 1} 🗑", f"p:bX:{i}"), B("⬆️", f"p:bU:{i}"), B("⬇️", f"p:bD:{i}")])
        if not d["buttons"]:
            lines.append("هنوز دکمه‌ای ندارد.")
        if note:
            lines.append(note)
        kb.append([B("➕ دکمهٔ تازه", "p:bA")])
        kb.append([B("⬅️ برگشت", "p:med")])
        return Reply("\n".join(lines), kb)

    async def c_eb(self, ctx: PCtx) -> Reply:
        ctx.st.pop("tmp", None)
        ctx.st.pop("await", None)
        return self.buttons_screen(ctx)

    async def c_bA(self, ctx: PCtx) -> Reply:
        d = self._draft(ctx)
        if len(d["buttons"]) >= 12:
            raise PanelError("حداکثر ۱۲ دکمه برای هر پیام.")
        ctx.st["tmp"] = {}
        ctx.st["await"] = "b_label"
        return Reply("نوشتهٔ روی دکمه چه باشد؟ (مثلاً: قوانین گروه)", [[B("⬅️ برگشت", "p:eb")]])

    async def i_b_label(self, ctx, text, photo, fwd):
        label = (text or "").strip()
        if not label or len(label) > 40:
            return Reply("نوشتهٔ دکمه باید بین ۱ تا ۴۰ حرف باشد. دوباره بنویسید:", [[B("⬅️ برگشت", "p:eb")]])
        ctx.st["tmp"]["label"] = label
        ctx.st.pop("await", None)
        return Reply(f"دکمهٔ «{label}» با زدن چه کاری بکند؟",
                     [[B("📄 یک پیام دیگر را باز کند", "p:bk:m")], [B("⚡ یک فرمان را اجرا کند", "p:bk:c")],
                      [B("🔗 به یک لینک برود", "p:bk:u")], [B("⬅️ برگشت", "p:eb")]])

    async def c_bk(self, ctx: PCtx, kind: str) -> Reply:
        tmp = ctx.st.get("tmp")
        if tmp is None:
            raise PanelError("دوباره از «دکمهٔ تازه» شروع کنید.")
        tmp["kind"] = {"m": "message", "c": "command", "u": "url"}[kind]
        if kind == "u":
            ctx.st["await"] = "b_url"
            return Reply("آدرس لینک را بفرستید (با https:// شروع شود):", [[B("⬅️ برگشت", "p:eb")]])
        if kind == "m":
            kb = [[B(f"📝 {t}", f"p:bm:{k}")] for k, t in self.store.list_message_keys()]
            kb.append([B("⬅️ برگشت", "p:eb")])
            return Reply("کدام پیام باز شود؟ (در گروه، نسخهٔ همان گروه نشان داده می‌شود؛ اگر نداشت، نسخهٔ سراسری)", kb)
        kb = [[B("/rules — قوانین گروه", "p:bc:rules")], [B("/help — راهنما", "p:bc:help")]]
        for r in self.store.list_rules():
            if r.trigger.get("key") == "command":
                kb.append([B(f"فرمان «{r.trigger['params']['name']}»", f"p:bc:r{r.id}")])
        kb.append([B("⬅️ برگشت", "p:eb")])
        return Reply("کدام فرمان اجرا شود؟ (فقط فرمان‌های مجاز؛ فرمان‌های مدیریتی در این فهرست نیستند)", kb)

    async def i_b_url(self, ctx, text, photo, fwd):
        url = safe_url(text or "")
        if not url:
            return Reply("آدرس معتبر نیست. باید با https:// یا t.me/ شروع شود:", [[B("⬅️ برگشت", "p:eb")]])
        ctx.st["tmp"]["target"] = url
        ctx.st.pop("await", None)
        return self._ask_newrow(ctx)

    async def c_bm(self, ctx: PCtx, key: str) -> Reply:
        ctx.st["tmp"]["target"] = key
        return self._ask_delivery()

    async def c_bc(self, ctx: PCtx, what: str) -> Reply:
        ctx.st["tmp"]["target"] = what if what in ("rules", "help") else f"rule:{what[1:]}"
        return self._ask_delivery()

    def _ask_delivery(self) -> Reply:
        return Reply("جواب دکمه کجا و برای چه کسی نشان داده شود؟",
                     [[B("💬 زیر همان پیام، در همان چت (همه می‌بینند)", "p:bd:chat")],
                      [B("🔒 فقط برای کسی که زد، در خصوصی او", "p:bd:priv")],
                      [B("⬅️ برگشت", "p:eb")]])

    async def c_bd(self, ctx: PCtx, how: str) -> Reply:
        ctx.st["tmp"]["delivery"] = "chat" if how == "chat" else "private"
        return self._ask_newrow(ctx)

    def _ask_newrow(self, ctx) -> Reply:
        return Reply("دکمه کجا قرار بگیرد؟",
                     [[B("⬇️ در ردیف تازه", "p:bn:1")], [B("↔️ کنار دکمهٔ قبلی", "p:bn:0")], [B("⬅️ برگشت", "p:eb")]])

    async def c_bn(self, ctx: PCtx, flag: str) -> Reply:
        d, tmp = self._draft(ctx), ctx.st.get("tmp") or {}
        if not all(k in tmp for k in ("label", "kind", "target")):
            raise PanelError("دوباره از «دکمهٔ تازه» شروع کنید.")
        d["buttons"].append({"uid": secrets.token_hex(3), "label": tmp["label"], "kind": tmp["kind"],
                             "target": tmp["target"], "delivery": tmp.get("delivery", "chat"),
                             "newrow": flag == "1" or not d["buttons"]})
        d["dirty"] = True
        ctx.st.pop("tmp", None)
        return self.buttons_screen(ctx, "✅ دکمه اضافه شد (هنوز ذخیره نشده).")

    def _idx(self, ctx, i) -> int:
        d = self._draft(ctx)
        n = int(i)
        if not 0 <= n < len(d["buttons"]):
            raise PanelError("دکمه پیدا نشد.")
        return n

    async def c_bX(self, ctx: PCtx, i: str) -> Reply:
        d = self._draft(ctx)
        d["buttons"].pop(self._idx(ctx, i))
        d["dirty"] = True
        return self.buttons_screen(ctx)

    async def c_bU(self, ctx: PCtx, i: str) -> Reply:
        d, n = self._draft(ctx), self._idx(ctx, i)
        if n > 0:
            d["buttons"][n - 1], d["buttons"][n] = d["buttons"][n], d["buttons"][n - 1]
            d["dirty"] = True
        return self.buttons_screen(ctx)

    async def c_bD(self, ctx: PCtx, i: str) -> Reply:
        d, n = self._draft(ctx), self._idx(ctx, i)
        if n < len(d["buttons"]) - 1:
            d["buttons"][n + 1], d["buttons"][n] = d["buttons"][n], d["buttons"][n + 1]
            d["dirty"] = True
        return self.buttons_screen(ctx)

    # صفحهٔ «دکمه‌ها و منوها» در پنل اصلی
    async def c_btns(self, ctx: PCtx, page: str = "0") -> Reply:
        rows = []
        for k, t in self.store.list_message_keys():
            m = self.store.get_message(k, GLOBAL)
            rows.append(B(f"🔘 {t} ({len(m.buttons)} دکمه)", f"p:btnk:{k}"))
        part, pg, pages = paginate(rows, int(page), 8)
        kb = [[b] for b in part] + nav_row("p:btns", pg, pages) + [[B("⬅️ برگشت", "p:main")]]
        return Reply("🔘 دکمه‌ها و منوها\nپیامی را انتخاب کنید تا دکمه‌هایش را بسازید یا مرتب کنید:", kb)

    async def c_btnk(self, ctx: PCtx, key: str) -> Reply:
        if key == "start" or self.auth.can_global(ctx.user.id):
            r = await self.open_editor(ctx, key, GLOBAL)
        else:
            return await self.c_mk(ctx, key)
        return await self.c_eb(ctx)
