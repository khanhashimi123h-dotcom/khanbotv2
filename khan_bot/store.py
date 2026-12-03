"""لایهٔ ذخیره‌سازی: گروه‌ها، تنظیمات، پیام‌ها، قانون‌ها، نسخه‌ها و تاریخچه."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Optional

from .db import DB
from .registry import REG
from .text import fmt_time

MISSING = object()
RESET = "__reset__"
GLOBAL = "global"


@dataclass
class Actor:
    id: int
    name: str = ""


@dataclass
class Group:
    chat_id: int
    title: str
    active: bool
    present: bool
    access_status: str = "approved"
    access_until: Optional[int] = None
    access_notified: bool = False


@dataclass
class Manager:
    user_id: int
    name: str
    can_global: bool


@dataclass
class Msg:
    id: int
    key: str
    scope: str
    title: str
    text: str
    photo: Optional[str]
    buttons: list
    version: int
    updated_at: int


@dataclass
class Rule:
    id: int
    name: str
    enabled: bool
    priority: int
    target: str
    trigger: dict
    conditions: list
    actions: list
    stop_after: bool
    cooldown: int
    version: int

    def data(self) -> dict:
        return {"name": self.name, "enabled": self.enabled, "priority": self.priority, "target": self.target,
                "trigger": self.trigger, "conditions": self.conditions, "actions": self.actions,
                "stop_after": self.stop_after, "cooldown": self.cooldown}


PRIVATE_START_TEXT = """🌟 درود دوست من، {نام}!

🔰 من قطعا ربات مدیریت گروه شما خواهم بود چرا که تجربه یک مدیریت با صرف هزینه کم و پر سود را برای شما فراهم خواهم کرد !!!

📊 وجه تمایز من نسبت به دیگر ربات ها باعث میشود ، مدیریت گروه شما آسان ، بی وقفه و بدون دردسر شود !!!

🧑‍💻 برنامه نویسی بهینه و به روز

┈┅┅┃بهترین باش ، در کنار ما┃┅┅┈

🏆ضمانت در پردازش سریع داده ها
🏆ضمانت در سرعت پاسخ دهی
🏆ضمانت در مدیریت بی وقفه
🏆ضمانت در ارتقا و اپدیت دائمی

🏅پرچم دار در قفل های محتوایی
🏅پرچم دار در سامانه شناسایی تبلیغگر
🏅پرچم دار در قفل ضدخیانت ، ضد فیلتر
🏅پرچم دار در امکانات مدیریتی و کاربری
🏅پرچم دار در نمایش امار روزانه گروه

🛡 سرعت بیشتر در گروه های ۲۰۰ هزار نفرِ

┈┅━┃تجربه موفق تنها با یک خرید┃━┅┈

• صرفه جویی در زمان وظیفه ماست.

• رضایت در خرید هدف ماست.

