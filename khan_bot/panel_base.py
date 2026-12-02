"""پایه‌های مشترک پنل: پاسخ، دکمه، وضعیت گفتگو."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .store import Actor


class PanelError(Exception):
    """پیامی که فقط به‌صورت اعلان کوچک به کاربر نشان داده می‌شود."""


@dataclass
class Out:
    text: str
    photo: Optional[str] = None
    kb: Optional[list] = None


@dataclass
class Reply:
    text: str = ""
    kb: list = field(default_factory=list)
    alert: Optional[str] = None
    outs: list = field(default_factory=list)
    delete_message: bool = False


@dataclass
class PCtx:
    user: Actor
    st: dict
    level: str     # owner | manager


def B(text: str, data: str, *, style: str | None = None) -> dict:
    button = {"text": text, "data": data}
    if style:
        button["style"] = style
    return button


def U(text: str, url: str) -> dict:
    return {"text": text, "url": url}


def paginate(items: list, page: int, per: int = 6):
    pages = max(1, -(-len(items) // per))
    page = max(0, min(page, pages - 1))
    return items[page * per:(page + 1) * per], page, pages


def nav_row(prefix: str, page: int, pages: int) -> list:
    row = []
    if page > 0:
        row.append(B("◀️ قبلی", f"{prefix}:{page - 1}"))
    if page < pages - 1:
        row.append(B("بعدی ▶️", f"{prefix}:{page + 1}"))
    return [row] if row else []


def to_int(s, default=None):
    try:
        return int(str(s).strip())
    except (ValueError, TypeError):
        return default
