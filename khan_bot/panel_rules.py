"""بخش «قانون‌ساز» و «فرمان‌ساز»: ساخت قانون با چند انتخاب ساده."""
from __future__ import annotations

from .engine import describe_rule, rule_needs, validate_rule
from .panel_base import B, PanelError, PCtx, Reply, nav_row, paginate, to_int
from .registry import PERM_LABELS, REG, ROLE_GROUP_ADMIN, ROLE_LABELS, ROLE_MEMBER, Event
from .store import Rule
from .text import clip, has_link, norm

COOLDOWNS = [0, 3, 10, 30, 60]


def new_draft() -> dict:
    return {"id": None, "data": {"name": "", "enabled": True, "priority": 50, "target": None, "trigger": None,
                                 "conditions": [], "actions": [], "stop_after": False, "cooldown": 3}}


class RulesMixin:
    def _r(self, ctx: PCtx) -> dict:
        r = ctx.st.get("r")
        if not r:
            raise PanelError("ویرایش قانون باز نیست؛ از «قانون‌ساز» شروع کنید.")
        return r

    def _need_target_perm(self, ctx: PCtx, target: str):
        if not target or not self.auth.can_edit_target(ctx.user.id, target):
            raise PanelError("برای قانون‌های سراسری یا خصوصی دسترسی ندارید؛ فقط قانونِ یک گروه مشخص را می‌توانید بسازید.")

    # ------------------------------------------------------------ فهرست
    async def c_rules(self, ctx: PCtx, page: str = "0") -> Reply:
        rules = self.store.list_rules()
        part, pg, pages = paginate(rules, to_int(page, 0), 6)
        kb = [[B(f"{'🟢' if r.enabled else '🔴'} {r.name}", f"p:ru:{r.id}")] for r in part]
        kb += nav_row("p:rules", pg, pages)
        kb += [[B("➕ قانون تازه", "p:rnew")], [B("⬅️ برگشت", "p:main")]]
        txt = "🧩 قانون‌ساز\n🟢 روشن   🔴 خاموش\nقانون‌ها به ترتیب اولویت (بالاتر اول) اجرا می‌شوند."
        return Reply(txt if rules else "🧩 قانون‌ساز\nهنوز قانونی نساخته‌اید.", kb)

    async def c_ru(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        text = describe_rule(r.data(), self.store)
        needs = rule_needs(r.data())
        if needs:
            text += "\n\nدسترسی لازم برای ربات در گروه: " + "، ".join(PERM_LABELS[n] for n in needs)
        kb = [[B("🔴 خاموش کردن" if r.enabled else "🟢 روشن کردن", f"p:rtog:{r.id}"), B("✏️ ویرایش", f"p:redit:{r.id}")],
              [B("📋 کپی", f"p:rcopy:{r.id}"), B("🧪 آزمایش", f"p:rtesto:{r.id}")],
              [B("🕘 نسخه‌ها", f"p:rver:{r.id}"), B("🗑 حذف", f"p:rdel:{r.id}")],
              [B("⬅️ برگشت", "p:rules")]]
        return Reply(text, kb)

    async def c_rtog(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        self._need_target_perm(ctx, r.target)
        self.store.set_rule_enabled(r.id, not r.enabled, ctx.user)
        return await self.c_ru(ctx, rid)

    async def c_rcopy(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        self._need_target_perm(ctx, r.target)
        c = self.store.copy_rule(r.id, ctx.user)
        return await self.c_ru(ctx, str(c.id))

    async def c_rdel(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        return Reply(f"قانون «{r.name}» برای همیشه حذف شود؟", [[B("🗑 بله، حذف", f"p:rdelok:{rid}")], [B("⬅️ برگشت", f"p:ru:{rid}")]])

    async def c_rdelok(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if r:
            self._need_target_perm(ctx, r.target)
            self.store.delete_rule(r.id, ctx.user)
        return await self.c_rules(ctx)

    async def c_rver(self, ctx: PCtx, rid: str) -> Reply:
        vs = self.store.rule_versions(int(rid))
        kb = [[B(f"نسخهٔ {v['version']} — {self.store.t(v['ts'])}", f"p:rverv:{rid}:{v['version']}")] for v in vs]
        kb.append([B("⬅️ برگشت", f"p:ru:{rid}")])
        return Reply("🕘 نسخه‌های قانون:", kb)

    async def c_rverv(self, ctx: PCtx, rid: str, ver: str) -> Reply:
        v = next((x for x in self.store.rule_versions(int(rid), 50) if x["version"] == int(ver)), None)
        if not v:
            raise PanelError("نسخه پیدا نشد.")
        return Reply(f"نسخهٔ {ver} — {self.store.t(v['ts'])}\n\n" + describe_rule(v["data"], self.store),
                     [[B("♻️ بازگردانی این نسخه", f"p:rverr:{rid}:{ver}")], [B("⬅️ برگشت", f"p:rver:{rid}")]])

    async def c_rverr(self, ctx: PCtx, rid: str, ver: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        self._need_target_perm(ctx, r.target)
        self.store.restore_rule(int(rid), int(ver), ctx.user)
        return await self.c_ru(ctx, rid)

    # ------------------------------------------------------------ پیش‌نویس و محور
    async def c_rnew(self, ctx: PCtx) -> Reply:
        ctx.st["r"] = new_draft()
        ctx.st["await"] = "r_name"
        return Reply("یک نام برای قانون بنویسید (مثلاً: ساعات کاری):", [[B("✖️ لغو", "p:rcancel")]])

    async def c_redit(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        self._need_target_perm(ctx, r.target)
        ctx.st["r"] = {"id": r.id, "data": r.data()}
        ctx.st.pop("await", None)
        return self.hub(ctx)

    async def c_rname(self, ctx: PCtx) -> Reply:
        self._r(ctx)
        ctx.st["await"] = "r_name"
        return Reply("نام تازهٔ قانون را بنویسید:", [[B("⬅️ برگشت", "p:rhub")]])

    async def i_r_name(self, ctx, text, photo, fwd):
        d = self._r(ctx)["data"]
        name = (text or "").strip()
        if not name or len(name) > 60:
            return Reply("نام باید بین ۱ تا ۶۰ حرف باشد:", [[B("⬅️ برگشت", "p:rhub")]])
        d["name"] = name
        ctx.st.pop("await", None)
        return self.hub(ctx)

    async def c_rhub(self, ctx: PCtx) -> Reply:
        ctx.st.pop("await", None)
        ctx.st.pop("fc", None)
        return self.hub(ctx)

    def hub(self, ctx: PCtx, note="") -> Reply:
        r = self._r(ctx)
        d = r["data"]
        text = "✏️ " + ("ویرایش قانون" if r["id"] else "قانون تازه") + "\n" + describe_rule(d, self.store)
        errs = validate_rule(d)
        if errs:
            text += "\n\n⚠️ برای ذخیره باید این‌ها کامل شود:\n" + "\n".join("• " + e for e in errs)
        needs = rule_needs(d)
        if needs:
            text += "\n\nدسترسی لازم برای ربات: " + "، ".join(PERM_LABELS[n] for n in needs)
        text += "\n\n⚠️ تا «ذخیره» نزنید، چیزی تغییر نمی‌کند."
        if note:
            text += "\n" + note
        kb = [[B("✏️ نام", "p:rname"), B("⏱ چه وقت؟", "p:rtrig")],
              [B("📍 کجا؟", "p:rtarget"), B("🔎 شرط‌ها", "p:rcond")],
              [B("🎯 عمل‌ها", "p:ract"), B("🎚 اولویت و گزینه‌ها", "p:ropt")],
              [B("🧪 آزمایش (عضو عادی)", "p:rtest:m"), B("🧪 آزمایش (ادمین)", "p:rtest:a")],
              [B("💾 ذخیره", "p:rsave"), B("✖️ لغو", "p:rcancel")]]
        return Reply(text, kb)

    async def c_rcancel(self, ctx: PCtx) -> Reply:
        for k in ("r", "fc", "await", "tmp", "rtest"):
            ctx.st.pop(k, None)
        return Reply("لغو شد؛ هیچ تغییری ذخیره نشد.", [[B("🧩 قانون‌ها", "p:rules"), B("⬅️ پنل", "p:main")]])

    # ------------------------------------------------------------ چه وقت؟ کجا؟
    async def c_rtrig(self, ctx: PCtx) -> Reply:
        self._r(ctx)
        kb = [[B(c.label, f"p:rtrigk:{k}")] for k, c in REG.triggers.items()] + [[B("⬅️ برگشت", "p:rhub")]]
        return Reply("⏱ قانون چه وقت اجرا شود؟", kb)

    async def c_rtrigk(self, ctx: PCtx, key: str) -> Reply:
        self._r(ctx)
        return await self.fc_start(ctx, "trigger", key)

    async def c_rtarget(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        where = REG.triggers[d["trigger"]["key"]].where if d["trigger"] and d["trigger"]["key"] in REG.triggers else ("private", "group")
        kb = []
        if "private" in where and self.auth.can_global(ctx.user.id):
            kb.append([B("💬 چت خصوصی با ربات", "p:rtargets:private")])
        if "group" in where:
            if self.auth.can_global(ctx.user.id):
                kb.append([B("🌐 همهٔ گروه‌های فعال", "p:rtargets:all")])
            kb.append([B("📍 یک گروه مشخص", "p:rtargetg")])
        kb.append([B("⬅️ برگشت", "p:rhub")])
        return Reply("📍 قانون کجا اجرا شود؟\n(گزینه‌ها بر اساس رویدادی که انتخاب کرده‌اید فیلتر شده‌اند)", kb)

    async def c_rtargets(self, ctx: PCtx, val: str) -> Reply:
        self._need_target_perm(ctx, val)
        self._r(ctx)["data"]["target"] = val
        return self.hub(ctx)

    async def c_rtargetg(self, ctx: PCtx) -> Reply:
        self._r(ctx)
        return await self.start_pick(ctx, "rtarget", "p:rtarget")

    # ------------------------------------------------------------ شرط‌ها و عمل‌ها
    async def c_rcond(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        lines = ["🔎 شرط‌ها (همه باید برقرار باشند):"]
        kb = []
        for i, c in enumerate(d["conditions"]):
            lines.append(f"{i + 1}) " + REG.describe("condition", c["key"], c["params"]))
            kb.append([B(f"🗑 حذف شرط {i + 1}", f"p:rcondx:{i}")])
        if not d["conditions"]:
            lines.append("هیچ شرطی ندارد؛ برای همه اجرا می‌شود.")
        kb += [[B("➕ شرط تازه", "p:rcondn")], [B("⬅️ برگشت", "p:rhub")]]
        return Reply("\n".join(lines), kb)

    async def c_rcondn(self, ctx: PCtx) -> Reply:
        self._r(ctx)
        kb = [[B(c.label, f"p:rconda:{k}")] for k, c in REG.conditions.items()] + [[B("⬅️ برگشت", "p:rcond")]]
        return Reply("شرط تازه از چه نوع باشد؟", kb)

    async def c_rconda(self, ctx: PCtx, key: str) -> Reply:
        self._r(ctx)
        return await self.fc_start(ctx, "condition", key)

    async def c_rcondx(self, ctx: PCtx, i: str) -> Reply:
        d = self._r(ctx)["data"]
        if 0 <= int(i) < len(d["conditions"]):
            d["conditions"].pop(int(i))
        return await self.c_rcond(ctx)

    async def c_ract(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        lines = ["🎯 عمل‌ها (به ترتیب اجرا می‌شوند):"]
        kb = []
        for i, a in enumerate(d["actions"]):
            lines.append(f"{i + 1}) " + REG.describe("action", a["key"], a["params"]))
            kb.append([B(f"🗑 {i + 1}", f"p:ractx:{i}"), B("⬆️", f"p:ractu:{i}"), B("⬇️", f"p:ractd:{i}")])
        if not d["actions"]:
            lines.append("هنوز عملی ندارد.")
        kb += [[B("➕ عمل تازه", "p:ractn")], [B("⬅️ برگشت", "p:rhub")]]
        return Reply("\n".join(lines), kb)

    async def c_ractn(self, ctx: PCtx) -> Reply:
        self._r(ctx)
        kb = [[B(c.label, f"p:racta:{k}")] for k, c in REG.actions.items()] + [[B("⬅️ برگشت", "p:ract")]]
        return Reply("عمل تازه از چه نوع باشد؟", kb)

    async def c_racta(self, ctx: PCtx, key: str) -> Reply:
        self._r(ctx)
        return await self.fc_start(ctx, "action", key)

    async def c_ractx(self, ctx: PCtx, i: str) -> Reply:
        d = self._r(ctx)["data"]
        if 0 <= int(i) < len(d["actions"]):
            d["actions"].pop(int(i))
        return await self.c_ract(ctx)

    async def c_ractu(self, ctx: PCtx, i: str) -> Reply:
        a, n = self._r(ctx)["data"]["actions"], int(i)
        if 0 < n < len(a):
            a[n - 1], a[n] = a[n], a[n - 1]
        return await self.c_ract(ctx)

    async def c_ractd(self, ctx: PCtx, i: str) -> Reply:
        a, n = self._r(ctx)["data"]["actions"], int(i)
        if 0 <= n < len(a) - 1:
            a[n + 1], a[n] = a[n], a[n + 1]
        return await self.c_ract(ctx)

    # ------------------------------------------------------------ اولویت و گزینه‌ها
    async def c_ropt(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        txt = (f"🎚 اولویت و گزینه‌ها\n• اولویت: {d['priority']} (عدد بزرگ‌تر زودتر اجرا می‌شود؛ هم‌اولویت‌ها به ترتیب ساخت)\n"
               f"• پس از این قانون، قانون‌های بعدی: {'اجرا نشوند' if d['stop_after'] else 'هم اجرا شوند'}\n"
               f"• فاصلهٔ حداقل بین دو اجرا در یک چت: {d['cooldown']} ثانیه (برای جلوگیری از تکرار و اسپم)\n"
               f"• وضعیت: {'روشن' if d['enabled'] else 'خاموش'}")
        kb = [[B("⬆️ +10", "p:roptp:10"), B("⬆️ +1", "p:roptp:1"), B("⬇️ −1", "p:roptp:-1"), B("⬇️ −10", "p:roptp:-10")],
              [B("⛔ توقف قانون‌های بعدی: تغییر", "p:ropts")], [B("⏱ تغییر فاصله", "p:roptc")],
              [B("🟢/🔴 روشن/خاموش", "p:ropte")], [B("⬅️ برگشت", "p:rhub")]]
        return Reply(txt, kb)

    async def c_roptp(self, ctx: PCtx, delta: str) -> Reply:
        d = self._r(ctx)["data"]
        d["priority"] = max(1, min(100, d["priority"] + int(delta)))
        return await self.c_ropt(ctx)

    async def c_ropts(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        d["stop_after"] = not d["stop_after"]
        return await self.c_ropt(ctx)

    async def c_roptc(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        i = COOLDOWNS.index(d["cooldown"]) if d["cooldown"] in COOLDOWNS else 0
        d["cooldown"] = COOLDOWNS[(i + 1) % len(COOLDOWNS)]
        return await self.c_ropt(ctx)

    async def c_ropte(self, ctx: PCtx) -> Reply:
        d = self._r(ctx)["data"]
        d["enabled"] = not d["enabled"]
        return await self.c_ropt(ctx)

    # ------------------------------------------------------------ ذخیره
    async def c_rsave(self, ctx: PCtx) -> Reply:
        r = self._r(ctx)
        d = r["data"]
        errs = validate_rule(d)
        if errs:
            return self.hub(ctx, "❌ هنوز نمی‌شود ذخیره کرد:\n" + "\n".join("• " + e for e in errs))
        self._need_target_perm(ctx, d["target"])
        if d["target"] == "all" and d["enabled"]:
            n = len(self.store.list_groups(active_only=True))
            return Reply(f"📣 انتشار سراسری قانون «{d['name']}»\nپس از ذخیره در {n} گروه فعال اجرا می‌شود.\nمنتشر شود؟",
                         [[B("✅ ذخیره و انتشار", "p:rsaveok")], [B("⬅️ برگشت", "p:rhub"), B("✖️ لغو", "p:rcancel")]])
        return await self.c_rsaveok(ctx)

    async def c_rsaveok(self, ctx: PCtx) -> Reply:
        r = self._r(ctx)
        d = r["data"]
        errs = validate_rule(d)
        if errs:
            return self.hub(ctx, "❌ " + errs[0])
        self._need_target_perm(ctx, d["target"])
        if r["id"]:
            old = self.store.get_rule(r["id"])
            if old:
                self._need_target_perm(ctx, old.target)
        saved = self.store.save_rule(d, ctx.user, r["id"])
        for k in ("r", "fc", "await", "tmp", "rtest"):
            ctx.st.pop(k, None)
        return Reply(f"✅ قانون «{saved.name}» ذخیره شد (نسخهٔ {saved.version}).", [[B("🧩 قانون‌ها", "p:rules"), B("⬅️ پنل", "p:main")]])

    # ------------------------------------------------------------ آزمایش
    async def c_rtesto(self, ctx: PCtx, rid: str) -> Reply:
        r = self.store.get_rule(int(rid))
        if not r:
            raise PanelError("قانون پیدا نشد.")
        ctx.st["r"] = {"id": r.id, "data": r.data()}
        return await self.c_rtest(ctx, "m")

    async def c_rtest(self, ctx: PCtx, mode: str) -> Reply:
        d = self._r(ctx)["data"]
        errs = validate_rule(d)
        if errs:
            return self.hub(ctx, "❌ برای آزمایش، اول این‌ها را کامل کنید:\n" + "\n".join("• " + e for e in errs))
        key = d["trigger"]["key"]
        ctx.st["rtest"] = {"mode": mode}
        if key in ("command", "text", "link"):
            ctx.st["await"] = "r_test"
            hint = d["trigger"]["params"].get("name") or d["trigger"]["params"].get("phrase") or "https://example.com"
            return Reply(f"🧪 یک پیام نمونه بفرستید؛ همان چیزی که کاربر می‌نویسد (مثلاً: {hint}).\nهیچ پیام واقعی فرستاده یا پاک نمی‌شود.",
                         [[B("⬅️ برگشت", "p:rhub")]])
        return await self.run_test(ctx, "")

    async def i_r_test(self, ctx, text, photo, fwd):
        ctx.st.pop("await", None)
        return await self.run_test(ctx, text or "")

    async def run_test(self, ctx: PCtx, sample: str) -> Reply:
        r = self._r(ctx)
        d = r["data"]
        mode = (ctx.st.get("rtest") or {}).get("mode", "m")
        t = d["target"]
        if t == "private":
            cid, ctype, title = ctx.user.id, "private", ""
        else:
            groups = self.store.list_groups(active_only=True)
            cid = int(t[2:]) if t.startswith("g:") else (groups[0].chat_id if groups else -1001)
            ctype, title = "group", (self.store.group_title(cid) if self.store.get_group(cid) else "گروه نمونه")
        trig = d["trigger"]["key"]
        etype = "member_join" if trig == "member_join" else "button" if trig == "button" else "message"
        text = d["trigger"]["params"].get("label", "") if etype == "button" else sample
        ev = Event(etype, cid, ctype, title, ctx.user.id, ctx.user.name or "علی", None, text=text, message_id=1,
                   source="sim", has_link=has_link(text))
        ev.role = ROLE_GROUP_ADMIN if mode == "a" and ctype == "group" else ROLE_MEMBER
        draft = Rule(r["id"] or -1, d["name"], True, d["priority"], d["target"], d["trigger"], d["conditions"],
                     d["actions"], d["stop_after"], d["cooldown"], 0)
        runs = await self.engine.simulate(ev, draft)
        who = "ادمین گروه" if mode == "a" else "عضو عادی"
        head = f"🧪 نتیجهٔ آزمایش — هیچ پیام واقعی فرستاده یا پاک نشد، هیچ عضوی محدود نشد.\nنمونه: {who} در «{title or 'چت خصوصی'}»" + (f" نوشت: «{clip(text, 50)}»" if text else " (رویداد)")
        extra = "" if d["enabled"] else "\n(توجه: این قانون خاموش است؛ برای آزمایش روشن فرض شد.)"
        return Reply(head + extra + "\n\n" + self.engine.report(runs, draft.id), [[B("⬅️ برگشت به قانون", "p:rhub")]])

    # ------------------------------------------------------------ جمع‌آوری گزینه‌ها (برای هر رویداد/شرط/عمل)
    async def fc_start(self, ctx: PCtx, kind: str, key: str) -> Reply:
        comp = REG.table(kind).get(key)
        if not comp:
            raise PanelError("این گزینه دیگر وجود ندارد.")
        ctx.st["fc"] = {"kind": kind, "key": key, "i": 0, "vals": {}}
        return await self.fc_next(ctx)

    def _back(self, ctx) -> str:
        return {"trigger": "p:rtrig", "condition": "p:rcondn", "action": "p:ractn"}[ctx.st["fc"]["kind"]]

    async def fc_next(self, ctx: PCtx) -> Reply:
        fc = ctx.st["fc"]
        comp = REG.table(fc["kind"])[fc["key"]]
        if fc["i"] >= len(comp.fields):
            return await self.fc_finish(ctx, comp)
        f = comp.fields[fc["i"]]
        fc["field"] = f.name
        head = f"«{comp.label}» — مرحلهٔ {fc['i'] + 1} از {len(comp.fields)}\n{f.label}" + (f"\n({f.help})" if f.help else "")
        nav = [B("⬅️ مرحلهٔ قبل", "p:fcback"), B("✖️ لغو", "p:fccancel")]
        ctx.st.pop("await", None)
        if f.kind in ("text", "int", "photo"):
            ctx.st["await"] = "fc"
            kb = []
            if f.kind == "photo":
                head += "\nعکس را بفرستید، یا «رد کردن» را بزنید."
                kb.append([B("⏭ رد کردن", "p:fval:skip")])
            elif f.kind == "text" and not f.required:
                kb.append([B("⏭ رد کردن", "p:fval:skip")])
            elif f.kind == "int":
                head += f"\n(عدد بین {f.min} تا {f.max})" if f.min is not None else "\n(فقط عدد)"
            return Reply(head, kb + [nav])
        if f.kind == "choice":
            return Reply(head, [[B(lbl, f"p:fval:{val}")] for val, lbl in f.choices] + [nav])
        if f.kind == "bool":
            return Reply(head, [[B("✅ بله", "p:fval:1"), B("⛔ نه", "p:fval:0")], nav])
        if f.kind == "roles":
            cur = fc["vals"].setdefault(f.name, [])
            kb = [[B(("☑️ " if k in cur else "⬜ ") + lbl, f"p:frole:{k}")] for k, lbl in ROLE_LABELS.items()]
            return Reply(head + "\n(یک یا چند نقش را علامت بزنید)", kb + [[B("✅ تأیید", "p:fval:ok")], nav])
        if f.kind == "message":
            kb = [[B(f"📝 {t}", f"p:fval:{k}")] for k, t in self.store.list_message_keys()]
            return Reply(head, kb + [nav])
        if f.kind == "group":
            ctx.st["pick"] = {"ctx": "fc", "back": "p:fcback"}
            return await self.c_gpl(ctx, "0")
        raise PanelError("نوع گزینهٔ ناشناخته.")

    async def i_fc(self, ctx, text, photo, fwd):
        fc = ctx.st.get("fc")
        if not fc:
            return None
        comp = REG.table(fc["kind"])[fc["key"]]
        f = comp.fields[fc["i"]]
        if f.kind == "photo":
            if not photo:
                return Reply("لطفاً یک عکس بفرستید یا «رد کردن» را بزنید.", [[B("⏭ رد کردن", "p:fval:skip")]])
            fc["vals"][f.name] = photo
        elif f.kind == "int":
            v = to_int(norm(text or ""))
            if v is None or (f.min is not None and v < f.min) or (f.max is not None and v > f.max):
                return Reply(f"عدد معتبر نیست (بین {f.min} تا {f.max}). دوباره بفرستید:", [[B("✖️ لغو", "p:fccancel")]])
            fc["vals"][f.name] = v
        else:
            if not text or not text.strip():
                return Reply("لطفاً متن بنویسید:", [[B("✖️ لغو", "p:fccancel")]])
            if len(text) > 3500:
                return Reply("متن خیلی بلند است.", [[B("✖️ لغو", "p:fccancel")]])
            fc["vals"][f.name] = text.strip()
        fc["i"] += 1
        return await self.fc_next(ctx)

    async def c_fval(self, ctx: PCtx, val: str) -> Reply:
        fc = ctx.st.get("fc")
        if not fc:
            raise PanelError("چیزی در انتظار پاسخ نیست.")
        comp = REG.table(fc["kind"])[fc["key"]]
        f = comp.fields[fc["i"]]
        if val == "skip" and not f.required:
            fc["vals"].pop(f.name, None)
        elif f.kind == "roles":
            if not fc["vals"].get(f.name):
                raise PanelError("دست‌کم یک نقش را علامت بزنید.")
        elif f.kind == "choice":
            if val not in [c[0] for c in f.choices]:
                raise PanelError("گزینه معتبر نیست.")
            fc["vals"][f.name] = val
        elif f.kind == "bool":
            fc["vals"][f.name] = val == "1"
        elif f.kind == "message":
            if not self.store.get_message(val, "global"):
                raise PanelError("پیام پیدا نشد.")
            fc["vals"][f.name] = val
            fc["vals"]["title"] = self.store.message_title(val)
        else:
            raise PanelError("پاسخ نامعتبر.")
        fc["i"] += 1
        return await self.fc_next(ctx)

    async def c_frole(self, ctx: PCtx, role: str) -> Reply:
        fc = ctx.st.get("fc")
        if not fc or role not in ROLE_LABELS:
            raise PanelError("انتخاب نامعتبر.")
        cur = fc["vals"].setdefault("roles", [])
        cur.remove(role) if role in cur else cur.append(role)
        return await self.fc_next(ctx)

    async def c_fcback(self, ctx: PCtx) -> Reply:
        fc = ctx.st.get("fc")
        if not fc:
            return await self.c_rhub(ctx)
        ctx.st.pop("pick", None)
        if fc["i"] <= 0:
            back = self._back(ctx)
            ctx.st.pop("fc", None)
            ctx.st.pop("await", None)
            return await getattr(self, "c_" + back[2:])(ctx)
        fc["i"] -= 1
        return await self.fc_next(ctx)

    async def c_fccancel(self, ctx: PCtx) -> Reply:
        ctx.st.pop("fc", None)
        ctx.st.pop("await", None)
        ctx.st.pop("pick", None)
        return self.hub(ctx) if ctx.st.get("r") else await self.c_main(ctx)

    async def fc_finish(self, ctx: PCtx, comp) -> Reply:
        fc = ctx.st["fc"]
        err = REG.validate(fc["kind"], fc["key"], fc["vals"])
        if err:
            fc["i"], fc["vals"] = 0, {}
            r = await self.fc_next(ctx)
            r.text = f"❌ {err}\nدوباره از اول:\n\n" + r.text
            return r
        item = {"key": fc["key"], "params": fc["vals"]}
        d = self._r(ctx)["data"]
        kind = fc["kind"]
        ctx.st.pop("fc", None)
        ctx.st.pop("await", None)
        if kind == "trigger":
            d["trigger"] = item
            if d["target"] and not self._target_fits(d):
                d["target"] = None
            return self.hub(ctx, "✅ رویداد تنظیم شد." + ("\n⚠️ مقصد با این رویداد جور نبود و پاک شد؛ دوباره «کجا؟» را انتخاب کنید." if not d["target"] else ""))
        if kind == "condition":
            d["conditions"].append(item)
            return await self.c_rcond(ctx)
        d["actions"].append(item)
        return await self.c_ract(ctx)

    def _target_fits(self, d) -> bool:
        where = REG.triggers[d["trigger"]["key"]].where
        return ("private" in where) if d["target"] == "private" else ("group" in where)

    # ------------------------------------------------------------ فرمان‌ساز (مسیر کوتاه برای ساخت یک فرمان)
    async def c_cmds(self, ctx: PCtx) -> Reply:
        rules = [r for r in self.store.list_rules() if r.trigger.get("key") == "command"]
        kb = [[B(f"{'🟢' if r.enabled else '🔴'} {r.trigger['params']['name']}", f"p:ru:{r.id}")] for r in rules[:20]]
        kb += [[B("➕ فرمان تازه", "p:cnew")], [B("⬅️ برگشت", "p:main")]]
        return Reply("🛠 فرمان‌ساز\nفرمان‌هایی که ساخته‌اید (روی هرکدام بزنید تا ببینید، آزمایش کنید یا خاموش کنید):" if rules
                     else "🛠 فرمان‌ساز\nهنوز فرمانی نساخته‌اید. «فرمان تازه» را بزنید؛ فقط سه مرحله است.", kb)

    async def c_cnew(self, ctx: PCtx) -> Reply:
        ctx.st.pop("r", None)
        ctx.st["tmp"] = {}
        ctx.st["await"] = "c_name"
        return Reply("مرحلهٔ ۱ از ۳ — نام فرمان چه باشد؟\nمثلاً: ساعات کاری\n(کاربر همین را می‌نویسد؛ با «/» و زیرخط هم کار می‌کند: /ساعات_کاری)", [[B("✖️ لغو", "p:mx")]])

    async def i_c_name(self, ctx, text, photo, fwd):
        name = norm((text or "").strip().lstrip("/").replace("_", " "))
        if not name or len(name) > 40:
            return Reply("نام باید بین ۱ تا ۴۰ حرف باشد:", [[B("✖️ لغو", "p:mx")]])
        draft = {"name": name, "enabled": True, "priority": 50, "target": "all", "trigger": {"key": "command", "params": {"name": name}},
                 "conditions": [], "actions": [], "stop_after": False, "cooldown": 3}
        err = [e for e in validate_rule({**draft, "actions": [{"key": "delete_message", "params": {}}]}) if "رزرو" in e]
        if err:
            return Reply(err[0], [[B("✖️ لغو", "p:mx")]])
        ctx.st["tmp"] = {"name": name}
        ctx.st["await"] = "c_text"
        return Reply(f"مرحلهٔ ۲ از ۳ — جواب فرمان «{name}» چه باشد؟\nمتن را بفرستید؛ اگر عکس با کپشن بفرستید، همان عکس و کپشن جواب می‌شود.\nمتغیرها: {{نام}} {{گروه}}", [[B("✖️ لغو", "p:mx")]])

    async def i_c_text(self, ctx, text, photo, fwd):
        if not (text or "").strip() and not photo:
            return Reply("متن یا عکس بفرستید:", [[B("✖️ لغو", "p:mx")]])
        ctx.st["tmp"].update({"text": (text or "").strip() or "‌", "photo": photo})
        ctx.st.pop("await", None)
        kb = []
        if self.auth.can_global(ctx.user.id):
            kb.append([B("🌐 همهٔ گروه‌های فعال", "p:ctarget:all")])
        kb.append([B("📍 یک گروه مشخص", "p:ctargetg")])
        if self.auth.can_global(ctx.user.id):
            kb.append([B("💬 چت خصوصی با ربات", "p:ctarget:private")])
        kb.append([B("✖️ لغو", "p:mx")])
        return Reply("مرحلهٔ ۳ از ۳ — این فرمان کجا کار کند؟", kb)

    async def c_ctarget(self, ctx: PCtx, val: str) -> Reply:
        return await self.cmd_make_draft(ctx, val)

    async def c_ctargetg(self, ctx: PCtx) -> Reply:
        return await self.start_pick(ctx, "cmdtarget", "p:mx")

    async def cmd_make_draft(self, ctx: PCtx, target: str) -> Reply:
        tmp = ctx.st.get("tmp") or {}
        if "name" not in tmp or "text" not in tmp:
            raise PanelError("دوباره از «فرمان تازه» شروع کنید.")
        self._need_target_perm(ctx, target)
        params = {"text": tmp["text"], "where": "same", "reply": True}
        if tmp.get("photo"):
            params["photo"] = tmp["photo"]
        d = new_draft()
        d["data"].update({"name": tmp["name"], "target": target,
                          "trigger": {"key": "command", "params": {"name": tmp["name"]}},
                          "actions": [{"key": "send_text", "params": params}]})
        ctx.st["r"] = d
        ctx.st.pop("tmp", None)
        return self.hub(ctx, "✅ فرمان آماده است. «آزمایش» را بزنید و بعد «ذخیره».")
