"""موتور قانون‌ها: رویداد ← شرط‌ها ← عمل‌ها، با ترتیب قابل پیش‌بینی و حالت آزمایشی."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional

from . import BOT_NAME
from .gateway import DryGateway, Gateway, GatewayError
from .perms import Auth
from .registry import REG, ActionResult, Event, RESERVED_COMMANDS
from .store import BUILTIN_MESSAGES, PRIVATE_START_TEXT, Rule, Store
from .start_menu import home_rows
from .text import clip, norm, render

log = logging.getLogger("khan_bot.engine")


@dataclass
class Ctx:
    gw: Gateway
    store: Store
    auth: Auth
    engine: "Engine"
    event: Event
    dry: bool
    values: dict
    rule: Optional[Rule] = None

    async def role(self) -> str:
        if self.event.role is None:
            self.event.role = await self.auth.role(self.event.chat_id, self.event.user_id)
        return self.event.role


@dataclass
class RuleRun:
    rule: Rule
    results: list = field(default_factory=list)


def build_buttons(msg, *, private_links=False) -> Optional[list]:
    """دکمه‌های ذخیره‌شده ← ردیف‌های دکمهٔ شیشه‌ای. callback: bt:<شناسهٔ پیام>:<شناسهٔ دکمه>"""
    rows: list = []
    for b in msg.buttons:
        item = ({"text": b["label"], "url": b["target"]} if b["kind"] == "url" and not private_links
                else {"text": b["label"], "data": f"bt:{msg.id}:{b['uid']}"})
        if not rows or b.get("newrow", True):
            rows.append([item])
        else:
            rows[-1].append(item)
    return rows or None


def describe_rule(d: dict, store: Store) -> str:
    trig = d.get("trigger")
    lines = [f"قانون «{d.get('name') or 'بدون نام'}» — {'روشن' if d.get('enabled') else 'خاموش'}، اولویت {d.get('priority', 50)}"]
    lines.append("• چه وقت؟ " + (REG.describe("trigger", trig["key"], trig.get("params", {})) if trig else "⚠️ تعیین نشده"))
    lines.append("• کجا؟ " + (store.target_label(d["target"]) if d.get("target") else "⚠️ تعیین نشده"))
    conds = d.get("conditions") or []
    lines.append("• با چه شرطی؟ " + ("؛ ".join(REG.describe("condition", c["key"], c.get("params", {})) for c in conds)
                                   if conds else "بدون شرط (برای همه)"))
    acts = d.get("actions") or []
    if acts:
        lines.append("• چه کاری؟ (به ترتیب)")
        for i, a in enumerate(acts, 1):
            lines.append(f"   {i}) " + REG.describe("action", a["key"], a.get("params", {})))
    else:
        lines.append("• چه کاری؟ ⚠️ هنوز عملی اضافه نشده")
    if d.get("stop_after"):
        lines.append("• پس از اجرای این قانون، قانون‌های بعدی اجرا نمی‌شوند.")
    return "\n".join(lines)


def validate_rule(d: dict) -> list:
    errs = []
    if not (d.get("name") or "").strip():
        errs.append("نام قانون را بنویسید.")
    trig = d.get("trigger")
    if not trig:
        errs.append("مشخص کنید قانون «چه وقت» اجرا شود.")
    else:
        e = REG.validate("trigger", trig["key"], trig.get("params", {}))
        if e:
            errs.append(e)
        elif trig["key"] == "command":
            name = norm(trig["params"]["name"].lstrip("/").replace("_", " "))
            if name.replace(" ", "_") in RESERVED_COMMANDS or name in RESERVED_COMMANDS:
                errs.append(f"نام «{name}» برای فرمان‌های اصلی ربات رزرو است؛ نام دیگری بگذارید.")
    target = d.get("target")
    if not target:
        errs.append("مشخص کنید قانون «کجا» اجرا شود.")
    elif trig and trig["key"] in REG.triggers:
        where = REG.triggers[trig["key"]].where
        if target == "private" and "private" not in where:
            errs.append("این رویداد در چت خصوصی رخ نمی‌دهد؛ مقصد را به گروه تغییر دهید.")
        if target != "private" and "group" not in where:
            errs.append("این رویداد فقط در چت خصوصی معنا دارد.")
    for c in d.get("conditions") or []:
        e = REG.validate("condition", c["key"], c.get("params", {}))
        if e:
            errs.append(e)
    if not d.get("actions"):
        errs.append("دست‌کم یک عمل اضافه کنید.")
    for a in d.get("actions") or []:
        e = REG.validate("action", a["key"], a.get("params", {}))
        if e:
            errs.append(e)
        elif target == "private" and REG.actions[a["key"]].needs:
            errs.append("پاک‌کردن پیام و محدودکردن کاربر در چت خصوصی ممکن نیست.")
    return errs


def rule_needs(d: dict) -> set:
    need = set()
    for a in d.get("actions") or []:
        comp = REG.actions.get(a["key"])
        if comp and comp.needs:
            need |= set(comp.needs(a.get("params", {})))
    return need


class Engine:
    def __init__(self, store: Store, auth: Auth, gw: Gateway):
        self.store, self.auth, self.gw = store, auth, gw
        self._last: dict = {}

    # ----------------------------------------------------------- متغیرها و ارسال
    def values(self, event: Event, extra: Optional[dict] = None) -> dict:
        name = event.first_name or "دوست"
        d = {"نام": name, "نام_کاربری": ("@" + event.username) if event.username else name,
             "آیدی": str(event.user_id), "گروه": event.chat_title if event.chat_type == "group" else "",
             "ربات": BOT_NAME}
        if extra:
            d.update(extra)
        return d

    def make_ctx(self, event: Event, dry=False, rule=None, values=None) -> Ctx:
        gw = DryGateway(self.gw) if dry else self.gw
        return Ctx(gw, self.store, self.auth, self, event, dry, values or self.values(event), rule)

    async def deliver(self, ctx: Ctx, text: str, photo, buttons, where="same", reply=False) -> ActionResult:
        e = ctx.event
        chat = e.chat_id if (where == "same" or e.chat_type == "private") else e.user_id
        label = "همین چت" if chat == e.chat_id else "چت خصوصی کاربر"
        if not (text or "").strip() and not photo:
            return ActionResult(False, "متن پیام خالی است")
        if ctx.dry:
            return ActionResult(True, f"فرستاده می‌شد ← {label}: «{clip(text, 70)}»", True)
        try:
            mid = await ctx.gw.send_message(chat, text, photo=photo, buttons=buttons,
                                      reply_to=e.message_id if (reply and chat == e.chat_id) else None)
            if chat < 0 and buttons:
                self.store.bind_command_message(chat, mid, e.user_id)
        except GatewayError as ex:
            return ActionResult(False, str(ex))
        return ActionResult(True, f"پیام فرستاده شد ← {label}")

    async def send_library(self, key: str, ctx: Ctx, where="same", reply=False, values=None) -> ActionResult:
        e = ctx.event
        msg, _ = self.store.resolve_message(key, e.chat_id if e.chat_type == "group" else None)
        if not msg:
            return ActionResult(False, f"پیام «{key}» پیدا نشد")
        template = msg.text
        if key == "start" and e.chat_type == "private" and template == BUILTIN_MESSAGES["start"][1]:
            template = PRIVATE_START_TEXT
        text = render(template, values or ctx.values)
        buttons = build_buttons(msg, private_links=e.chat_type == "group" and where == "same")
        if key == "start" and e.chat_type == "private":
            buttons = home_rows(self.store) + (buttons or [])
        return await self.deliver(ctx, text, msg.photo, buttons, where, reply)

    # ----------------------------------------------------------- اجرا
    def _target_ok(self, rule: Rule, e: Event, dry: bool) -> bool:
        if e.chat_type == "private":
            return rule.target == "private"
        if rule.target == "all":
            return True
        return rule.target == f"g:{e.chat_id}"

    async def run(self, event: Event, *, dry=False, rules: Optional[list] = None) -> list:
        if event.chat_type == "group" and not dry:
            g = self.store.get_group(event.chat_id)
            if not g or not g.active or not self.store.feature_enabled(event.chat_id, "custom_rules"):
                return []
        pool = rules if rules is not None else self.store.list_rules()
        runs: list = []
        for rule in sorted(pool, key=lambda r: (-r.priority, r.id)):
            if not rule.enabled or not self._target_ok(rule, event, dry):
                continue
            trig = REG.triggers.get(rule.trigger.get("key"))
            if not trig or not trig.func(rule.trigger.get("params", {}), event):
                continue
            ctx = self.make_ctx(event, dry, rule)
            if not await self._conditions_ok(rule, ctx):
                continue
            ck = (rule.id, event.chat_id, event.user_id)
            if not dry and rule.cooldown and time.time() - self._last.get(ck, 0) < rule.cooldown:
                continue
            if not dry:
                self._last[ck] = time.time()
            run = RuleRun(rule)
            for a in rule.actions:
                run.results.append(await self._run_action(a, ctx))
            runs.append(run)
            if rule.stop_after:
                break
        return runs

    async def _conditions_ok(self, rule: Rule, ctx: Ctx) -> bool:
        for c in rule.conditions:
            comp = REG.conditions.get(c["key"])
            if not comp:
                return False
            try:
                if not await comp.func(c.get("params", {}), ctx.event, ctx):
                    return False
            except Exception:
                log.exception("خطا در شرط %s", c["key"])
                return False
        return True

    async def _run_action(self, a: dict, ctx: Ctx) -> ActionResult:
        comp = REG.actions.get(a["key"])
        if not comp:
            return ActionResult(False, "این عمل دیگر وجود ندارد (ماژول آن حذف شده است)")
        try:
            return await comp.func(a.get("params", {}), ctx.event, ctx)
        except GatewayError as ex:
            return ActionResult(False, str(ex))
        except Exception:   # نباید یک عمل خراب بقیه را از کار بیندازد
            log.exception("خطا در عمل %s", a["key"])
            return ActionResult(False, "فرمان انجام نشد.")

    # ----------------------------------------------------------- رفتارهای داخلی
    async def welcome(self, event: Event) -> Optional[ActionResult]:
        if not self.store.feature_enabled(event.chat_id, "welcome"):
            return None
        ctx = self.make_ctx(event)
        try:
            return await self.send_library("welcome", ctx)
        except GatewayError as ex:
            return ActionResult(False, str(ex))

    async def show_message(self, key: str, event: Event, where="same", reply=True) -> ActionResult:
        ctx = self.make_ctx(event)
        try:
            return await self.send_library(key, ctx, where, reply)
        except GatewayError as ex:
            return ActionResult(False, str(ex))

    async def warn(self, event: Event) -> ActionResult:
        from .builtins import do_warn
        return await do_warn(self.make_ctx(event), event)

    # ----------------------------------------------------------- آزمایش (بدون اثر واقعی)
    async def simulate(self, event: Event, draft: Rule, other_rules: Optional[list] = None) -> list:
        pool = [r for r in (other_rules if other_rules is not None else self.store.list_rules()) if r.id != draft.id]
        pool.append(draft)
        return await self.run(event, dry=True, rules=pool)

    def report(self, runs: list, draft_id: int) -> str:
        if not runs:
            return "هیچ قانونی با این نمونه اجرا نمی‌شود."
        out = ["قانون‌هایی که اجرا می‌شوند (به ترتیب اولویت):"]
        for i, r in enumerate(runs, 1):
            mark = " ← همین قانونِ در حال ساخت" if r.rule.id == draft_id else ""
            out.append(f"{i}) «{r.rule.name}» (اولویت {r.rule.priority}){mark}")
            for res in r.results:
                out.append(f"    {'✔️' if res.ok else '❌'} {res.text}")
            if r.rule.stop_after:
                out.append("    ⛔ پس از این قانون، قانون‌های بعدی اجرا نمی‌شوند.")
        if not any(r.rule.id == draft_id for r in runs):
            out.append("\n⚠️ قانون در حال ساخت با این نمونه اجرا نمی‌شود (شرط‌ها، مقصد یا رویداد را بررسی کنید).")
        return "\n".join(out)
