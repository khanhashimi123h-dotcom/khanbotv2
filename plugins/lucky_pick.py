"""ماژول نمونه: «انتخاب تصادفی».

این فایل نشان می‌دهد چطور یک عمل تازه به ربات اضافه می‌شود. بعد از راه‌اندازی مجدد ربات:
  • در «قانون‌ساز ← عمل‌ها» گزینهٔ «انتخاب تصادفی از یک فهرست» ظاهر می‌شود.
  • در «قابلیت‌ها» یک قابلیت تازه به نام «نمونهٔ ماژول: انتخاب تصادفی» ظاهر می‌شود.

قاعده‌ها:
  1) فقط از REG (ثبت‌کنندهٔ ربات) استفاده کنید؛ هیچ‌چیز از تلگرام اجرا نمی‌شود مگر عمل‌های ثبت‌شده.
  2) تابع عمل باید ActionResult برگرداند. اگر ctx.dry درست بود (حالت آزمایش) هیچ کار واقعی نکنید.
  3) برای فرستادن پیام از ctx.engine.deliver استفاده کنید تا خطاها و حالت آزمایش درست مدیریت شوند.
"""
import random

from khan_bot.registry import REG, ActionResult, Feature, Field, SettingDef
from khan_bot.text import render

REG.feature(Feature(
    "lucky_pick", "نمونهٔ ماژول: انتخاب تصادفی",
    "اگر خاموش باشد، عمل «انتخاب تصادفی» در این گروه کاری نمی‌کند.",
    settings=[SettingDef("count", "تعداد گزینه‌های انتخابی", 1, 1, 5)]))


def _validate(p):
    items = [x for x in p.get("items", "").split("|") if x.strip()]
    return None if len(items) >= 2 else "دست‌کم دو گزینه بنویسید و با | از هم جدا کنید."


@REG.action(
    "lucky_pick", "انتخاب تصادفی از یک فهرست (ماژول نمونه)",
    [Field("items", "گزینه‌ها (با | جدا کنید)", "text", help="مثلاً: چای|قهوه|شیر"),
     Field("prefix", "جملهٔ آغاز", "text", required=False, help="مثلاً: پیشنهاد امروز:")],
    describe=lambda p: "انتخاب تصادفی از «%s»" % p.get("items", ""),
    validate=_validate)
async def lucky_pick(p, e, ctx):
    if e.chat_type == "group" and not ctx.store.feature_enabled(e.chat_id, "lucky_pick"):
        return ActionResult(False, "قابلیت «انتخاب تصادفی» در این گروه خاموش است")
    items = [x.strip() for x in p["items"].split("|") if x.strip()]
    n = min(int(ctx.store.setting_value(e.chat_id if e.chat_type == "group" else None, "lucky_pick", "count")), len(items))
    chosen = "، ".join(random.sample(items, n))
    text = render((p.get("prefix") or "") + " " + chosen, ctx.values).strip()
    return await ctx.engine.deliver(ctx, text, None, None, "same", True)
