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
    ("در یک هفته چند روز است؟", ("7", "هفت", "7 روز", "هفت روز"), "۷ روز"),
    ("کدام حیوان به کشتی صحرا مشهور است؟", ("شتر",), "شتر"),
    ("بزرگ‌ترین اقیانوس جهان چیست؟", ("اقیانوس آرام", "آرام"), "اقیانوس آرام"),
    ("در مسابقهٔ دو، از نفر دوم پیش می‌زنی. حالا چندم هستی؟", ("دوم", "2", "نفر دوم"), "دوم"),
    ("از کابل ساعت ۹:۴۵ راه می‌افتی. سفر ۴۰ دقیقه طول می‌کشد. ساعت چند می‌رسی؟", ("10:25", "۱۰ و ۲۵ دقیقه", "ده و بیست و پنج دقیقه"), "۱۰:۲۵"),
    ("قیمت کتابچه ۸۰ افغانی است. با تخفیف ۲۵ درصد، چند افغانی می‌پردازی؟", ("60", "شصت", "60 افغانی"), "۶۰ افغانی"),
    ("از ۱ تا ۲۰، رقم ۱ چند بار نوشته می‌شود؟ عدد ۱۱ را با هر دو رقمش بشمار.", ("12", "دوازده", "12 بار"), "۱۲ بار"),
    ("کدام عدد جایش خالی است؟ ۱، ۴، ۹، ۱۶، …، ۳۶", ("25", "بیست و پنج"), "۲۵"),
    ("یک پدر و پسر روی‌هم ۴۰ سال دارند. پدر ۳۰ سال بزرگ‌تر است. پسر چند سال دارد؟", ("5", "پنج", "5 سال"), "۵ سال"),
    ("در یک اتاق ۵ نفر با هم دست می‌دهند. اگر هر دو نفر فقط یک بار دست بدهند، چند دست‌دادن می‌شود؟", ("10", "ده", "10 بار"), "۱۰"),
    ("اگر دیروز پنجشنبه بود، پس‌فردا چه روزی است؟", ("یکشنبه", "یک شنبه"), "یکشنبه"),
    ("دو سکهٔ سالم را هم‌زمان می‌اندازی. چند درصد احتمال دارد هر دو شیر بیایند؟", ("25", "25 درصد", "25٪", "یک چهارم"), "۲۵ درصد"),
    ("در واژهٔ «افغانستان» کدام حرف سه بار آمده است؟", ("ا", "الف"), "الف"),
    ("کدام ولایت افغانستان با بند امیر و پیکره‌های تاریخی بودا شناخته می‌شود؟", ("بامیان", "ولایت بامیان"), "بامیان"),
    ("روی نقشه، شمال بالاست. اگر رو به جنوب ایستاده باشی، شرق در کدام دستت است؟", ("چپ", "دست چپ", "سمت چپ"), "دست چپ"),
    ("نور آفتاب حدود هشت دقیقه تا زمین راه دارد. اگر آفتاب همین حالا خاموش شود، تغییر را تقریباً چند دقیقه بعد می‌بینیم؟", ("8", "هشت", "8 دقیقه", "هشت دقیقه"), "۸ دقیقه"),
    ("کدام گاز برای گیاه مادهٔ خام فتوسنتز است و از هوا وارد برگ می‌شود؟", ("دی اکسید کربن", "کاربن دای اکساید", "کاربن دای اکسید", "co2", "co₂"), "کاربن دای‌اکساید"),
    ("در شطرنج، کدام مهره با حرکت L شکل از روی مهره‌های دیگر می‌پرد؟", ("اسب", "اسپ"), "اسب"),
    ("یک مکعب را از بیرون رنگ می‌کنی و به ۲۷ مکعب مساوی می‌بری. چند مکعب کوچک هیچ روی رنگی ندارد؟", ("1", "یک", "یکی"), "۱"),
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

    def choose_question(self, chat_id, kind):
        cutoff = int(time.time()) - 48 * 3600
        rows = self.store.db.all(
            "SELECT question FROM game_question_history WHERE chat_id=? AND shown_at>?", (chat_id, cutoff))
        seen = {row["question"] for row in rows}
        bank = RIDDLES if kind == "riddle" else QUESTIONS
        available = [entry for entry in bank if entry[0] not in seen]
        return random.choice(available) if available else None

    def record_question(self, chat_id, user_id, kind, entry, message_id, callback):
        question, answers, display = entry
        now = int(time.time())
        db = self.store.db
        with db.tx():
            db.execute("DELETE FROM game_question_history WHERE shown_at<=?", (now - 48 * 3600,))
            db.execute("INSERT OR REPLACE INTO game_question_history VALUES(?,?,?)", (chat_id, question, now))
            db.execute("INSERT OR REPLACE INTO game_question_button VALUES(?,?,?)", (chat_id, message_id, callback))
        self.open_questions[chat_id, user_id] = (tuple(norm(a) for a in answers), display, time.monotonic() + 300)
        if kind == "riddle":
            self.riddle_messages[chat_id, user_id] = message_id
        else:
            self.riddle_messages.pop((chat_id, user_id), None)

    def answer(self, chat_id: int, user_id: int, name: str, raw: str) -> str:
        task = self.open_questions.get((chat_id, user_id))
        if not task:
            return "در حال حاضر مسابقه یا چیستانی فعال نیست. /quiz یا /riddle را بزن."
        accepted, display, deadline = task
        if time.monotonic() > deadline:
            del self.open_questions[chat_id, user_id]
            self.riddle_messages.pop((chat_id, user_id), None)
            return f"⌛ وقت تمام شد! پاسخ درست: {display}"
        if norm(raw) not in accepted:
            if (chat_id, user_id) in self.riddle_messages:
                del self.open_questions[chat_id, user_id]
                del self.riddle_messages[chat_id, user_id]
                return f"❌ جوابت اشتباه است. جواب درست «{display}» است."
            return "❌ هنوز درست نیست؛ دوباره تلاش کن!"
        del self.open_questions[chat_id, user_id]
        self.riddle_messages.pop((chat_id, user_id), None)
        self.store.db.execute(
            "INSERT INTO fun_points(chat_id,user_id,name,points) VALUES(?,?,?,1) "
            "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name,points=fun_points.points+1",
            (chat_id, user_id, name[:80]),
        )
        return f"✅ آفرین {name[:40]}! پاسخ درست «{display}» بود. یک امتیاز گرفتی."


