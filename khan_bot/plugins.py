"""بارگذاری ماژول‌ها از پوشهٔ plugins. هر فایل .py که با _ شروع نشود یک ماژول است."""
from __future__ import annotations

import importlib.util
import logging
import os

from .registry import REG

log = logging.getLogger("khan_bot.plugins")


def load_plugins(directory: str) -> list:
    loaded = []
    if not os.path.isdir(directory):
        return loaded
    for fn in sorted(os.listdir(directory)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        path = os.path.join(directory, fn)
        name = f"khan_plugin_{fn[:-3]}"
        try:
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)   # ثبت‌ها هنگام import انجام می‌شوند
            loaded.append(fn)
            REG.modules.append(fn)
            log.info("ماژول بارگذاری شد: %s", fn)
        except Exception:
            log.exception("ماژول %s بارگذاری نشد و نادیده گرفته شد", fn)
    return loaded
