"""رویدادها، شرط‌ها، عمل‌ها و قابلیت‌های آمادهٔ ربات. ماژول‌های تازه هم دقیقاً همین‌طور ثبت می‌شوند."""
from __future__ import annotations

from .content_locks import LOCKS
from .registry import (REG, ActionResult, Feature, Field, SettingDef, PERM_NEED_TEXT, ROLE_LABELS, STAFF_ROLES)
from .text import clip, norm, vars_hint, DEFAULT_VARS

# ============================================================ رویدادها (چه وقت؟)
@REG.trigger("member_join", "عضو تازه وارد گروه شود", where=("group",),
             describe=lambda p: "عضو تازه‌ای وارد گروه شود")
def t_join(p, e):
    return e.type == "member_join"


@REG.trigger("command", "کسی یک فرمان بفرستد (مثل «ساعات کاری» یا /hours)",
             [Field("name", "نام فرمان", "text", help="مثلاً: ساعات کاری  یا  hours")],
             describe=lambda p: f"کسی فرمان «{p.get('name', '')}» را بفرستد")
def t_command(p, e):
    if e.type != "message":
        return False
    name = norm(p.get("name", "").strip().lstrip("/").replace("_", " "))
    if not name:
        return False
    if not e.is_slash and name.isascii():
        return False          # فرمان لاتین فقط با «/» کار می‌کند؛ فارسی با یا بدون «/»
    t = e.command_text
    return t == name or t.startswith(name + " ")


@REG.trigger("text", "کسی یک کلمه یا عبارت بنویسد",
             [Field("phrase", "کلمه یا عبارت", "text"),
              Field("mode", "نوع تطبیق", "choice", [("exact", "دقیقاً همین متن"), ("contains", "هر جای پیام باشد")])],
             describe=lambda p: ("پیام دقیقاً «%s» باشد" if p.get("mode") == "exact" else "پیام شامل «%s» باشد") % p.get("phrase", ""))
def t_text(p, e):
    if e.type != "message" or e.source == "button":
        return False
    a, b = norm(e.text), norm(p.get("phrase", ""))
    return bool(b) and (a == b if p.get("mode") == "exact" else b in a)


@REG.trigger("link", "کسی لینک بفرستد", describe=lambda p: "کسی در پیامش لینک بفرستد")
def t_link(p, e):
    return e.type == "message" and e.has_link


@REG.trigger("button", "کسی یک دکمه را بزند",
             [Field("label", "نوشتهٔ روی دکمه", "text")],
             describe=lambda p: f"کسی دکمهٔ «{p.get('label', '')}» را بزند")
def t_button(p, e):
    return e.type == "button" and norm(e.text) == norm(p.get("label", ""))


# ============================================================ شرط‌ها (با چه شرطی؟)
@REG.condition("group_is", "فقط در یک گروه مشخص", [Field("group", "گروه", "group")],
               describe=lambda p: "در گروه «%s» باشد" % p.get("title", p.get("group")))
async def c_group(p, e, ctx):
    return str(e.chat_id) == str(p.get("group"))


@REG.condition("role_in", "نقش فرستنده", [Field("roles", "نقش‌های مجاز", "roles")],
               describe=lambda p: "فرستنده «%s» باشد" % "، ".join(ROLE_LABELS.get(r, r) for r in p.get("roles", [])))
async def c_role(p, e, ctx):
    return (await ctx.role()) in p.get("roles", [])


@REG.condition("text_equals", "متن پیام دقیقاً برابر باشد", [Field("text", "متن", "text")],
               describe=lambda p: f"متن پیام دقیقاً «{p.get('text', '')}» باشد")
async def c_eq(p, e, ctx):
    return norm(e.text) == norm(p.get("text", ""))


@REG.condition("text_contains", "پیام شامل عبارتی باشد", [Field("text", "عبارت", "text")],
               describe=lambda p: f"پیام شامل «{p.get('text', '')}» باشد")
async def c_contains(p, e, ctx):
    return norm(p.get("text", "")) in norm(e.text)


# ============================================================ عمل‌ها (چه کاری؟)
def _send_text_desc(p):
    s = f"فرستادن پیام «{clip(p.get('text', ''), 40)}»"
    if p.get("photo"):
        s += " همراه عکس"
    if p.get("where") == "private":
        s += " در خصوصیِ همان کاربر"
    return s


