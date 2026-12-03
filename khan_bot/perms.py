"""نقش‌ها و دسترسی‌ها. هر فرمان و هر دکمهٔ مدیریتی باید دوباره از اینجا بررسی شود."""
from __future__ import annotations

import time

from .gateway import Gateway, GatewayError
from .registry import (ROLE_GROUP_ADMIN, ROLE_GROUP_OWNER, ROLE_MANAGER, ROLE_MEMBER, ROLE_OWNER)
from .store import GLOBAL, Store


class Auth:
    def __init__(self, store: Store, gw: Gateway, owner_id: int, ttl: int = 60):
        self.store, self.gw, self.owner_id, self.ttl = store, gw, owner_id, ttl
        self._cache: dict = {}

    # --- پنل خصوصی (سراسری): فقط صاحب ربات و مدیران تعیین‌شده
    def is_owner(self, uid: int) -> bool:
        return uid == self.owner_id

    def panel_level(self, uid: int):
        if self.is_owner(uid):
            return "owner"
        if self.store.get_manager(uid):
            return "manager"
        return None

    def can_global(self, uid: int) -> bool:
        if self.is_owner(uid):
            return True
        m = self.store.get_manager(uid)
        return bool(m and m.can_global)

    def can_edit_scope(self, uid: int, scope: str) -> bool:
        if scope == GLOBAL:
            return self.can_global(uid)
        return self.panel_level(uid) is not None

    def can_edit_target(self, uid: int, target: str) -> bool:
        if target.startswith("g:"):
            return self.panel_level(uid) is not None
        return self.can_global(uid)   # private / all

    # --- نقش در یک چت
    async def role(self, chat_id: int, uid: int, fresh: bool = False) -> str:
        # گروه: صرفاً وضعیت واقعی تلگرام معتبر است. OWNER_ID و مدیران پنل
        # نباید بدون مدیر بودن در همان گروه بتوانند به اعضا فرمان بدهند.
        if chat_id > 0:
            if self.is_owner(uid):
                return ROLE_OWNER
            if self.store.get_manager(uid):
                return ROLE_MANAGER
            return ROLE_MEMBER
        key = (chat_id, uid)
        hit = self._cache.get(key)
        if hit and not fresh and time.time() - hit[0] < self.ttl:
            return hit[1]
        try:
            st = await self.gw.member_status(chat_id, uid)
        except GatewayError:
            return ROLE_MEMBER   # در شک، کمترین دسترسی
        role = ROLE_GROUP_OWNER if st == "creator" else ROLE_GROUP_ADMIN if st == "administrator" else ROLE_MEMBER
        self._cache[key] = (time.time(), role)
        return role

    async def is_group_staff(self, chat_id: int, uid: int) -> bool:
        """مدیر/مالک گروه (بررسی تازه، بدون حافظهٔ میانی)، یا صاحب/مدیر ربات."""
        return (chat_id < 0 and self.store.is_bot_admin(chat_id, uid)) or await self.can_edit_group_settings(chat_id, uid)

    async def can_edit_group_settings(self, chat_id: int, uid: int) -> bool:
        if self.is_owner(uid):
            return True
        if chat_id > 0:
            return bool(self.panel_level(uid))
        try:
            return (await self.gw.member_status(chat_id, uid)) in ("creator", "owner", "administrator")
        except GatewayError:
            return False  # fail-closed on network failure
