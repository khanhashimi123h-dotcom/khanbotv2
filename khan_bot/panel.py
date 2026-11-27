"""پنل خصوصی صاحب ربات؛ مستقل از کتابخانهٔ تلگرام و قابل آزمایش."""
from __future__ import annotations

import logging
from typing import Optional

from .engine import Engine
from .gateway import Gateway
from .panel_admin import AdminMixin
from .panel_base import B, PanelError, PCtx, Reply
from .panel_msgs import MsgMixin
from .panel_rules import RulesMixin
from .store import Actor

log = logging.getLogger("khan_bot.panel")


class Panel(MsgMixin, RulesMixin, AdminMixin):
    def __init__(self, engine: Engine, gw: Gateway):
        self.engine, self.store, self.auth, self.gw = engine, engine.store, engine.auth, gw

    async def callback(self, user: Actor, data: str) -> Reply:
        # دسترسی در هر بار فشردن هر دکمه دوباره بررسی می‌شود
        level = self.auth.panel_level(user.id)
        if not level:
            return Reply(alert="شما به این پنل دسترسی ندارید.")
        parts = data.split(":")
        fn = getattr(self, "c_" + parts[1], None) if len(parts) > 1 and parts[0] == "p" else None
        if fn is None:
            return Reply(alert="این دکمه دیگر معتبر نیست؛ /panel را بفرستید.")
        ctx = PCtx(user, self.store.get_state(user.id), level)
        try:
            reply = await fn(ctx, *parts[2:])
        except PanelError as e:
            reply = Reply(alert=str(e))
        except (KeyError, IndexError, ValueError, TypeError):
            log.exception("خطا در پنل: %s", data)
            reply = Reply(alert="این صفحه منقضی شده است؛ /panel را بفرستید.")
        self.store.set_state(user.id, ctx.st)
        return reply

    async def text_input(self, user: Actor, text: Optional[str], photo: Optional[str] = None,
                         fwd_id: Optional[int] = None) -> Optional[Reply]:
        """اگر پنل منتظر ورودی از این کاربر باشد، پاسخ می‌دهد؛ وگرنه None."""
        level = self.auth.panel_level(user.id)
        if not level:
            return None
        st = self.store.get_state(user.id)
        waiting = st.get("await")
        if not waiting:
            return None
        fn = getattr(self, "i_" + waiting, None)
        if fn is None:
            st.pop("await", None)
            self.store.set_state(user.id, st)
            return None
        ctx = PCtx(user, st, level)
        try:
            reply = await fn(ctx, text, photo, fwd_id)
        except PanelError as e:
            reply = Reply(str(e))
        except (KeyError, IndexError, ValueError, TypeError):
            log.exception("خطا در ورودی پنل: %s", waiting)
            ctx.st.pop("await", None)
            reply = Reply("این مرحله منقضی شده است؛ /panel را بفرستید.")
        self.store.set_state(user.id, ctx.st)
        return reply

    async def cancel(self, user: Actor) -> Reply:
        self.store.set_state(user.id, {})
        return Reply("لغو شد. هیچ تغییر نیمه‌کاره‌ای ذخیره نشد. برای باز کردن پنل /panel را بفرستید.")
