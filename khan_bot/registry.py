"""ثبت‌کنندهٔ ماژولار رویدادها، شرط‌ها، عمل‌ها و قابلیت‌ها.

هر ماژول تازه فقط باید از REG استفاده کند؛ گزینه‌هایش خودکار در پنل ظاهر می‌شوند.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .text import norm

ROLE_OWNER, ROLE_MANAGER, ROLE_GROUP_OWNER, ROLE_GROUP_ADMIN, ROLE_MEMBER = (
    "owner", "manager", "group_owner", "group_admin", "member")
ROLE_LABELS = {
    ROLE_MEMBER: "عضو عادی",
    ROLE_GROUP_ADMIN: "ادمین گروه",
    ROLE_GROUP_OWNER: "مالک گروه",
    ROLE_MANAGER: "مدیر ربات",
    ROLE_OWNER: "صاحب ربات",
}
STAFF_ROLES = {ROLE_OWNER, ROLE_MANAGER, ROLE_GROUP_OWNER, ROLE_GROUP_ADMIN}

PERM_LABELS = {"delete": "حذف پیام‌ها", "restrict": "محدودکردن اعضا"}
PERM_NEED_TEXT = {
    "delete": "برای پاک‌کردن پیام، ربات باید در این گروه «ادمین» باشد و دسترسی «حذف پیام‌ها» داشته باشد.",
    "restrict": "برای محدودکردن عضو، ربات باید در این گروه «ادمین» باشد و دسترسی «محدودکردن اعضا» داشته باشد.",
}

RESERVED_COMMANDS = {"start", "panel", "help", "rules", "warn", "setrules", "setwelcome",
                     "group_settings", "cancel", "id", "ban", "unban", "lock", "unlock",
                     "antispam", "antilink", "promote", "owner", "mute", "unmute", "joke", "poem", "truth", "dare", "riddle",
                     "quiz", "answer", "stats", "top", "ai", "advanced", "badsticker", "goodsticker"}


@dataclass
class Field:
    name: str
    label: str
    kind: str = "text"      # text | int | choice | bool | roles | message | group | photo
    choices: Optional[list] = None   # [(value, label)]
    required: bool = True
    default: Any = None
    min: Optional[int] = None
    max: Optional[int] = None
    help: str = ""


@dataclass
class Component:
    key: str
    label: str
    fields: list
    func: Callable
    describe: Callable = None
    validate: Optional[Callable] = None
    needs: Optional[Callable] = None     # params -> ['delete', ...]
    where: tuple = ("private", "group")  # فقط برای رویدادها


@dataclass
class SettingDef:
    key: str
    label: str
    default: int = 0
    min: int = 0
    max: int = 100
    step: int = 1


@dataclass
class Feature:
    key: str
    label: str
    description: str = ""
    default_enabled: bool = True
    default_admin_edit: bool = False
    settings: list = field(default_factory=list)
    needs: list = field(default_factory=list)   # دسترسی‌های لازم ربات


@dataclass
class ActionResult:
    ok: bool
    text: str
    planned: bool = False


@dataclass
class Event:
    type: str              # message | member_join | button
    chat_id: int
    chat_type: str         # private | group
    chat_title: str
    user_id: int
    first_name: str
    username: Optional[str] = None
    text: str = ""
    message_id: Optional[int] = None
    source: str = "telegram"   # telegram | button | sim
    has_link: bool = False
    role: Optional[str] = None

    @property
    def is_slash(self) -> bool:
        return self.text.strip().startswith("/")

    @property
    def command_text(self) -> str:
        t = self.text.strip()
        if t.startswith("/"):
            t = t[1:]
        t = re.sub(r"^(\S+?)@\w+", r"\1", t)
        return norm(t.replace("_", " "))


class Registry:
    def __init__(self):
        self.triggers: dict[str, Component] = {}
        self.conditions: dict[str, Component] = {}
        self.actions: dict[str, Component] = {}
        self.features: dict[str, Feature] = {}
        self.modules: list[str] = []

    def _add(self, store, key, label, fields, describe, validate=None, needs=None, where=("private", "group")):
        def deco(fn):
            store[key] = Component(key, label, list(fields or []), fn, describe or (lambda p: label),
                                   validate, needs, where)
            return fn
        return deco

    def trigger(self, key, label, fields=(), describe=None, validate=None, where=("private", "group")):
        return self._add(self.triggers, key, label, fields, describe, validate, None, where)

    def condition(self, key, label, fields=(), describe=None, validate=None):
        return self._add(self.conditions, key, label, fields, describe, validate)

    def action(self, key, label, fields=(), describe=None, validate=None, needs=None):
        return self._add(self.actions, key, label, fields, describe, validate, needs)

    def feature(self, feat: Feature):
        self.features[feat.key] = feat
        return feat

    def table(self, kind):
        return {"trigger": self.triggers, "condition": self.conditions, "action": self.actions}[kind]

    def validate(self, kind, key, params) -> Optional[str]:
        comp = self.table(kind).get(key)
        if comp is None:
            return "این بخش دیگر وجود ندارد (ماژول آن حذف شده است)."
        for f in comp.fields:
            v = params.get(f.name)
            empty = v is None or v == "" or v == []
            if empty:
                if f.required and f.kind != "bool":
                    return f"«{f.label}» را باید پر کنید."
                continue
            if f.kind == "int":
                if not isinstance(v, int) or isinstance(v, bool):
                    return f"«{f.label}» باید عدد باشد."
                if f.min is not None and v < f.min or f.max is not None and v > f.max:
                    return f"«{f.label}» باید بین {f.min} و {f.max} باشد."
            if f.kind == "choice" and f.choices and v not in [c[0] for c in f.choices]:
                return f"مقدار «{f.label}» معتبر نیست."
        if comp.validate:
            return comp.validate(params)
        return None

    def describe(self, kind, key, params) -> str:
        comp = self.table(kind).get(key)
        if not comp:
            return f"(بخش ناشناخته: {key})"
        try:
            return comp.describe(params)
        except Exception:
            return comp.label


REG = Registry()
