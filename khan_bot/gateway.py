"""رابط ارتباط با تلگرام (مستقل از کتابخانه) تا هسته بدون اینترنت قابل آزمایش باشد."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


class GatewayError(Exception):
    """خطایی که پیامش برای نمایش به صاحب ربات فارسی و روشن است."""


@dataclass
class BotPerms:
    is_admin: bool = False
    can_delete: bool = False
    can_restrict: bool = False


class Gateway:
    async def send_message(self, chat_id: int, text: str, *, photo: Optional[str] = None,
                           buttons: Optional[list] = None, reply_to: Optional[int] = None) -> int:
        raise NotImplementedError

    async def delete_message(self, chat_id: int, message_id: int) -> None:
        raise NotImplementedError

    async def restrict(self, chat_id: int, user_id: int, minutes: int) -> None:
        raise NotImplementedError

    async def bot_permissions(self, chat_id: int) -> BotPerms:
        raise NotImplementedError

    async def member_status(self, chat_id: int, user_id: int) -> str:
        """creator | administrator | member | restricted | left | kicked"""
        raise NotImplementedError


class DryGateway(Gateway):
    """برای آزمایش قانون: فقط می‌خواند؛ هر نوشتن واقعی ممنوع است."""

    def __init__(self, real: Gateway):
        self.real = real

    async def bot_permissions(self, chat_id):
        return await self.real.bot_permissions(chat_id)

    async def member_status(self, chat_id, user_id):
        return await self.real.member_status(chat_id, user_id)

    async def send_message(self, *a, **k):
        raise RuntimeError("آزمایشی: ارسال واقعی ممنوع است")

    async def delete_message(self, *a, **k):
        raise RuntimeError("آزمایشی: پاک‌کردن واقعی ممنوع است")

    async def restrict(self, *a, **k):
        raise RuntimeError("آزمایشی: محدودکردن واقعی ممنوع است")
