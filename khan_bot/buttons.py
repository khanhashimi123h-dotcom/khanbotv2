"""اجرای دکمه‌های زیر پیام‌ها (مستقل از کتابخانهٔ تلگرام)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .engine import Engine
from .registry import Event


@dataclass
class PressResult:
    alert: Optional[str] = None


async def handle_callback_data(engine: Engine, data: str, uid: int, first_name: str, username,
                               chat_id: int, chat_type: str, chat_title: str, message_id: Optional[int]) -> PressResult:
    try:
        _, mid, buid = data.split(":", 2)
        row = engine.store.get_message_by_id(int(mid))
    except ValueError:
        return PressResult("این دکمه معتبر نیست.")
    return await _press(engine, row, buid, uid, first_name, username, chat_id, chat_type, chat_title, message_id)


async def _press(engine, row, buid, uid, first_name, username, chat_id, chat_type, chat_title, message_id) -> PressResult:
    if not row:
        return PressResult("این دکمه دیگر فعال نیست.")
    btn = next((b for b in row.buttons if b["uid"] == buid), None)
    if not btn:
        return PressResult("این دکمه دیگر فعال نیست.")
    ev = Event("message", chat_id, chat_type, chat_title, uid, first_name, username, text="", message_id=message_id,
               source="button")
    where = btn.get("delivery", "chat")
    # در گروه، پیام «همین گروه» از تنظیم همین گروه خوانده می‌شود (نه گروه دیگر)
    ctx = engine.make_ctx(ev)
    kind, target = btn["kind"], btn["target"]
    res = None
    if kind == "url" and chat_type == "group":
        res = await engine.deliver(ctx, btn["label"], None, [[{"text": btn["label"], "url": target}]], "private")
        return PressResult("لینک در چت خصوصی‌ات فرستاده شد." if res.ok else "اول در چت خصوصی ربات /start را بزن.")
    if kind == "message":
        res = await engine.send_library(target, ctx, "same" if where == "chat" else "private", reply=True)
    elif kind == "command" and target in ("rules", "help"):
        if target == "rules" and chat_type == "group" and not engine.store.feature_enabled(chat_id, "rules_cmd"):
            return PressResult("نمایش قوانین در این گروه خاموش است.")
        res = await engine.send_library(target, ctx, "same" if where == "chat" else "private", reply=True)
    elif kind == "command" and target.startswith("rule:"):
        rule = engine.store.get_rule(int(target[5:]))
        if not rule or rule.trigger.get("key") != "command":
            return PressResult("این فرمان دیگر وجود ندارد.")
        ev.text = "/" + rule.trigger["params"]["name"]
        runs = await engine.run(ev, rules=[rule])
        ok = bool(runs) and all(r.ok for run in runs for r in run.results)
        alert = "فرمان اجرا شد." if ok else "فرمان اجرا نشد (شرط‌ها یا دسترسی‌ها را بررسی کنید)."
        await _button_trigger(engine, btn, ev)
        return PressResult(alert)
    else:
        return PressResult("این دکمه تنظیم درستی ندارد.")
    await _button_trigger(engine, btn, ev)
    if res and not res.ok:
        if "خصوصی" in res.text or "استارت" in res.text:
            return PressResult("ابتدا ربات را در چت خصوصی استارت کنید، بعد دوباره دکمه را بزنید.")
        return PressResult("ارسال نشد: " + res.text)
    return PressResult("پاسخ در چت خصوصی شما فرستاده شد." if where == "private" and chat_type == "group"
                       else None)


async def _button_trigger(engine, btn, ev):
    """قانون‌هایی که با «فشردن دکمه» شروع می‌شوند؛ فقط یک مرحله (جلوگیری از زنجیرهٔ بی‌پایان)."""
    bev = Event("button", ev.chat_id, ev.chat_type, ev.chat_title, ev.user_id, ev.first_name, ev.username,
                text=btn["label"], message_id=ev.message_id, source="button")
    await engine.run(bev)
