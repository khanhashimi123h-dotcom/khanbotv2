"""ابزارهای متن فارسی: یکسان‌سازی، متغیرها و زمان."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_TR = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "\u200c": " ",
})
_DROP = re.compile("[\u064b-\u065f\u0670\u0640\u200e\u200f\u202a-\u202e\ufeff]")
_SPACES = re.compile(r"\s+")


def norm(s):
    """یکسان‌سازی متن برای مقایسه: ی/ي، ک/ك، ارقام، اعراب، نیم‌فاصله، حروف بزرگ."""
    if not s:
        return ""
    s = _DROP.sub("", s).translate(_TR).lower()
    return _SPACES.sub(" ", s).strip()


VAR_RE = re.compile(r"\{([^{}\s]{1,30})\}")


def render(template, values):
    return VAR_RE.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), template or "")


def used_vars(template):
    return set(VAR_RE.findall(template or ""))


VAR_HELP = {
    "نام": "نام کوچک کاربر",
    "نام_کاربری": "@نام‌کاربری (یا نام اگر نداشت)",
    "آیدی": "آیدی عددی کاربر",
    "گروه": "نام گروه",
    "ربات": "نام ربات",
    "تعداد_اخطار": "شمار اخطارهای کاربر",
    "حد_اخطار": "حداکثر اخطار مجاز",
}
MESSAGE_VARS = {
    "start": ["نام", "نام_کاربری", "آیدی", "ربات"],
    "welcome": ["نام", "نام_کاربری", "آیدی", "گروه", "ربات"],
    "help": ["نام", "گروه", "ربات"],
    "rules": ["نام", "گروه", "ربات"],
    "warn": ["نام", "نام_کاربری", "گروه", "تعداد_اخطار", "حد_اخطار"],
}
DEFAULT_VARS = ["نام", "نام_کاربری", "آیدی", "گروه", "ربات"]
SAMPLE_VALUES = {
    "نام": "علی", "نام_کاربری": "@ali", "آیدی": "123456789", "گروه": "گروه نمونه",
    "ربات": "KHAN BOT", "تعداد_اخطار": "1", "حد_اخطار": "3",
}


def vars_for(key):
    return MESSAGE_VARS.get(key, DEFAULT_VARS)


def vars_hint(names):
    return "  ".join("{" + n + "}" for n in names)


URL_RE = re.compile(
    r"(?:https?://|www\.|t\.me/|tg://)\S+|\b[\w-]+\.(?:com|ir|org|net|af|me|io|info|xyz|ru|co)\b(?:/\S*)?",
    re.IGNORECASE,
)


def has_link(text):
    return bool(text and URL_RE.search(text))


def clip(s, n=80):
    s = (s or "").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def fmt_time(ts, offset_minutes=270):
    if not ts:
        return "-"
    tz = timezone(timedelta(minutes=offset_minutes))
    return datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d %H:%M")


def safe_url(u):
    u = (u or "").strip()
    if re.match(r"^(https?://|tg://)\S+$", u, re.IGNORECASE):
        return u
    if re.match(r"^t\.me/\S+$", u, re.IGNORECASE):
        return "https://" + u
    if re.match(r"^www\.\S+$", u, re.IGNORECASE):
        return "https://" + u
    return None