def _activity_day(store, timestamp=None):
    zone = timezone(timedelta(minutes=store.tz))
    instant = datetime.fromtimestamp(timestamp, timezone.utc) if timestamp is not None else datetime.now(timezone.utc)
    return instant.astimezone(zone).date().isoformat(), int(instant.timestamp())


def message_kinds(message) -> tuple[str, ...]:
    """کلاس‌بندی پیام؛ متن پیام در دیتابیس ذخیره نمی‌شود."""
    kinds = []
    if getattr(message, "text", None):
        kinds.append("text")
    if getattr(message, "photo", None):
        kinds.append("photo")
    if getattr(message, "sticker", None):
        kinds.append("sticker")
    if getattr(message, "video", None):
        kinds.append("video")
    if getattr(message, "audio", None):
        kinds.append("music")
    if getattr(message, "voice", None):
        kinds.append("voice")
    if getattr(message, "animation", None):
        kinds.append("gif")
    if getattr(message, "video_note", None):
        kinds.append("selfie")
    if getattr(message, "document", None):
        kinds.append("file")
    if getattr(message, "contact", None):
        kinds.append("contact")
    if getattr(message, "location", None) or getattr(message, "venue", None):
        kinds.append("location")
    if getattr(message, "forward_origin", None):
        kinds.append("forward")
    if not kinds:
        kinds.append("other")
    return tuple(kinds)


