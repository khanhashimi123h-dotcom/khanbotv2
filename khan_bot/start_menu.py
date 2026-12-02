"""Public pages and owner-managed destinations for the private start menu."""
import re

from .store import GLOBAL

SELLER = "https://t.me/PASHTOON_02"
LINK_COMMANDS = {"تنظیم کانال دستورات": "channel", "تنظیم گروه پشتیبانی": "support"}
LABELS = {
    "fa": {"buy": "💻 خرید مستقیم از سازنده", "trial": "🎁 آموزش تست ربات",
           "why": "🧐 چرا ربات ما؟", "history": "📅 تاریخچه تیم", "features": "📊 امکانات ربات",
           "channel": "📢 کانال دستورات", "support": "💬 گروه پشتیبانی", "guide": "💡 راهنما و نکات مهم",
           "lang": "🇬🇧 To English", "back": "🔙 بازگشت"},
    "en": {"buy": "💻 Buy from the creator", "trial": "🎁 How to try the bot",
           "why": "🧐 Why choose this bot?", "history": "📅 Our story", "features": "📊 Bot features",
           "channel": "📢 Commands channel", "support": "💬 Support group", "guide": "💡 Tips and guide",
           "lang": "🇦🇫 فارسی", "back": "🔙 Back"},
}
PAGES = {
    "fa": {
        "trial": "۱. از «خرید مستقیم از سازنده» بپرس که تست برای گروهت در دسترس است یا نه.\n۲. پس از هماهنگی، ربات را به یک گروه آزمایشی اضافه کن و دسترسی مدیریت لازم را بده.\n۳. بعد از فعال‌شدن گروه، با حساب مدیر «کاربرد» را بفرست. سپس روی یک پیام آزمایشی ریپلای کن و بنویس «پین» تا نتیجه را همان‌جا ببینی.",
        "why": "وقتی گروه شلوغ می‌شود، برای مدیریت یک پیام کافی است رویش ریپلای کنی و بنویسی «پین» یا «حذف». قفل لینک کمک می‌کند تبلیغات مزاحم کمتر شود و آمار روزانه نشان می‌دهد چه کسانی در گروه فعال‌اند. پیش از خرید، از سازنده بپرس کدام قابلیت‌ها به درد گروه خودت می‌خورد.",
        "history": "خان از یک نیاز ساده شکل گرفت؛ مدیر گروه باید بتواند همان‌جایی که گفتگو جریان دارد، به فارسی کارش را انجام بدهد. کنار فرمان‌های مدیریت اعضا، کارت آیدی و آمار فعالیت هم جای گرفتند. امروز نجوا و چیستان هم بخشی از ربات‌اند تا گروه در کنار نظم، جایی برای گپ و سرگرمی داشته باشد.",
        "features": "🛡 محافظت از گروه — قفل لینک و استیکر، سکوت و بن.\n👑 مدیریت اعضا — تعیین مقام، پین پیام و حذف با ریپلای.\n📊 شناخت اعضا — کارت آیدی، لقب و آمار فعالیت امروز و دیروز.\n🤫 نجوا — پیام خصوصی در گروه با دکمه‌های خواندن و پاسخ.\n🎲 سرگرمی — چیستان، بررسی جواب و رفتن به سؤال بعدی.\n🖼 ابزار رسانه — تبدیل عکس به استیکر و استیکر به عکس با ریپلای.",
        "guide": "از کجا شروع کنم؟\nدر گروه فعال، با حساب مدیر «کاربرد» را بفرست تا راهنمای فرمان‌ها باز شود.\n\nچطور کسی را ترفیع بدهم؟\nروی پیام همان عضو ریپلای کن و فقط «ترفیع» بنویس. این کار به اجازهٔ افزودن مدیر نیاز دارد.\n\nبرای خرید چه بفرستم؟\nبه سازنده بگو برای چند گروه و چه مدتی ربات می‌خواهی تا شرایط همان سفارش را بپرسی.",
    },
    "en": {
        "trial": "Ask the creator whether a trial is available for your group. Once arranged, add the bot to a test group and grant the necessary admin rights. After activation, send «کاربرد» as a group admin. Reply to a test message with «پین» to see pinning in action.",
        "why": "Pin a useful message or remove a distracting one directly from the conversation. Link controls help limit ads, and daily activity shows who is taking part. Ask the creator which tools suit your group before buying.",
        "history": "Khan grew around a simple idea: let admins manage their groups in Persian, right inside the conversation. Member roles, profile cards and activity reports serve the admins. Whispers and riddles give the group more ways to interact.",
        "features": "🛡 Link and sticker controls, muting and bans\n👑 Member roles, message pinning and deletion\n📊 Profile cards, nicknames and activity reports\n🤫 Whispers with read and reply buttons\n🎲 Riddles, answer checks and next questions\n🖼 Photo and sticker conversion by reply",
        "guide": "Send «کاربرد» as an admin in an active group to open the command guide. To promote someone, reply to their message with «ترفیع». You need permission to add admins. For pricing, tell the creator how many groups you manage and how long you need access.",
    },
}


def home_rows(store, lang="fa"):
    labels = LABELS[lang]

    def button(key):
        url = SELLER if key == "buy" else None
        if key in ("channel", "support"):
            url = store.get(None, "start." + key)
        if url:
            return {"text": labels[key], "url": url}
        dest = ("en:home" if lang == "fa" else "fa:home") if key == "lang" else f"{lang}:{key}"
        return {"text": labels[key], "data": "start:" + dest}

    return [[button(key) for key in row] for row in (
        ("buy",), ("trial",), ("why",), ("history", "features"), ("channel", "support"), ("guide",), ("lang",)
    )]


def save_link(store, actor, text):
    command, _, value = text.strip().rpartition(" ")
    if text.strip() in LINK_COMMANDS:
        command, value = text.strip(), ""
    if command.strip() not in LINK_COMMANDS:
        return None
    match = re.fullmatch(r"(?:@([A-Za-z][A-Za-z0-9_]{3,31})|https://t\.me/([A-Za-z][A-Za-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+))/?", value)
    if not match:
        return "پس از دستور، یوزرنیم با @ یا لینک کامل تلگرام را بفرست."
    key = LINK_COMMANDS[command.strip()]
    url = "https://t.me/" + (match[1] or match[2])
    store.apply_settings(GLOBAL, {"start." + key: url}, actor, command)
    return f"✅ لینک {LABELS['fa'][key]} ذخیره شد. برای دیدنش /start را بزن."
