"""More than eleven thousand distinct Persian group bios, with persistent no-repeat order.

A group gets a one-time random permutation of the full combinatorial set.
The same bio is never offered twice in that group, even after restarts, until the
full set is exhausted. This is deterministic across bot restarts, not AI-generated.
"""
from __future__ import annotations

from math import gcd
from secrets import randbelow

# Three complete, separately unique components, composed as a 3-line mini bio.
OPENINGS = (
    "🌙 در سکوت شب‌ها،", "🌤 در روشنایی صبح،", "🌊 کنار موج‌های زندگی،",
    "🍂 در فصل تغییر،", "🌿 در مسیر رشد،", "✨ میان رؤیاهای آرام،",
    "☁️ زیر آسمان بی‌انتها،", "🕊 در جست‌وجوی آرامش،", "🌱 با یک شروع تازه،",
    "🌷 میان لحظه‌های ساده،", "🌻 در هوای امید،", "🎨 پشت رنگ‌های زندگی،",
    "🧭 سر دوراهی‌های دنیا،", "📖 میان صفحه‌های قصه‌ام،", "🌟 با نوری کوچک در دل،",
    "🍃 همراه بادهای تازه،", "🪴 با ریشه‌هایی از امید،", "🌄 در آغاز یک روز نو،",
    "🫧 دور از هیاهوی دنیا،", "🏔 در بلندای آرزوها،", "💫 زیر باران ستاره‌ها،",
    "🌸 میان عطر خاطره‌ها،", "☀️ در مسیر آفتاب،", "🎐 با صدای آرام زمان،",
)
MIDDLES = (
    "من هنوز به فردا باور دارم", "قدم‌های کوچک را جدی می‌گیرم",
    "آرام می‌روم و عمیق می‌بینم", "زیبایی را در سادگی پیدا می‌کنم",
    "از هر روز چیز تازه‌ای یاد می‌گیرم", "به مهربانی بیشتر از سروصدا اعتقاد دارم",
    "قصه خودم را با حوصله می‌نویسم", "با امید از پیچ‌وخم‌ها می‌گذرم",
    "به جای شتاب، راه خودم را انتخاب می‌کنم", "خاطره‌های خوب را نگه می‌دارم",
    "از تجربه‌هایم یک چراغ می‌سازم", "دلم هنوز برای رؤیاها جا دارد",
    "لبخندهای کوچک را فراموش نمی‌کنم", "با خودم صادق می‌مانم",
    "هر بار دوباره از نو شروع می‌کنم", "به روزهای بهتر فکر می‌کنم",
    "از آرامش خودم مراقبت می‌کنم", "دنبال معنا در لحظه‌های معمولی‌ام",
    "آدمِ ساختن خاطره‌های خوبم", "به مسیر خودم احترام می‌گذارم",
    "از دنیا بیشتر یاد می‌گیرم تا قضاوت کنم", "به توانِ تغییر ایمان دارم",
    "برای رشد خودم وقت می‌گذارم", "همیشه جایی برای یک فکر تازه دارم",
    "به زیباییِ دوستی باور دارم",
)
ENDINGS = (
    "فصل‌های خوب هنوز در راه‌اند. 🌱", "آرامش، انتخاب هر روز من است. 🕊",
    "همیشه می‌شود دوباره آغاز کرد. 🌤", "هر قدم کوچک، ارزش خودش را دارد. 👣",
    "قصه هنوز ادامه دارد. 📖", "راه خودم را پیدا می‌کنم. 🧭",
    "همین لحظه هم می‌تواند زیبا باشد. 🌷", "به فردا سلام می‌کنم. ☀️",
    "دلِ روشن، راه را پیدا می‌کند. ✨", "امید را ساده از دست نمی‌دهم. 🌟",
    "خوبی در جزئیات پنهان است. 🍃", "از امروز یک خاطره می‌سازم. 🎞",
    "برای رؤیاهایم جا باز می‌کنم. 💫", "هر روز فرصتی دیگر است. 🌄",
    "بیشتر می‌فهمم، کمتر عجله می‌کنم. 🌙", "به مسیرم ادامه می‌دهم. 🛤",
    "آرام ولی پیوسته پیش می‌روم. 🌿", "به چیزهای ساده لبخند می‌زنم. 🌻",
    "دنیای من پر از احتمال‌های تازه است. 🎨", "نقطه پایان را خودم انتخاب می‌کنم. 🪄",
)
TOTAL_BIOS = len(OPENINGS) * len(MIDDLES) * len(ENDINGS)


def render_bio(index: int) -> str:
    if not 0 <= index < TOTAL_BIOS:
        raise ValueError("bio index out of range")
    msize = len(MIDDLES) * len(ENDINGS)
    a, rest = divmod(index, msize)
    b, c = divmod(rest, len(ENDINGS))
    return f"{OPENINGS[a]}\n{MIDDLES[b]}؛\n{ENDINGS[c]}"


def next_bio(db, chat_id: int) -> tuple[str | None, int]:
    """Return the next unique bio for this chat; never repeat within the set.

    Requires db migration V8. SQLite transaction protects the cursor on a
    single running bot instance.
    """
    with db.tx():
        row = db.one(
            "SELECT position,offset,step FROM group_bio_progress WHERE chat_id=?",
            (chat_id,),
        )
        if row is None:
            offset = randbelow(TOTAL_BIOS)
            step = randbelow(TOTAL_BIOS - 1) + 1
            while gcd(step, TOTAL_BIOS) != 1:
                step = randbelow(TOTAL_BIOS - 1) + 1
            position = 0
            db.execute(
                "INSERT INTO group_bio_progress(chat_id,position,offset,step) VALUES(?,?,?,?)",
                (chat_id, position, offset, step),
            )
        else:
            position, offset, step = row["position"], row["offset"], row["step"]
        if position >= TOTAL_BIOS:
            return None, TOTAL_BIOS
        index = (offset + step * position) % TOTAL_BIOS
        db.execute("UPDATE group_bio_progress SET position=? WHERE chat_id=?", (position + 1, chat_id))
    return render_bio(index), TOTAL_BIOS - position - 1
