"""امکانات قابل آزمایش گروه: ضد اسپم، فعالیت و بازی‌های سرگرمی.

هیچ متن پیام خامی در دیتابیس ذخیره نمی‌شود؛ تنها شمارش فعالیت/امتیاز است.
"""
from __future__ import annotations

import random
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from .text import norm


class SpamGuard:
    """محدودکنندهٔ پیام‌های سریع و تکراری با حافظهٔ کوتاه‌مدت."""

    def __init__(self):
        self.recent = defaultdict(deque)
        self.duplicates = defaultdict(deque)
        self.last_seen = {}
        self._ticks = 0

    def check(self, chat_id: int, user_id: int, text: str, *, now=None,
              limit=6, window=10, repeat_limit=3, repeat_window=30) -> str | None:
        now = time.monotonic() if now is None else now
        key = (chat_id, user_id)
        stamps = self.recent[key]
        while stamps and now - stamps[0] > window:
            stamps.popleft()
        stamps.append(now)
        repeated = self.duplicates[key]
        while repeated and now - repeated[0][0] > repeat_window:
            repeated.popleft()
        n = norm(text)
        if len(n) >= 5:
            repeated.append((now, n))
        self.last_seen[key] = now
        self._ticks += 1
        if self._ticks % 500 == 0:
            self._cleanup(now)
        if len(stamps) > limit:
            return "پیام‌های خیلی سریع"
        if len(n) >= 5 and sum(1 for _, prev in repeated if prev == n) >= repeat_limit:
            return "پیام‌های تکراری"
        return None

    def _cleanup(self, now):
        for key, last in list(self.last_seen.items()):
            if now - last > 120:
                self.last_seen.pop(key, None)
                self.recent.pop(key, None)
                self.duplicates.pop(key, None)


JOKES = [
    "😂 شاگرد گفت: استاد، امتحان چرا سخت بود؟ استاد گفت: تا جواب آسان نباشد!",
    "😄 کامپیوتر گفت: من حافظه‌ام عالی است، فقط یادم رفت کجا ذخیره کردم!",
    "🤣 شاگرد پرسید: چرا ساعت دیر می‌رسد؟ جواب دادند: چون همیشه وقت کم می‌آورد!",
    "😆 یکی گفت: من خیلی تیز هستم؛ حتی قبل از زنگ ساعت خوابم می‌برد!",
]
POEMS = [
    "🌸 در جمع رفیقان سخن تازه شکفت\nهر خنده چو گل در دل این خانه شکفت\nتا دوستی و مهر در این خانه بود\nصد قصهٔ خوش به هر بهانه شکفت",
    "✨ امشب که چراغ خنده روشن شده است\nدر جمع شما غصه فراموش شده است\nبا مهر و صفا کنار هم می‌مانیم\nاین محفل ما پر از ترانه شده است",
]
TRUTHS = [
    "🎭 حقیقت: کدام خاطرهٔ خنده‌دار مکتب را بیشتر به یاد داری؟",
    "🎭 حقیقت: اگر یک مهارت را یک‌شبه یاد بگیری، کدام را انتخاب می‌کنی؟",
    "🎭 حقیقت: بهترین لطیفه‌ای که شنیدی چه بود؟",
]
DARES = [
    "🎲 جرئت: با سه ایموجی یک قصهٔ بامزه بساز!",
    "🎲 جرئت: برای یکی از اعضای گروه یک تعریف محترمانه و خلاقانه بنویس!",
    "🎲 جرئت: یک چیستان کوتاه از خودت بساز تا همه جواب بدهند!",
]
QUESTIONS = [
    ("پایتخت افغانستان کدام شهر است؟", ("کابل",), "کابل"),
    ("کدام سیاره به سیارهٔ سرخ معروف است؟", ("مریخ",), "مریخ"),
    ("در یک هفته چند روز است؟", ("7", "هفت"), "۷ روز"),
    ("کدام حیوان به کشتی صحرا مشهور است؟", ("شتر",), "شتر"),
    ("بزرگ‌ترین اقیانوس جهان چیست؟", ("اقیانوس آرام", "آرام"), "اقیانوس آرام"),
]
RIDDLES = [
    ("آن چیست که دندان دارد اما غذا نمی‌خورد؟", ("شانه",), "شانه"),
    ("آن چیست که هرچه از آن برداری بزرگ‌تر می‌شود؟", ("چاله", "گودال"), "چاله"),
    ("آن چیست که پا ندارد اما حرکت می‌کند و زمان را نشان می‌دهد؟", ("ساعت",), "ساعت"),
]