@REG.action("send_text", "فرستادن یک پیام (متن، با عکس دلخواه)",
            [Field("text", "متن پیام", "text", help="می‌توانید از این متغیرها استفاده کنید: " + vars_hint(DEFAULT_VARS)),
             Field("photo", "عکس (دلخواه)", "photo", required=False),
             Field("where", "پیام کجا فرستاده شود؟", "choice",
                   [("same", "همان چتی که رویداد در آن بود"), ("private", "در خصوصیِ همان کاربر")], default="same"),
             Field("reply", "زیر پیام کاربر ریپلای شود؟", "bool", required=False, default=True)],
            describe=_send_text_desc)
async def a_send_text(p, e, ctx):
    from .text import render
    return await ctx.engine.deliver(ctx, render(p.get("text", ""), ctx.values), p.get("photo"), None,
                                    p.get("where", "same"), bool(p.get("reply", True)))


@REG.action("send_library", "نمایش یک پیام ذخیره‌شده (همراه دکمه‌هایش)",
            [Field("message", "کدام پیام؟", "message"),
             Field("where", "پیام کجا فرستاده شود؟", "choice",
                   [("same", "همان چتی که رویداد در آن بود"), ("private", "در خصوصیِ همان کاربر")], default="same"),
             Field("reply", "زیر پیام کاربر ریپلای شود؟", "bool", required=False, default=True)],
            describe=lambda p: "نمایش پیام ذخیره‌شدهٔ «%s»%s" % (p.get("title", p.get("message")),
                                                                " در خصوصیِ کاربر" if p.get("where") == "private" else ""))
async def a_send_library(p, e, ctx):
    return await ctx.engine.send_library(p.get("message"), ctx, p.get("where", "same"), bool(p.get("reply", True)))


async def _need_group_perm(e, ctx, perm):
    if e.chat_type != "group":
        return ActionResult(False, "این عمل فقط در گروه ممکن است")
    perms = await ctx.gw.bot_permissions(e.chat_id)
    ok = perms.can_delete if perm == "delete" else perms.can_restrict
    if not ok:
        return ActionResult(False, PERM_NEED_TEXT[perm])
    return None


@REG.action("delete_message", "پاک‌کردن پیامِ کاربر", describe=lambda p: "پاک‌کردن پیامِ کاربر",
            needs=lambda p: ["delete"])
async def a_delete(p, e, ctx):
    bad = await _need_group_perm(e, ctx, "delete")
    if bad:
        return bad
    if not e.message_id:
        return ActionResult(False, "پیامی برای پاک‌کردن وجود ندارد")
    if ctx.dry:
        return ActionResult(True, "پیام پاک می‌شد", True)
    await ctx.gw.delete_message(e.chat_id, e.message_id)
    return ActionResult(True, "پیام پاک شد")


async def restrict_impl(ctx, e, minutes: int) -> ActionResult:
    if e.chat_type != "group":
        return ActionResult(False, "این عمل فقط در گروه ممکن است")
    if (await ctx.role()) in STAFF_ROLES:
        return ActionResult(False, "محدودکردن مدیران ممکن نیست")
    bad = await _need_group_perm(e, ctx, "restrict")
    if bad:
        return bad
    if ctx.dry:
        return ActionResult(True, f"کاربر {minutes} دقیقه محدود می‌شد", True)
    await ctx.gw.restrict(e.chat_id, e.user_id, minutes)
    return ActionResult(True, f"کاربر {minutes} دقیقه محدود شد")


@REG.action("restrict_user", "محدودکردن موقت کاربر (نتواند پیام بدهد)",
            [Field("minutes", "چند دقیقه؟", "int", min=1, max=10080)],
            describe=lambda p: f"محدودکردن کاربر برای {p.get('minutes')} دقیقه", needs=lambda p: ["restrict"])
async def a_restrict(p, e, ctx):
    return await restrict_impl(ctx, e, int(p["minutes"]))