• همین حالا اقدام به خرید کن."""


BUILTIN_MESSAGES = {
    "start": ("پیام /start (معرفی در گروه و خصوصی)",
              "سلام {نام} 👋\nمن {ربات} هستم؛ ربات محافظت و سرگرمی گروه! 🤖\n"
              "برای لطیفه و مسابقه و آمار از فرمان‌های گروه استفاده کنید.\n"
              "برای راهنما /advanced را در گروه بفرستید."),
    "welcome": ("پیام خوش‌آمد گروه", "سلام {نام} جان، به {گروه} خوش آمدی 👋"),
    "help": ("پیام راهنما",
             "راهنمای {ربات}:\n/advanced ← فرمان‌های مدیریتی و سرگرمی\n/rules ← قوانین گروه\n/group_settings ← پنل گروه\n/panel ← پنل خصوصی صاحب ربات"),
    "rules": ("پیام قوانین گروه", "هنوز قوانینی برای {گروه} ثبت نشده است. مدیر گروه می‌تواند با /setrules آن را بنویسد."),
    "warn": ("پیام اخطار", "⚠️ {نام} عزیز، شما یک اخطار گرفتید ({تعداد_اخطار} از {حد_اخطار})."),
}
BUILTIN_ORDER = ["start", "welcome", "help", "rules", "warn"]


def k_enabled(f): return f"f.{f}.enabled"
def k_admin(f): return f"f.{f}.admin_edit"
def k_setting(f, s): return f"s.{f}.{s}"


class Store:
    def __init__(self, db: DB, tz_offset: int = 270):
        self.db = db
        self.tz = tz_offset

    # ------------------------------------------------------------ ابزار
    @staticmethod
    def now() -> int:
        return int(time.time())

    def t(self, ts) -> str:
        return fmt_time(ts, self.tz)

    # ------------------------------------------------------------ گروه‌ها
    def is_bot_admin(self, chat_id, user_id):
        return self.db.one("SELECT 1 FROM group_bot_admins WHERE chat_id=? AND user_id=? AND (expires_at IS NULL OR expires_at>?)",
                           (chat_id, user_id, self.now())) is not None

    def add_bot_admin(self, chat_id, user_id, *, expires_at=None):
        self.db.execute(
            "INSERT INTO group_bot_admins(chat_id,user_id,expires_at) VALUES (?,?,?) "
            "ON CONFLICT(chat_id,user_id) DO UPDATE SET expires_at=excluded.expires_at "
            "WHERE group_bot_admins.expires_at IS NOT NULL",
            (chat_id, user_id, expires_at))


    def bind_command_message(self, chat_id, message_id, user_id):
        self.db.execute("INSERT INTO command_messages VALUES(?,?,?)", (chat_id, message_id, user_id))

    def owns_command_message(self, chat_id, message_id, user_id):
        return bool(self.db.one("SELECT 1 FROM command_messages WHERE chat_id=? AND message_id=? AND user_id=?",
                                (chat_id, message_id, user_id)))

    def _group(self, r) -> Group:
        status = r["access_status"]
        until = r["access_until"]
        access_ok = status == "approved" and (until is None or int(until) > self.now())
        return Group(r["chat_id"], r["title"], bool(r["active"]) and access_ok, bool(r["present"]),
                     status, int(until) if until is not None else None, bool(r["access_notified"]))

    def upsert_group(self, chat_id: int, title: str):
        with self.db.tx():
            r = self.db.one("SELECT title,present,access_status,access_until FROM groups WHERE chat_id=?", (chat_id,))
            if r:
                expired = r["access_until"] is not None and int(r["access_until"]) <= self.now()
                if not r["present"] and (r["access_status"] != "approved" or expired):
                    self.db.execute(
                        "UPDATE groups SET title=?,present=1,active=0,access_status='pending',"
                        "access_until=NULL,access_notified=0 WHERE chat_id=?", (title or "", chat_id))
                elif not r["present"] or r["title"] != (title or ""):
                    self.db.execute("UPDATE groups SET title=?,present=1 WHERE chat_id=?", (title or "", chat_id))
            else:
                self.db.execute(
                    "INSERT INTO groups(chat_id,title,active,present,added_at,access_status,access_notified) "
                    "VALUES(?,?,0,1,?,'pending',0)", (chat_id, title or "", self.now()))

    def set_present(self, chat_id: int, present: bool):
        self.db.execute("UPDATE groups SET present=? WHERE chat_id=?", (1 if present else 0, chat_id))

    def mark_access_notified(self, chat_id: int):
        self.db.execute("UPDATE groups SET access_notified=1 WHERE chat_id=? AND access_status='pending'", (chat_id,))

    def set_group_access(self, chat_id: int, status: str, actor: Actor, days: Optional[int] = None):
        if status not in ("approved", "denied", "pending"):
            raise ValueError("invalid group access status")
        until = self.now() + int(days) * 86400 if status == "approved" and days else None
        active = 1 if status == "approved" and until and until > self.now() else 0
        self.db.execute(
            "UPDATE groups SET access_status=?,access_until=?,active=?,access_notified=1 WHERE chat_id=?",
            (status, until, active, chat_id))
        label = f"برای {days} روز" if until else "لغو شد"
        self.log(actor, "دسترسی گروه‌ها", "تغییر دسترسی", str(chat_id),
                 f"دسترسی گروه «{self.group_title(chat_id)}» {label}؛ وضعیت {status}")

    def get_group(self, chat_id: int) -> Optional[Group]:
        r = self.db.one("SELECT * FROM groups WHERE chat_id=?", (chat_id,))
        return self._group(r) if r else None

    def list_groups(self, active_only=False) -> list:
        q = "SELECT * FROM groups WHERE present=1"
        args = ()
        if active_only:
            q += " AND active=1 AND access_status='approved' AND (access_until IS NULL OR access_until>?)"
            args = (self.now(),)
        q += " ORDER BY title, chat_id"
        return [self._group(r) for r in self.db.all(q, args)]

    def group_title(self, chat_id) -> str:
        g = self.get_group(int(chat_id))
        return (g.title or str(chat_id)) if g else str(chat_id)

    def set_group_active(self, chat_id: int, active: bool, actor: Actor):
        self.db.execute("UPDATE groups SET active=? WHERE chat_id=?", (1 if active else 0, chat_id))
        self.log(actor, "گروه‌ها", "تغییر وضعیت", str(chat_id),
                 f"گروه «{self.group_title(chat_id)}» {'فعال' if active else 'غیرفعال'} شد")

    # ------------------------------------------------------------ مدیران ربات
    def get_manager(self, uid: int) -> Optional[Manager]:
        r = self.db.one("SELECT * FROM managers WHERE user_id=?", (uid,))
        return Manager(r["user_id"], r["name"], bool(r["can_global"])) if r else None

    def list_managers(self) -> list:
        return [Manager(r["user_id"], r["name"], bool(r["can_global"]))
                for r in self.db.all("SELECT * FROM managers ORDER BY added_at")]

    def add_manager(self, uid: int, name: str, actor: Actor, can_global=False):
        self.db.execute("INSERT OR REPLACE INTO managers(user_id,name,can_global,added_by,added_at) VALUES(?,?,?,?,?)",
                        (uid, name, 1 if can_global else 0, actor.id, self.now()))
        self.log(actor, "مدیران", "افزودن", str(uid), f"مدیر ربات «{name or uid}» اضافه شد")

    def remove_manager(self, uid: int, actor: Actor):
        self.db.execute("DELETE FROM managers WHERE user_id=?", (uid,))
        self.log(actor, "مدیران", "حذف", str(uid), f"مدیر ربات {uid} حذف شد")

    def set_manager_global(self, uid: int, flag: bool, actor: Actor):
        self.db.execute("UPDATE managers SET can_global=? WHERE user_id=?", (1 if flag else 0, uid))
        self.log(actor, "مدیران", "دسترسی", str(uid),
                 f"دسترسی تغییرات سراسری برای {uid} {'داده' if flag else 'گرفته'} شد")

    # ------------------------------------------------------------ تنظیمات
    def raw(self, scope: str, key: str):
        r = self.db.one("SELECT value FROM settings WHERE scope=? AND key=?", (scope, key))
        return json.loads(r["value"]) if r else MISSING

    def resolve(self, chat_id: Optional[int], key: str, default=None):
        """مقدار مؤثر و منبع آن: group | global | default"""
        if chat_id is not None:
            v = self.raw(str(chat_id), key)
            if v is not MISSING:
                return v, "group"
        v = self.raw(GLOBAL, key)
        if v is not MISSING:
            return v, "global"
        return default, "default"

    def get(self, chat_id, key, default=None):
        return self.resolve(chat_id, key, default)[0]

    def apply_settings(self, scope: str, changes: dict, actor: Actor, summary: str):
        with self.db.tx():
            for key, val in changes.items():
                if val == RESET:
                    self.db.execute("DELETE FROM settings WHERE scope=? AND key=?", (scope, key))
                else:
                    self.db.execute("INSERT OR REPLACE INTO settings(scope,key,value,updated_at) VALUES(?,?,?,?)",
                                    (scope, key, json.dumps(val), self.now()))
            self.log(actor, "تنظیمات", "ذخیره", scope, summary)

    def feature_default(self, fkey: str, what: str):
        f = REG.features.get(fkey)
        if what == "enabled":
            return f.default_enabled if f else False
        return f.default_admin_edit if f else False

    def feature_enabled(self, chat_id, fkey: str) -> bool:
        return bool(self.get(chat_id, k_enabled(fkey), self.feature_default(fkey, "enabled")))

    def feature_admin_edit(self, chat_id, fkey: str) -> bool:
        return bool(self.get(chat_id, k_admin(fkey), self.feature_default(fkey, "admin")))

    def setting_value(self, chat_id, fkey: str, skey: str):
        f = REG.features.get(fkey)
        d = next((s.default for s in f.settings if s.key == skey), 0) if f else 0
        return self.get(chat_id, k_setting(fkey, skey), d)

    def affected_groups(self, key: str) -> tuple:
        """(گروه‌هایی که از تنظیم سراسری پیروی می‌کنند، گروه‌های دارای استثنا)"""
        follow = override = 0
        for g in self.list_groups(active_only=True):
            if self.raw(str(g.chat_id), key) is MISSING:
                follow += 1
            else:
                override += 1
        return follow, override

    # ------------------------------------------------------------ پیام‌ها
    def _msg(self, r) -> Msg:
        return Msg(r["id"], r["key"], r["scope"], r["title"], r["text"], r["photo"],
                   json.loads(r["buttons"]), r["version"], r["updated_at"])

    def seed_defaults(self):
        with self.db.tx():
            for key in BUILTIN_ORDER:
                if not self.db.one("SELECT 1 FROM messages WHERE key=? AND scope=?", (key, GLOBAL)):
                    title, text = BUILTIN_MESSAGES[key]
                    self.db.execute("INSERT INTO messages(key,scope,title,text,buttons,version,updated_at) "
                                    "VALUES(?,?,?,?,?,1,?)", (key, GLOBAL, title, text, "[]", self.now()))
                    self._snap("message", f"{GLOBAL}|{key}", 1, {"text": text, "photo": None, "buttons": []}, 0)

    def _snap(self, kind, ref, version, data, by):
        self.db.execute("INSERT INTO versions(kind,ref,version,data,ts,by_user) VALUES(?,?,?,?,?,?)",
                        (kind, ref, version, json.dumps(data, ensure_ascii=False), self.now(), by))

    def get_message(self, key: str, scope: str) -> Optional[Msg]:
        r = self.db.one("SELECT * FROM messages WHERE key=? AND scope=?", (key, scope))
        return self._msg(r) if r else None

    def get_message_by_id(self, mid: int) -> Optional[Msg]:
        r = self.db.one("SELECT * FROM messages WHERE id=?", (mid,))
        return self._msg(r) if r else None

    def resolve_message(self, key: str, chat_id: Optional[int]):
        if chat_id is not None and chat_id < 0:
            m = self.get_message(key, str(chat_id))
            if m:
                return m, "group"
        m = self.get_message(key, GLOBAL)
        return m, ("global" if m else "none")

    def message_title(self, key: str) -> str:
        m = self.get_message(key, GLOBAL)
        return m.title if m else key

    def list_message_keys(self) -> list:
        rows = self.db.all("SELECT key,title FROM messages WHERE scope=?", (GLOBAL,))
        d = {r["key"]: r["title"] for r in rows}
        out = [(k, d[k]) for k in BUILTIN_ORDER if k in d]
        custom = sorted((k, t) for k, t in d.items() if k not in BUILTIN_ORDER)
        custom.sort(key=lambda kt: int(re.sub(r"\D", "", kt[0]) or 0))
        return out + custom

    def override_scopes(self, key: str) -> list:
        return [int(r["scope"]) for r in self.db.all(
            "SELECT scope FROM messages WHERE key=? AND scope<>?", (key, GLOBAL))]

    def scope_label(self, scope: str) -> str:
        return "همهٔ گروه‌ها (سراسری)" if scope == GLOBAL else f"گروه «{self.group_title(scope)}»"

    def save_message(self, key, scope, text, photo, buttons, actor: Actor) -> Msg:
        with self.db.tx():
            cur = self.get_message(key, scope)
            title = cur.title if cur else self.message_title(key)
            ver = (cur.version + 1) if cur else 1
            bj = json.dumps(buttons, ensure_ascii=False)
            if cur:
                self.db.execute("UPDATE messages SET text=?,photo=?,buttons=?,version=?,updated_at=? WHERE id=?",
                                (text, photo, bj, ver, self.now(), cur.id))
            else:
                self.db.execute("INSERT INTO messages(key,scope,title,text,photo,buttons,version,updated_at) "
                                "VALUES(?,?,?,?,?,?,?,?)", (key, scope, title, text, photo, bj, ver, self.now()))
            self._snap("message", f"{scope}|{key}", ver, {"text": text, "photo": photo, "buttons": buttons}, actor.id)
            self.log(actor, "پیام‌ها", "ذخیره", scope,
                     f"پیام «{title}» برای {self.scope_label(scope)} ذخیره شد (نسخهٔ {ver})")
        return self.get_message(key, scope)

    def delete_override(self, key: str, scope: str, actor: Actor):
        if scope == GLOBAL:
            raise ValueError("پیام سراسری حذف نمی‌شود")
        with self.db.tx():
            self.db.execute("DELETE FROM messages WHERE key=? AND scope=?", (key, scope))
            self.log(actor, "پیام‌ها", "بازگشت به سراسری", scope,
                     f"پیام «{self.message_title(key)}» در {self.scope_label(scope)} به حالت سراسری برگشت")

    def create_custom_message(self, title: str, actor: Actor) -> Msg:
        with self.db.tx():
            nums = [int(k[1:]) for k, _ in self.list_message_keys() if re.fullmatch(r"c\d+", k)]
            key = f"c{max(nums, default=0) + 1}"
            self.db.execute("INSERT INTO messages(key,scope,title,text,buttons,version,updated_at) VALUES(?,?,?,?,?,1,?)",
                            (key, GLOBAL, title, "متن پیام را اینجا بنویسید", "[]", self.now()))
            self._snap("message", f"{GLOBAL}|{key}", 1, {"text": "متن پیام را اینجا بنویسید", "photo": None, "buttons": []}, actor.id)
            self.log(actor, "پیام‌ها", "ساخت", GLOBAL, f"پیام سفارشی «{title}» ساخته شد")
        return self.get_message(key, GLOBAL)

    def message_versions(self, key: str, scope: str, limit=8) -> list:
        rows = self.db.all("SELECT * FROM versions WHERE kind='message' AND ref=? ORDER BY version DESC LIMIT ?",
                           (f"{scope}|{key}", limit))
        return [{"version": r["version"], "ts": r["ts"], "by": r["by_user"], "data": json.loads(r["data"])} for r in rows]

    def restore_message(self, key, scope, version, actor: Actor) -> Optional[Msg]:
        r = self.db.one("SELECT data FROM versions WHERE kind='message' AND ref=? AND version=?",
                        (f"{scope}|{key}", version))
        if not r:
            return None
        d = json.loads(r["data"])
        return self.save_message(key, scope, d["text"], d.get("photo"), d.get("buttons", []), actor)

    # ------------------------------------------------------------ قانون‌ها
    def _rule(self, r) -> Rule:
        return Rule(r["id"], r["name"], bool(r["enabled"]), r["priority"], r["target"],
                    json.loads(r["trigger"]), json.loads(r["conditions"]), json.loads(r["actions"]),
                    bool(r["stop_after"]), r["cooldown"], r["version"])

    def list_rules(self) -> list:
        return [self._rule(r) for r in self.db.all("SELECT * FROM rules ORDER BY priority DESC, id ASC")]

    def get_rule(self, rid: int) -> Optional[Rule]:
        r = self.db.one("SELECT * FROM rules WHERE id=?", (rid,))
        return self._rule(r) if r else None

    def save_rule(self, d: dict, actor: Actor, rule_id: Optional[int] = None) -> Rule:
        j = lambda x: json.dumps(x, ensure_ascii=False)
        with self.db.tx():
            if rule_id:
                cur = self.get_rule(rule_id)
                ver = cur.version + 1
                self.db.execute(
                    "UPDATE rules SET name=?,enabled=?,priority=?,target=?,trigger=?,conditions=?,actions=?,"
                    "stop_after=?,cooldown=?,version=?,updated_at=? WHERE id=?",
                    (d["name"], int(d["enabled"]), d["priority"], d["target"], j(d["trigger"]), j(d["conditions"]),
                     j(d["actions"]), int(d["stop_after"]), d["cooldown"], ver, self.now(), rule_id))
                rid = rule_id
                what = "ویرایش"
            else:
                ver = 1
                cur_ = self.db.execute(
                    "INSERT INTO rules(name,enabled,priority,target,trigger,conditions,actions,stop_after,cooldown,version,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,1,?)",
                    (d["name"], int(d["enabled"]), d["priority"], d["target"], j(d["trigger"]), j(d["conditions"]),
                     j(d["actions"]), int(d["stop_after"]), d["cooldown"], self.now()))
                rid = cur_.lastrowid
                what = "ساخت"
            self._snap("rule", str(rid), ver, d, actor.id)
            self.log(actor, "قانون‌ها", what, d["target"], f"قانون «{d['name']}» {what} شد (نسخهٔ {ver})")
        return self.get_rule(rid)

    def set_rule_enabled(self, rid: int, flag: bool, actor: Actor):
        r = self.get_rule(rid)
        if r:
            d = r.data()
            d["enabled"] = flag
            self.save_rule(d, actor, rid)

    def copy_rule(self, rid: int, actor: Actor) -> Optional[Rule]:
        r = self.get_rule(rid)
        if not r:
            return None
        d = r.data()
        d["name"] = f"{r.name} (کپی)"
        d["enabled"] = False
        return self.save_rule(d, actor)

    def delete_rule(self, rid: int, actor: Actor):
        r = self.get_rule(rid)
        if r:
            with self.db.tx():
                self.db.execute("DELETE FROM rules WHERE id=?", (rid,))
                self.log(actor, "قانون‌ها", "حذف", r.target, f"قانون «{r.name}» حذف شد")

    def rule_versions(self, rid: int, limit=8) -> list:
        rows = self.db.all("SELECT * FROM versions WHERE kind='rule' AND ref=? ORDER BY version DESC LIMIT ?",
                           (str(rid), limit))
        return [{"version": r["version"], "ts": r["ts"], "by": r["by_user"], "data": json.loads(r["data"])} for r in rows]

    def restore_rule(self, rid: int, version: int, actor: Actor) -> Optional[Rule]:
        r = self.db.one("SELECT data FROM versions WHERE kind='rule' AND ref=? AND version=?", (str(rid), version))
        if not r or not self.get_rule(rid):
            return None
        return self.save_rule(json.loads(r["data"]), actor, rid)

    def target_label(self, target: str) -> str:
        if target == "private":
            return "چت خصوصی با ربات"
        if target == "all":
            return "همهٔ گروه‌های فعال"
        if target.startswith("g:"):
            return f"فقط گروه «{self.group_title(target[2:])}»"
        return "نامشخص"

    # ------------------------------------------------------------ تاریخچه
    def log(self, actor: Actor, area: str, action: str, scope, summary: str):
        self.db.execute("INSERT INTO audit(ts,user_id,user_name,area,action,scope,summary) VALUES(?,?,?,?,?,?,?)",
                        (self.now(), actor.id, actor.name, area, action, scope, summary))

    def list_audit(self, limit=8, offset=0) -> list:
        return self.db.all("SELECT * FROM audit ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))

    def count_audit(self) -> int:
        return self.db.one("SELECT COUNT(*) c FROM audit")["c"]

    # ------------------------------------------------------------ اخطار
    def add_warn(self, chat_id: int, user_id: int) -> int:
        with self.db.tx():
            r = self.db.one("SELECT count FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id))
            n = (r["count"] if r else 0) + 1
            self.db.execute("INSERT OR REPLACE INTO warns(chat_id,user_id,count,updated_at) VALUES(?,?,?,?)",
                            (chat_id, user_id, n, self.now()))
        return n

    def reset_warns(self, chat_id: int, user_id: int):
        self.db.execute("DELETE FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id))

    # ------------------------------------------------------------ وضعیت گفتگوی پنل
    def get_state(self, uid: int) -> dict:
        r = self.db.one("SELECT data FROM user_state WHERE user_id=?", (uid,))
        return json.loads(r["data"]) if r else {}

    def set_state(self, uid: int, data: dict):
        if not data:
            self.db.execute("DELETE FROM user_state WHERE user_id=?", (uid,))
        else:
            self.db.execute("INSERT OR REPLACE INTO user_state(user_id,data,updated_at) VALUES(?,?,?)",
                            (uid, json.dumps(data, ensure_ascii=False), self.now()))