class GroupFun:
    """بازی‌های سادهٔ گروهی؛ سؤال فعال با راه‌اندازی مجدد پاک می‌شود."""

    def __init__(self, store):
        self.store = store
        self.open_questions = {}
        self.riddle_messages = {}

    def plain_fun(self, key: str) -> str:
        choices = {"joke": JOKES, "poem": POEMS, "truth": TRUTHS, "dare": DARES}
        return random.choice(choices[key])

    def start(self, chat_id: int, kind: str):
        question, answers, display = random.choice(RIDDLES if kind == "riddle" else QUESTIONS)
        self.open_questions[chat_id] = (tuple(norm(a) for a in answers), display, time.monotonic() + 300)
        if kind == "riddle":
            self.riddle_messages[chat_id] = None
            return f"🧩 چیستان: {question}\nروی همین پیام ریپلای کن و جوابت را بنویس، یا بنویس «جواب ...».\n⏱ فرصت: ۵ دقیقه"
        self.riddle_messages.pop(chat_id, None)
        prefix = "🏆 مسابقه"
        return f"{prefix}: {question}\nبرای جواب بنویس: جواب متن پاسخ\n⏱ فرصت: ۵ دقیقه"

    def answer(self, chat_id: int, user_id: int, name: str, raw: str) -> str:
        task = self.open_questions.get(chat_id)
        if not task:
            return "در حال حاضر مسابقه یا چیستانی فعال نیست. /quiz یا /riddle را بزن."
        accepted, display, deadline = task
        if time.monotonic() > deadline:
            del self.open_questions[chat_id]
            self.riddle_messages.pop(chat_id, None)
            return f"⌛ وقت تمام شد! پاسخ درست: {display}"
        if norm(raw) not in accepted:
            if chat_id in self.riddle_messages:
                del self.open_questions[chat_id]
                del self.riddle_messages[chat_id]
                return f"❌ جوابت اشتباه است. جواب درست «{display}» است."
            return "❌ هنوز درست نیست؛ دوباره تلاش کن!"
        del self.open_questions[chat_id]
        self.riddle_messages.pop(chat_id, None)
        self.store.db.execute(
            "INSERT INTO fun_points(chat_id,user_id,name,points) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,points=fun_points.points+1",
            (chat_id, user_id, name[:80]),
        )
        return f"✅ آفرین {name[:40]}! پاسخ درست «{display}» بود. یک امتیاز گرفتی."


def record_activity(store, chat_id: int, user_id: int, name: str, username: str = "", *, timestamp=None):
    """فقط شمارش پیام روزانه؛ متن و شناسهٔ پیام ذخیره نمی‌شود."""
    zone = timezone(timedelta(minutes=store.tz))
    instant = datetime.fromtimestamp(timestamp, timezone.utc) if timestamp is not None else datetime.now(timezone.utc)
    day = instant.astimezone(zone).date().isoformat()
    now = int(instant.timestamp())
    with store.db.tx():
        store.db.execute(
            "INSERT INTO member_profiles(chat_id,user_id,name,username,first_seen,last_seen) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET "
            "name=excluded.name,username=excluded.username,last_seen=MAX(member_profiles.last_seen,excluded.last_seen)",
            (chat_id, user_id, name[:80], (username or "")[:64], now, now),
        )
        store.db.execute(
        "INSERT INTO activity_daily(chat_id,user_id,day,name,messages) VALUES(?,?,?,?,1) "
        "ON CONFLICT(chat_id,user_id,day) DO UPDATE SET name=excluded.name,messages=activity_daily.messages+1",
        (chat_id, user_id, day, name[:80]),
        )


def activity_stats(store, chat_id: int, user_id: int):
    zone = timezone(timedelta(minutes=store.tz))
    day = datetime.now(zone).date().isoformat()
    r = store.db.one(
        "SELECT COALESCE(SUM(messages),0) AS total, "
        "COALESCE(SUM(CASE WHEN day=? THEN messages ELSE 0 END),0) AS today "
        "FROM activity_daily WHERE chat_id=? AND user_id=?",
        (day, chat_id, user_id),
    )
    p = store.db.one("SELECT points FROM fun_points WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    return int(r["today"]), int(r["total"]), int(p["points"]) if p else 0


def activity_top(store, chat_id: int):
    return store.db.all(
        "SELECT user_id,MAX(name) AS name,SUM(messages) AS count FROM activity_daily "
        "WHERE chat_id=? GROUP BY user_id ORDER BY count DESC,user_id LIMIT 10", (chat_id,),
    )


def activity_details(store, chat_id: int, user_id: int) -> dict:
    """خلاصه فقط از پیام‌هایی که ربات واقعاً در گروه دریافت کرده است."""
    zone = timezone(timedelta(minutes=store.tz))
    today = datetime.now(zone).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    week_start = (today - timedelta(days=6)).isoformat()
    month_start = (today - timedelta(days=29)).isoformat()
    r = store.db.one(
        "SELECT COALESCE(SUM(messages),0) total,"
        " COALESCE(SUM(CASE WHEN day=? THEN messages ELSE 0 END),0) today,"
        " COALESCE(SUM(CASE WHEN day=? THEN messages ELSE 0 END),0) yesterday,"
        " COALESCE(SUM(CASE WHEN day>=? THEN messages ELSE 0 END),0) week,"
        " COALESCE(SUM(CASE WHEN day>=? THEN messages ELSE 0 END),0) month,"
        " COUNT(*) active_days, MIN(day) first_day, MAX(day) last_day "
        "FROM activity_daily WHERE chat_id=? AND user_id=?",
        (today.isoformat(), yesterday, week_start, month_start, chat_id, user_id),
    )
    p = store.db.one(
        "SELECT name,username,first_seen,last_seen FROM member_profiles WHERE chat_id=? AND user_id=?",
        (chat_id, user_id),
    )
    fun = store.db.one("SELECT points FROM fun_points WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    d = {k: r[k] for k in ('total','today','yesterday','week','month','active_days','first_day','last_day')}
    d.update({"points": int(fun['points']) if fun else 0,
              "name": p['name'] if p else None,
              "username": p['username'] if p else None,
              "first_seen": p['first_seen'] if p else None,
              "last_seen": p['last_seen'] if p else None})
    return d
