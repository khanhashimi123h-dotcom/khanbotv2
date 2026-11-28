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
    async def load_default_emoji_pack(application):
        from .premium_pack import build_ids, save_pack
        import os
        name = os.getenv("KHAN_PREMIUM_PACK", "Easy_Theme").strip()
        from .premium_emoji import register_emoji_pack
        for candidate in dict.fromkeys([name, "RestrictedEmoji", "AnimatedIconsEmoji", "BasicinterfaceEmoji", "tgciosicons", "tgandroidicons", "PremiumIcons", "Premium_Icon", "OneUI_Icons", "TopicIcons", "SparklesEmoji", "CrownMojis", "RGBHearts", "ColorReactions"]):
            if not candidate:
                continue
            try:
                register_emoji_pack(await application.bot.get_sticker_set(candidate))
            except Exception as exc:
                logging.getLogger("khan_bot").warning("Emoji mapping unavailable: %s (%s)", candidate, type(exc).__name__)
        if not name:
            return
        try:
            pack = await application.bot.get_sticker_set(name)
            save_pack(store.db, name, build_ids(pack))
            logging.getLogger("khan_bot").info("Custom emoji pack loaded: %s", name)
        except Exception as exc:
            logging.getLogger("khan_bot").warning("Custom emoji pack unavailable: %s", type(exc).__name__)

    app = (
        Application.builder().token(cfg.token).post_init(load_default_emoji_pack)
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
