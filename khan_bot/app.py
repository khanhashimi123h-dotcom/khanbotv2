"""راه‌اندازی ربات."""
from __future__ import annotations

import logging
import asyncio

from . import BOT_NAME
from .config import load_config
from .db import DB
from .engine import Engine
from .group_panel import GroupPanel
from .panel import Panel
from .perms import Auth
from .plugins import load_plugins
from .store import Store


def main():
    from telegram import Update
    from telegram.ext import Application

    from . import builtins  # noqa: F401  (ثبت اجزای آماده)
    from .handlers import Handlers
    from .tg_gateway import TelegramGateway

    cfg = load_config()
    logging.basicConfig(level=getattr(logging, cfg.log_level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Avoid exposing bot tokens in HTTP request logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    load_plugins(cfg.plugins_dir)
    store = Store(DB(cfg.db_path), cfg.tz_offset_minutes)
    store.seed_defaults()
    app = (
        Application.builder().token(cfg.token)
        .connect_timeout(30.0).read_timeout(60.0)
        .write_timeout(30.0).pool_timeout(30.0)
        .get_updates_connect_timeout(30.0)
        .get_updates_read_timeout(60.0)
        .get_updates_write_timeout(30.0)
        .get_updates_pool_timeout(30.0)
        .build()
    )
    gw = TelegramGateway(app.bot)
    auth = Auth(store, gw, cfg.owner_id)
    engine = Engine(store, auth, gw)
    h = Handlers(store, auth, engine, Panel(engine, gw), GroupPanel(store, engine), gw)
    h.register(app)
    logging.getLogger("khan_bot").info("%s آماده است؛ در تلگرام /panel را بفرستید.", BOT_NAME)
    # Python 3.14: به جای تکیه بر ایجاد خودکار event loop، صریحاً آن را بساز.
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False, close_loop=False)
    finally:
        if not loop.is_closed():
            loop.close()
        asyncio.set_event_loop(None)
        store.db.close()