def record_activity(store, chat_id: int, user_id: int, name: str, username: str = "", *,
                    timestamp=None, kinds: tuple[str, ...] = ()):
    """فقط شمارش فعالیت؛ متن و شناسهٔ پیام ذخیره نمی‌شود."""
    day, now = _activity_day(store, timestamp)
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
        for kind in set(kinds):
            store.db.execute(
                "INSERT INTO group_activity_daily(chat_id,user_id,day,kind,count) VALUES(?,?,?,?,1) "
                "ON CONFLICT(chat_id,user_id,day,kind) DO UPDATE SET count=group_activity_daily.count+1",
                (chat_id, user_id, day, kind),
            )


def record_group_event(store, chat_id: int, user_id: int, kind: str, *,
                       name: str = "", username: str = "", timestamp=None):
    """ثبت آمار عضویت/ادد بدون نگهداری متن پیام سیستمی."""
    day, now = _activity_day(store, timestamp)
    with store.db.tx():
        if name:
            store.db.execute(
                "INSERT INTO member_profiles(chat_id,user_id,name,username,first_seen,last_seen) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET "
                "name=excluded.name,username=excluded.username,last_seen=MAX(member_profiles.last_seen,excluded.last_seen)",
                (chat_id, user_id, name[:80], (username or "")[:64], now, now),
            )
        store.db.execute(
            "INSERT INTO group_activity_daily(chat_id,user_id,day,kind,count) VALUES(?,?,?,?,1) "
            "ON CONFLICT(chat_id,user_id,day,kind) DO UPDATE SET count=group_activity_daily.count+1",
            (chat_id, user_id, day, kind),
        )


def group_activity_total(store, chat_id: int, kind: str) -> int:
    row = store.db.one(
        "SELECT COALESCE(SUM(count),0) AS total FROM group_activity_daily WHERE chat_id=? AND kind=?",
        (chat_id, kind),
    )
    return int(row["total"])


def group_activity_user_stats(store, chat_id: int, user_id: int, kind: str) -> tuple[int, int]:
    today, _ = _activity_day(store)
    row = store.db.one(
        "SELECT COALESCE(SUM(count),0) AS total, "
        "COALESCE(SUM(CASE WHEN day=? THEN count ELSE 0 END),0) AS today "
        "FROM group_activity_daily WHERE chat_id=? AND user_id=? AND kind=?",
        (today, chat_id, user_id, kind),
    )
    return int(row["today"]), int(row["total"])


def group_activity_kinds(store, chat_id: int) -> dict[str, int]:
    return {r["kind"]: int(r["total"]) for r in store.db.all(
        "SELECT kind, SUM(count) AS total FROM group_activity_daily "
        "WHERE chat_id=? GROUP BY kind", (chat_id,),
    )}


def activity_top_adds(store, chat_id: int, limit: int = 4):
    return store.db.all(
        "SELECT a.user_id, COALESCE(NULLIF(MAX(p.name),''),CAST(a.user_id AS TEXT)) AS name, "
        "SUM(a.count) AS count FROM group_activity_daily a "
        "LEFT JOIN member_profiles p ON p.chat_id=a.chat_id AND p.user_id=a.user_id "
        "WHERE a.chat_id=? AND a.kind='add' GROUP BY a.user_id "
        "ORDER BY count DESC,a.user_id LIMIT ?",
        (chat_id, max(1, min(4, int(limit)))),
    )


def activity_rank(store, chat_id: int, user_id: int):
    today, total, _ = activity_stats(store, chat_id, user_id)
    if total <= 0:
        return None
    row = store.db.one(
        "SELECT COUNT(*) AS ahead FROM ("
        "SELECT user_id,SUM(messages) AS total FROM activity_daily WHERE chat_id=? "
        "GROUP BY user_id HAVING total>?)",
        (chat_id, total),
    )
    return int(row["ahead"]) + 1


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
