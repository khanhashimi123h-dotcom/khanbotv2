"""صفحهٔ اصلی، انتخاب گروه، گروه‌ها، قابلیت‌ها، مدیران و تاریخچه."""
from __future__ import annotations

from .engine import rule_needs
from .gateway import GatewayError
from .panel_base import B, PanelError, PCtx, Reply, nav_row, paginate, to_int
from .registry import PERM_LABELS, REG
from .store import GLOBAL, RESET, MISSING, k_admin, k_enabled, k_setting
from .store import Actor

SRC = {"group": "تنظیم اختصاصی این گروه", "global": "تنظیم سراسری", "default": "پیش‌فرض ربات",
       "draft": "تغییر ذخیره‌نشدهٔ شما"}


def yn(v) -> str:
    return "روشن ✅" if v else "خاموش ⛔"


class AdminMixin:
    # ------------------------------------------------------------ صفحهٔ اصلی
    async def open(self, user) -> Reply:
        level = self.auth.panel_level(user.id)
        if not level:
            return Reply("این پنل فقط برای صاحب ربات است.")
        st = self.store.get_state(user.id)
        st.pop("await", None)
        self.store.set_state(user.id, st)
        return self.main_screen(level)

    def main_screen(self, level: str) -> Reply:
        groups = self.store.list_groups(active_only=True)
        kb = [[B("🧰 استودیوی ساخت پیام", "p:studio")],
              [B("👥 گروه‌ها", "p:grp"), B("🕘 تاریخچه", "p:hist")]]
        if level == "owner":
            kb.insert(1, [B("🔐 درخواست دسترسی گروه‌ها", "p:access")])
            kb.insert(2, [B("🛡 مدیران ربات", "p:mgrs")])
            kb.insert(3, [B("🎨 ایموجی‌های کارت آیدی", "p:pemoji")])
        kb.append([B("✖️ بستن", "p:close")])
        who = "صاحب ربات" if level == "owner" else "مدیر ربات"
        return Reply(f"👑 پنل مدیریت — {who}\n📊 {len(groups)} گروه فعال\nپیام‌ها، دکمه‌ها و متن‌های گروه را بدون کدنویسی تنظیم کنید:", kb)

    async def c_main(self, ctx: PCtx) -> Reply:
        ctx.st.pop("await", None)
        return self.main_screen(ctx.level)

    async def c_close(self, ctx: PCtx) -> Reply:
        ctx.st.clear()
        return Reply("پنل بسته شد. برای باز کردن دوباره /panel را بفرستید.")

    async def c_noop(self, ctx: PCtx) -> Reply:
        return Reply(alert=" ")

    # ------------------------------------------------------------ ایموجی‌های کارت آیدی
    _PROFILE_EMOJIS = {
        "name": ("نام کاربر", "🇩🇯"), "id": ("شناسه", "🔥"),
        "today": ("فعالیت امروز", "⭐️"), "yesterday": ("فعالیت دیروز", "⭐️"),
        "total": ("فعالیت کل", "💛"), "add_today": ("ادد امروز", "🩵"),
        "add_total": ("ادد کل", "🌸"), "rank": ("رتبه", "🌱"),
        "role": ("مقام", "🖤"), "nickname": ("لقب", "💜"), "info": ("یادداشت آمار", "ℹ️"),
    }

    async def c_pemoji(self, ctx: PCtx) -> Reply:
        self._owner_only(ctx)
        rows, keys = [], list(self._PROFILE_EMOJIS.items())
        for start in range(0, len(keys), 2):
            row = []
            for key, (label, default) in keys[start:start + 2]:
                value = self.store.get(None, f"profile_emoji.{key}", default)
                row.append(B(f"{value} {label}", f"p:pes:{key}"))
            rows.append(row)
        rows.append([B("↩️ پنل اصلی", "p:main")])
        return Reply("🎨 ایموجی‌های کارت آیدی\\nروی مورد دلخواه بزن و یک ایموجی تازه بفرست. تنظیم‌ها برای همهٔ گروه‌ها اعمال می‌شود.", rows)

    async def c_pes(self, ctx: PCtx, key: str) -> Reply:
        self._owner_only(ctx)
        if key not in self._PROFILE_EMOJIS:
            raise PanelError("این مورد شناخته نشد.")
        ctx.st["await"] = "profile_emoji"
        ctx.st["profile_emoji_key"] = key
        label = self._PROFILE_EMOJIS[key][0]
        return Reply(f"ایموجی تازه برای «{label}» را به‌تنهایی بفرست. برای لغو /cancel بفرست.")

    async def i_profile_emoji(self, ctx: PCtx, text, photo, fwd_id) -> Reply:
        key = ctx.st.pop("profile_emoji_key", "")
        ctx.st.pop("await", None)
        value = (text or "").strip()
        import unicodedata
        has_symbol = any(unicodedata.category(ch) in ("So", "Sk") for ch in value)
        valid_chars = (not any(ch.isspace() or ch.isalpha() for ch in value)
                       and (not any(ch.isdigit() for ch in value) or "\\u20e3" in value))
        if key not in self._PROFILE_EMOJIS:
            raise PanelError("مرحلهٔ تغییر ایموجی منقضی شده است؛ دوباره از پنل شروع کن.")
        if not value or len(value) > 16 or not has_symbol or not valid_chars:
            ctx.st["await"] = "profile_emoji"
            ctx.st["profile_emoji_key"] = key
            return Reply("لطفاً فقط یک ایموجی بفرست؛ متن یا چند کلمه پذیرفته نمی‌شود. برای لغو /cancel بفرست.")
        label = self._PROFILE_EMOJIS[key][0]
        self.store.apply_settings(GLOBAL, {f"profile_emoji.{key}": value}, ctx.user,
                                  f"تغییر ایموجی کارت آیدی: {label}")
        return await self.c_pemoji(ctx)

    # ------------------------------------------------------------ انتخاب گروه
    async def start_pick(self, ctx: PCtx, what: str, back: str, **extra) -> Reply:
        ctx.st["pick"] = {"ctx": what, "back": back, **extra}
        return await self.c_gpl(ctx, "0")

    async def c_gpl(self, ctx: PCtx, page: str = "0") -> Reply:
        pick = ctx.st.get("pick")
        if not pick:
            raise PanelError("انتخابی باز نیست.")
        groups = self.store.list_groups()
        if not groups:
            return Reply("ربات هنوز در هیچ گروهی نیست. آن را به یک گروه اضافه کنید.", [[B("⬅️ برگشت", pick["back"])]])
        part, pg, pages = paginate(groups, to_int(page, 0), 6)
        kb = [[B(("✅ " if g.active else "⏸ ") + (g.title or str(g.chat_id)), f"p:gp:{g.chat_id}")] for g in part]
        kb += nav_row("p:gpl", pg, pages) + [[B("⬅️ برگشت", pick["back"])]]
        return Reply("یک گروه را انتخاب کنید:", kb)

    async def c_gp(self, ctx: PCtx, chat_id: str) -> Reply:
        pick = ctx.st.pop("pick", None)
        cid = to_int(chat_id)
        if not pick or cid is None or not self.store.get_group(cid):
            raise PanelError("گروه پیدا نشد.")
        what = pick["ctx"]
        if what == "msg":
            return await self.open_editor(ctx, pick["key"], str(cid))
        if what == "rtarget":
            ctx.st["r"]["data"]["target"] = f"g:{cid}"
            return self.hub(ctx)
        if what == "fscope":
            return await self.c_fs(ctx, str(cid))
        if what == "fc":
            fc = ctx.st["fc"]
            fc["vals"][fc["field"]] = str(cid)
            fc["vals"]["title"] = self.store.group_title(cid)
            fc["i"] += 1
            return await self.fc_next(ctx)
        if what == "cmdtarget":
            return await self.cmd_make_draft(ctx, f"g:{cid}")
        raise PanelError("انتخاب نامعتبر.")

    # ------------------------------------------------------------ گروه‌ها
    async def c_grp(self, ctx: PCtx, page: str = "0") -> Reply:
        groups = self.store.list_groups()
        if not groups:
            return Reply("👥 ربات هنوز در هیچ گروهی نیست.\nآن را به گروه اضافه کنید و ادمین کنید؛ خودکار اینجا می‌آید.", [[B("⬅️ برگشت", "p:main")]])
        part, pg, pages = paginate(groups, to_int(page, 0), 6)
        kb = [[B(("✅ " if g.active else "⏸ ") + (g.title or str(g.chat_id)), f"p:gr:{g.chat_id}")] for g in part]
        kb += nav_row("p:grp", pg, pages) + [[B("🔐 دسترسی گروه‌ها", "p:access")], [B("⬅️ برگشت", "p:main")]]
        return Reply(f"👥 گروه‌ها ({len(groups)})\n✅ فعال   ⏸ غیرفعال", kb)

    async def c_gr(self, ctx: PCtx, chat_id: str) -> Reply:
        cid = to_int(chat_id)
        g = self.store.get_group(cid)
        if not g:
            raise PanelError("گروه پیدا نشد.")
        if g.access_status == "pending":
            access_label = "⏳ در انتظار تأیید صاحب ربات"
        elif g.access_status == "denied":
            access_label = "⛔ درخواست دسترسی رد شده"
        elif g.access_until and g.access_until <= self.store.now():
            access_label = "⌛ دسترسی پایان یافته"
        elif g.access_until:
            access_label = f"✅ دسترسی تا {self.store.t(g.access_until)}"
        else:
            access_label = "✅ دسترسی تأییدشده"
        lines = [f"👥 {g.title}", f"دسترسی ربات: {access_label}",
                 "وضعیت: " + ("✅ فعال" if g.active else "⏸ غیرفعال (در این گروه اجرا نمی‌شود)")]
        try:
            p = await self.gw.bot_permissions(cid)
            have = {"delete": p.can_delete, "restrict": p.can_restrict}
            lines += ["", "دسترسی‌های ربات در این گروه:",
                      f"• ادمین بودن: {'✅' if p.is_admin else '❌'}",
                      f"• «{PERM_LABELS['delete']}»: {'✅' if p.can_delete else '❌'}",
                      f"• «{PERM_LABELS['restrict']}»: {'✅' if p.can_restrict else '❌'}"]
            need_lines = []
            for r in self.store.list_rules():
                if r.enabled and (r.target == "all" or r.target == f"g:{cid}"):
                    for n in rule_needs(r.data()):
                        if not have.get(n):
                            need_lines.append(f"⚠️ قانون «{r.name}» به «{PERM_LABELS[n]}» نیاز دارد، ولی ربات آن را ندارد.")
            for f in REG.features.values():
                if self.store.feature_enabled(cid, f.key):
                    for n in f.needs:
                        if not have.get(n):
                            need_lines.append(f"⚠️ قابلیت «{f.label}» به «{PERM_LABELS[n]}» نیاز دارد، ولی ربات آن را ندارد.")
            lines += need_lines or ["", "✔️ همهٔ دسترسی‌های لازم برای قانون‌ها و قابلیت‌های فعال موجود است."]
        except GatewayError as e:
            lines += ["", f"نتوانستم دسترسی ربات را بخوانم: {e}"]
        n = self.db_count_group_settings(cid)
        lines.append(f"\nتنظیمات اختصاصی این گروه: {n} مورد")
        kb = [[B("⚙️ تنظیمات این گروه", f"p:fs:{cid}"), B("📝 پیام‌های این گروه", f"p:gmsg:{cid}")]]
        if ctx.level == "owner":
            kb.append([B("🔐 مدیریت مدت دسترسی", f"p:as:{cid}")])
            if g.access_status == "approved" and (not g.access_until or g.access_until > self.store.now()):
                kb.append([B("⏸ غیرفعال کردن" if g.active else "✅ فعال کردن", f"p:gra:{cid}")])
        kb.append([B("⬅️ برگشت", "p:grp")])
        return Reply("\n".join(lines), kb)

    def db_count_group_settings(self, cid: int) -> int:
        return self.store.db.one("SELECT COUNT(*) c FROM settings WHERE scope=?", (str(cid),))["c"]

    async def c_gra(self, ctx: PCtx, chat_id: str) -> Reply:
        if ctx.level != "owner":
            raise PanelError("فعال/غیرفعال‌کردن گروه فقط برای صاحب ربات است.")
        cid = to_int(chat_id)
        g = self.store.get_group(cid)
        if not g:
            raise PanelError("گروه پیدا نشد.")
        self.store.set_group_active(cid, not g.active, ctx.user)
        return await self.c_gr(ctx, chat_id)

    async def c_gmsg(self, ctx: PCtx, chat_id: str) -> Reply:
        cid = to_int(chat_id)
        kb = [[B(f"📝 {t}", f"p:me:{k}:{cid}")] for k, t in self.store.list_message_keys() if k != "start"]
        kb.append([B("⬅️ برگشت", f"p:gr:{cid}")])
        return Reply(f"پیام‌های گروه «{self.store.group_title(cid)}»\nکدام را برای همین گروه اختصاصی کنم؟", kb)

    # ------------------------------------------------------------ قابلیت‌ها (با پیش‌نویس)
    async def c_feat(self, ctx: PCtx) -> Reply:
        s = ctx.st.get("s")
        note = f"\n\n⚠️ تغییرات ذخیره‌نشدهٔ قبلی ({len(s['changes'])} مورد) با انتخاب محدودهٔ دیگر دور ریخته می‌شود." if s and s["changes"] else ""
        kb = []
        if self.auth.can_global(ctx.user.id):
            kb.append([B("🌐 سراسری (پیش‌فرض همهٔ گروه‌ها)", "p:fs:G")])
        kb.append([B("📍 یک گروه مشخص (استثنا)", "p:fpick")])
        kb.append([B("⬅️ برگشت", "p:main")])
        return Reply("⚙️ قابلیت‌ها\nکدام محدوده را ویرایش می‌کنید؟" + note, kb)

    async def c_fpick(self, ctx: PCtx) -> Reply:
        return await self.start_pick(ctx, "fscope", "p:feat")

    def _fs(self, ctx: PCtx) -> dict:
        s = ctx.st.get("s")
        if not s:
            raise PanelError("ویرایش تنظیمات باز نیست؛ از «قابلیت‌ها» شروع کنید.")
        return s

    def scope_title(self, scope: str) -> str:
        return "🌐 تنظیم سراسری (همهٔ گروه‌ها)" if scope == GLOBAL else f"📍 گروه «{self.store.group_title(scope)}»"

    def eff(self, ctx: PCtx, key: str, default):
        """مقدار مؤثر با در نظر گرفتن پیش‌نویس؛ ← (مقدار، منبع)"""
        s = self._fs(ctx)
        chat = None if s["scope"] == GLOBAL else int(s["scope"])
        if key in s["changes"]:
            v = s["changes"][key]
            if v == RESET:
                return self.store.resolve(None, key, default)[0], "global" if self.store.raw(GLOBAL, key) is not MISSING else "default"
            return v, "draft"
        return self.store.resolve(chat, key, default)

    async def c_fs(self, ctx: PCtx, scope: str) -> Reply:
        scope = GLOBAL if scope == "G" else scope
        if not self.auth.can_edit_scope(ctx.user.id, scope):
            raise PanelError("برای تنظیمات سراسری دسترسی ندارید.")
        s = ctx.st.get("s")
        if not s or s["scope"] != scope:
            ctx.st["s"] = {"scope": scope, "changes": {}}
        return self.fs_screen(ctx)

    def fs_screen(self, ctx: PCtx, note="") -> Reply:
        s = self._fs(ctx)
        lines = [f"⚙️ در حال ویرایش: {self.scope_title(s['scope'])}"]
        if s["scope"] != GLOBAL:
            lines.append("هر مقدار که اینجا نگذارید، از تنظیم سراسری می‌آید.")
        if note:
            lines.append(note)
        kb = []
        for f in REG.features.values():
            v, _ = self.eff(ctx, k_enabled(f.key), f.default_enabled)
            changed = any(k.startswith(f"f.{f.key}.") or k.startswith(f"s.{f.key}.") for k in s["changes"])
            kb.append([B(f"{'✅' if v else '⛔'} {f.label}{' ✏️' if changed else ''}", f"p:ff:{f.key}")])
        n = len(s["changes"])
        if n:
            lines.append(f"\n✏️ {n} تغییر ذخیره‌نشده — تا «ذخیره» نزنید روی هیچ گروهی اثر ندارد.")
        kb.append([B(f"💾 ذخیره ({n})" if n else "💾 ذخیره", "p:fsave"), B("✖️ لغو", "p:fx")])
        kb.append([B("⬅️ برگشت", "p:feat")])
        return Reply("\n".join(lines), kb)

    async def c_ff(self, ctx: PCtx, fkey: str) -> Reply:
        return self.ff_screen(ctx, fkey)

    def ff_screen(self, ctx: PCtx, fkey: str) -> Reply:
        s, f = self._fs(ctx), REG.features.get(fkey)
        if not f:
            raise PanelError("قابلیت پیدا نشد.")
        group = s["scope"] != GLOBAL
        lines = [f"⚙️ {f.label}", f.description, f"محدودهٔ ویرایش: {self.scope_title(s['scope'])}", ""]
        kb = []
        items = [("en", k_enabled(f.key), f.default_enabled, "وضعیت", yn),
                 ("ad", k_admin(f.key), f.default_admin_edit, "اجازهٔ تغییر توسط مدیر همین گروه" if group else "اجازهٔ تغییر توسط مدیران گروه‌ها",
                  lambda v: "دارد ✅" if v else "ندارد ⛔")]
        for st in f.settings:
            items.append((st.key, k_setting(f.key, st.key), st.default, st.label, str))
        for what, key, default, label, fmt in items:
            v, src = self.eff(ctx, key, default)
            lines.append(f"• {label}: {fmt(v)}   (منبع: {SRC[src]})")
            if what in ("en", "ad"):
                kb.append([B(f"{'⛔ خاموش' if what == 'en' and v else '✅ روشن'} کردن «{label}»" if what == "en"
                             else f"{'⛔ ممنوع' if v else '✅ مجاز'} کردن «{label}»", f"p:fT:{f.key}:{what}")])
            else:
                sd = next(x for x in f.settings if x.key == what)
                kb.append([B("➖", f"p:fN:{f.key}:{what}:-"), B(f"{label}: {v}", "p:noop"), B("➕", f"p:fN:{f.key}:{what}:+")])
            if group and src in ("group", "draft"):
                gv = self.store.get(None, key, default)
                shown = fmt(gv)
                kb.append([B(f"↩️ بازگشت به سراسری ({shown})", f"p:fR:{f.key}:{what}")])
                lines.append(f"   ↩️ با «بازگشت به سراسری» مقدار از «{fmt(v)}» به «{shown}» تغییر می‌کند.")
        kb.append([B("⬅️ برگشت", f"p:fs:{'G' if not group else s['scope']}")])
        return Reply("\n".join(lines), kb)

    def _fkey(self, fkey: str, what: str):
        f = REG.features[fkey]
        if what == "en":
            return k_enabled(fkey), f.default_enabled
        if what == "ad":
            return k_admin(fkey), f.default_admin_edit
        st = next(x for x in f.settings if x.key == what)
        return k_setting(fkey, what), st.default

    async def c_fT(self, ctx: PCtx, fkey: str, what: str) -> Reply:
        s = self._fs(ctx)
        key, default = self._fkey(fkey, what)
        v, _ = self.eff(ctx, key, default)
        s["changes"][key] = not v
        return self.ff_screen(ctx, fkey)

    async def c_fN(self, ctx: PCtx, fkey: str, skey: str, sign: str) -> Reply:
        s = self._fs(ctx)
        key, default = self._fkey(fkey, skey)
        sd = next(x for x in REG.features[fkey].settings if x.key == skey)
        v, _ = self.eff(ctx, key, default)
        s["changes"][key] = max(sd.min, min(sd.max, int(v) + (sd.step if sign == "+" else -sd.step)))
        return self.ff_screen(ctx, fkey)

    async def c_fR(self, ctx: PCtx, fkey: str, what: str) -> Reply:
        s = self._fs(ctx)
        if s["scope"] == GLOBAL:
            raise PanelError("بازگشت به سراسری فقط برای تنظیم یک گروه است.")
        key, _ = self._fkey(fkey, what)
        s["changes"][key] = RESET
        return self.ff_screen(ctx, fkey)

    def key_label(self, key: str) -> str:
        parts = key.split(".")
        f = REG.features.get(parts[1]) if len(parts) > 2 else None
        if not f:
            return key
        if parts[0] == "f" and parts[2] == "enabled":
            return f"«{f.label}» (روشن/خاموش)"
        if parts[0] == "f":
            return f"«{f.label}» (اجازهٔ تغییر توسط مدیر گروه)"
        st = next((x for x in f.settings if x.key == parts[2]), None)
        return f"«{f.label}» ← {st.label if st else parts[2]}"

    async def c_fsave(self, ctx: PCtx) -> Reply:
        s = self._fs(ctx)
        if not s["changes"]:
            raise PanelError("تغییری برای ذخیره نیست.")
        if not self.auth.can_edit_scope(ctx.user.id, s["scope"]):
            raise PanelError("دسترسی ندارید.")
        chat = None if s["scope"] == GLOBAL else int(s["scope"])
        lines = [f"📣 انتشار تنظیمات — {self.scope_title(s['scope'])}"]
        for key, new in s["changes"].items():
            old, _ = self.store.resolve(chat, key, None)
            if old is None:
                old = self._default_of(key)
            if new == RESET:
                new = self.store.resolve(None, key, None)[0]
                if new is None:
                    new = self._default_of(key)
                lines.append(f"• {self.key_label(key)}: {self._fmt(old)} ← {self._fmt(new)} (بازگشت به سراسری)")
            else:
                lines.append(f"• {self.key_label(key)}: {self._fmt(old)} ← {self._fmt(new)}")
            if chat is None:
                follow, over = self.store.affected_groups(key)
                lines.append(f"   اثر: {follow} گروه فعال تغییر می‌کنند؛ {over} گروه استثنا دارند و تغییر نمی‌کنند.")
        if chat is not None:
            lines.append("اثر: فقط همین یک گروه.")
        return Reply("\n".join(lines) + "\n\nمنتشر شود؟", [[B("✅ انتشار", "p:fok")], [B("⬅️ برگشت", f"p:fs:{'G' if chat is None else chat}"), B("✖️ لغو", "p:fx")]])

    def _default_of(self, key: str):
        p = key.split(".")
        f = REG.features.get(p[1]) if len(p) > 2 else None
        if not f:
            return None
        if p[0] == "f":
            return f.default_enabled if p[2] == "enabled" else f.default_admin_edit
        return next((x.default for x in f.settings if x.key == p[2]), None)

    @staticmethod
    def _fmt(v) -> str:
        return ("روشن" if v else "خاموش") if isinstance(v, bool) else str(v)

    async def c_fok(self, ctx: PCtx) -> Reply:
        s = self._fs(ctx)
        if not self.auth.can_edit_scope(ctx.user.id, s["scope"]):
            raise PanelError("دسترسی ندارید.")
        names = "، ".join(self.key_label(k) for k in s["changes"])
        self.store.apply_settings(s["scope"], s["changes"], ctx.user,
                                  f"{len(s['changes'])} تنظیم برای {self.store.scope_label(s['scope'])} ذخیره شد: {names}")
        ctx.st.pop("s", None)
        return Reply("✅ تنظیمات ذخیره شد.", [[B("⚙️ قابلیت‌ها", "p:feat"), B("⬅️ پنل", "p:main")]])

    async def c_fx(self, ctx: PCtx) -> Reply:
        ctx.st.pop("s", None)
        return Reply("لغو شد؛ هیچ تغییری اعمال نشد.", [[B("⬅️ پنل", "p:main")]])

    # ------------------------------------------------------------ درخواست دسترسی گروه‌ها
    async def c_access(self, ctx: PCtx, page: str = "0") -> Reply:
        self._owner_only(ctx)
        groups = self.store.list_groups()
        now = self.store.now()
        groups.sort(key=lambda g: (0 if g.access_status == "pending" else
                                   1 if g.access_status == "approved" and g.access_until and g.access_until <= now
                                   else 2, (g.title or "").casefold(), g.chat_id))
        if not groups:
            return Reply("🔐 هنوز گروهی برای بررسی ثبت نشده است.", [[B("⬅️ پنل", "p:main")]])
        part, pg, pages = paginate(groups, to_int(page, 0), 6)
        kb = []
        for g in part:
            if g.access_status == "pending":
                state = "⏳ درخواست تازه"
            elif g.access_status == "denied":
                state = "⛔ ردشده"
            elif g.access_until and g.access_until <= now:
                state = "⌛ پایان‌یافته"
            elif g.access_until:
                state = "✅ فعال"
            else:
                state = "✅ تأییدشده"
            kb.append([B(f"{state} · {g.title or g.chat_id}", f"p:as:{g.chat_id}")])
        kb += nav_row("p:access", pg, pages) + [[B("⬅️ برگشت", "p:main")]]
        pending = sum(1 for g in groups if g.access_status == "pending")
        return Reply(f"🔐 دسترسی گروه‌ها\nدرخواست‌های منتظر: {pending}\nگروه را برای بررسی انتخاب کنید:", kb)

    async def c_as(self, ctx: PCtx, chat_id: str) -> Reply:
        self._owner_only(ctx)
        cid = to_int(chat_id)
        g = self.store.get_group(cid)
        if not g:
            raise PanelError("گروه پیدا نشد.")
        if g.access_status == "pending":
            state = "⏳ این گروه منتظر تأیید شماست."
        elif g.access_status == "denied":
            state = "⛔ درخواست قبلی رد شده است."
        elif g.access_until and g.access_until <= self.store.now():
            state = f"⌛ دسترسی در {self.store.t(g.access_until)} پایان یافته است."
        elif g.access_until:
            state = f"✅ دسترسی فعال تا {self.store.t(g.access_until)} است."
        else:
            state = "✅ این گروه دسترسی تأییدشده دارد."
        kb = [[B("✅ اجازه می‌دهم؛ انتخاب مدت", f"p:aallow:{cid}")]]
        if g.access_status == "pending":
            kb.append([B("⛔ رد درخواست", f"p:adeny:{cid}")])
        elif g.access_status == "approved":
            kb.append([B("⛔ لغو دسترسی", f"p:adeny:{cid}")])
        kb.append([B("⬅️ فهرست گروه‌ها", "p:access"), B("🏠 پنل", "p:main")])
        return Reply(f"🔐 دسترسی گروه «{g.title or cid}»\nشناسه: {cid}\n{state}\n\n"
                     "برای دسترسی تازه یا تمدید، اجازه را بزنید و سپس مدت را انتخاب کنید.", kb)

    async def c_aallow(self, ctx: PCtx, chat_id: str) -> Reply:
        self._owner_only(ctx)
        cid = to_int(chat_id)
        g = self.store.get_group(cid)
        if not g or not g.present:
            raise PanelError("گروه دیگر در دسترس نیست.")
        days = (7, 30, 60, 90, 120)
        kb = [[B(f"✅ دسترسی برای {d} روز", f"p:adur:{cid}:{d}")] for d in days]
        kb.append([B("⬅️ برگشت", f"p:as:{cid}")])
        return Reply(f"اجازهٔ استفاده برای «{g.title or cid}»\nمدت دسترسی را انتخاب کنید:", kb)

    async def c_adur(self, ctx: PCtx, chat_id: str, days: str) -> Reply:
        self._owner_only(ctx)
        cid, count = to_int(chat_id), to_int(days)
        if count not in (7, 30, 60, 90, 120):
            raise PanelError("مدت دسترسی معتبر نیست.")
        g = self.store.get_group(cid)
        if not g or not g.present:
            raise PanelError("گروه دیگر در دسترس نیست.")
        self.store.set_group_access(cid, "approved", ctx.user, count)
        return await self.c_as(ctx, str(cid))

    async def c_adeny(self, ctx: PCtx, chat_id: str) -> Reply:
        self._owner_only(ctx)
        cid = to_int(chat_id)
        g = self.store.get_group(cid)
        if not g:
            raise PanelError("گروه پیدا نشد.")
        self.store.set_group_access(cid, "denied", ctx.user)
        return await self.c_as(ctx, str(cid))

    # ------------------------------------------------------------ مدیران ربات
    def _owner_only(self, ctx: PCtx):
        if ctx.level != "owner":
            raise PanelError("این بخش فقط برای صاحب ربات است.")

    async def c_mgrs(self, ctx: PCtx) -> Reply:
        self._owner_only(ctx)
        ms = self.store.list_managers()
        lines = ["🛡 مدیران ربات\nمدیر ربات به پنل خصوصی دسترسی دارد، ولی «سراسری» فقط اگر اجازه داده شود."]
        kb = []
        for m in ms:
            lines.append(f"• {m.name or m.user_id} ({m.user_id}) — تغییرات سراسری: {'مجاز' if m.can_global else 'ممنوع'}")
            kb.append([B(f"{'🔓' if m.can_global else '🔒'} سراسری", f"p:mgg:{m.user_id}"), B("🗑 حذف", f"p:mgx:{m.user_id}")])
        if not ms:
            lines.append("هنوز مدیری تعیین نشده است.")
        kb.append([B("➕ افزودن مدیر", "p:mga")])
        kb.append([B("⬅️ برگشت", "p:main")])
        return Reply("\n".join(lines), kb)

    async def c_mga(self, ctx: PCtx) -> Reply:
        self._owner_only(ctx)
        ctx.st["await"] = "mg_id"
        return Reply("آیدی عددی کاربر را بنویسید، یا یکی از پیام‌های او را برای من فوروارد کنید.\n(او می‌تواند با /id در ربات آیدی‌اش را ببیند.)", [[B("⬅️ برگشت", "p:mgrs")]])

    async def i_mg_id(self, ctx, text, photo, fwd):
        self._owner_only(ctx)
        uid = fwd or to_int(text)
        if not uid or uid <= 0:
            return Reply("آیدی معتبر نیست. فقط عدد بنویسید یا پیام او را فوروارد کنید:", [[B("⬅️ برگشت", "p:mgrs")]])
        if uid == self.auth.owner_id:
            return Reply("این خودِ صاحب ربات است.", [[B("⬅️ برگشت", "p:mgrs")]])
        ctx.st.pop("await", None)
        self.store.add_manager(uid, f"کاربر {uid}", ctx.user)
        return await self.c_mgrs(ctx)

    async def c_mgx(self, ctx: PCtx, uid: str) -> Reply:
        self._owner_only(ctx)
        self.store.remove_manager(int(uid), ctx.user)
        return await self.c_mgrs(ctx)

    async def c_mgg(self, ctx: PCtx, uid: str) -> Reply:
        self._owner_only(ctx)
        m = self.store.get_manager(int(uid))
        if m:
            self.store.set_manager_global(m.user_id, not m.can_global, ctx.user)
        return await self.c_mgrs(ctx)

    # ------------------------------------------------------------ تاریخچهٔ تغییرات
    async def c_hist(self, ctx: PCtx, page: str = "0") -> Reply:
        per, pg = 8, max(0, to_int(page, 0))
        total = self.store.count_audit()
        rows = self.store.list_audit(per, pg * per)
        lines = ["🕘 تاریخچهٔ تغییرات (تازه‌ترین بالا)"]
        for r in rows:
            lines.append(f"• {self.store.t(r['ts'])} — {r['user_name'] or r['user_id']}: {r['summary']}")
        if not rows:
            lines.append("هنوز تغییری ثبت نشده است.")
        pages = max(1, -(-total // per))
        return Reply("\n".join(lines), nav_row("p:hist", pg, pages) + [[B("⬅️ برگشت", "p:main")]])