async def do_warn(ctx, e) -> ActionResult:
    if e.chat_type != "group":
        return ActionResult(False, "اخطار فقط در گروه ممکن است")
    if (await ctx.role()) in STAFF_ROLES:
        return ActionResult(False, "به مدیران اخطار داده نمی‌شود")
    limit = ctx.store.setting_value(e.chat_id, "warn", "limit")
    mins = ctx.store.setting_value(e.chat_id, "warn", "mute_minutes")
    if ctx.dry:
        return ActionResult(True, f"اخطار داده می‌شد (با رسیدن به {limit} اخطار، {mins} دقیقه محدودیت)", True)
    count = ctx.store.add_warn(e.chat_id, e.user_id)
    vals = dict(ctx.values, تعداد_اخطار=str(count), حد_اخطار=str(limit))
    ok, notes = True, [f"اخطار {count} از {limit} ثبت شد"]
    r = await ctx.engine.send_library("warn", ctx, "same", False, vals)
    if not r.ok:
        ok = False
        notes.append("پیام اخطار فرستاده نشد: " + r.text)
    if count >= limit:
        r2 = await restrict_impl(ctx, e, int(mins))
        if r2.ok:
            ctx.store.reset_warns(e.chat_id, e.user_id)
            notes.append("به حد اخطار رسید؛ " + r2.text)
        else:
            ok = False
            notes.append("به حد اخطار رسید ولی " + r2.text)
    return ActionResult(ok, " / ".join(notes))


@REG.action("warn_user", "دادن اخطار به کاربر (با رسیدن به حد، محدودیت موقت)",
            describe=lambda p: "دادن اخطار به کاربر", needs=lambda p: ["restrict"])
async def a_warn(p, e, ctx):
    return await do_warn(ctx, e)


# ============================================================ قابلیت‌های آمادهٔ ربات
REG.feature(Feature("welcome", "پیام خوش‌آمد", "وقتی عضو تازه‌ای وارد گروه می‌شود، پیام خوش‌آمد فرستاده شود."))
REG.feature(Feature("rules_cmd", "فرمان /rules", "نمایش قوانین گروه با /rules یا دکمه."))
REG.feature(Feature("warn", "سامانهٔ اخطار", "مدیران با /warn اخطار می‌دهند؛ با رسیدن به حد، کاربر موقتاً محدود می‌شود.",
                    settings=[SettingDef("limit", "حداکثر اخطار", 3, 1, 20),
                              SettingDef("mute_minutes", "مدت محدودیت (دقیقه)", 60, 5, 10080, 5)],
                    needs=["restrict"]))
REG.feature(Feature("clean_service", "پاک‌کردن پیام‌های ورود/خروج", "پیام‌های سیستمی «فلانی وارد شد» پاک شوند.",
                    default_enabled=False, needs=["delete"]))
REG.feature(Feature("custom_rules", "قانون‌های سفارشی", "اجرای قانون‌هایی که از «قانون‌ساز» ساخته‌اید."))

# امکانات تازه: مدیران گروه می‌توانند از /group_settings نیز تغییر دهند.
REG.feature(Feature("anti_spam", "ضد اسپم", "حذف پیام‌های خیلی سریع/تکراری؛ مدیران مستثنا", default_admin_edit=True,
                    settings=[SettingDef("max_messages", "حد پیام در ۱۰ ثانیه", 6, 3, 20)], needs=["delete"]))
for key, label in LOCKS.items():
    description = "حذف پیام‌های مشمول این قفل از اعضای عادی"
    if key == "anti_link":
        description = "ارسال لینک فقط برای مدیران گروه، بن در تخلف چهارم"
    elif key == "selfie_lock":
        description = "حذف ویدیوی دایره‌ای تلگرام"
    REG.feature(Feature(key, label, description, default_enabled=key in ("anti_link", "sticker_lock"),
                        default_admin_edit=True, needs=["delete", "restrict"] if key == "anti_link" else ["delete"]))
REG.feature(Feature("fun", "سرگرمی گروه", "لطیفه، بازی، شعر، چیستان و مسابقه", default_admin_edit=True))
REG.feature(Feature("ai_chat", "هوش مصنوعی گروه", "پاسخ به /ai با کلید اختصاصی و محدودیت تعداد درخواست", default_enabled=False,
                    default_admin_edit=True))
REG.feature(Feature("bad_stickers", "استیکرهای ممنوع", "حذف استیکرهای انتخاب‌شده با شناسهٔ پایدار", default_admin_edit=True,
                    needs=["delete"]))
