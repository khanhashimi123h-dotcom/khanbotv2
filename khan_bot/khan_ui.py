"""منوی مدیریتی فارسی، قابل ارتقای اختیاری به ایموجی سفارشی تلگرام.

تا زمانی که مالک ربات از Emoji ID معتبر و دسترسی Premium استفاده نکند،
دکمه‌ها با ایموجی معمولی دیده می‌شوند. هیچ ID ساختگی وارد نشده است.
"""
from __future__ import annotations

from .premium_emoji import icon_for_button
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


BUTTONS = {
    'join:menu': ('🔐 عضویت اجباری', 'SECURITY'),
    'kh:bio': ('📝 بیو', 'FUN'),
    'kh:quiz': ('🎮 سرگرمی', 'FUN'),
    'kh:stats': ('📊 آمار من', 'STATS'),
    'kh:top': ('🏆 برترین‌ها', 'STATS'),
    'kh:instructions': ('📖 کاربرد فرمان‌ها', 'HELP'),
    'kh:lockhelp': ('🔒 قفل گروه', 'SECURITY'),
    'kh:promotehelp': ('👑 مقام‌ها', 'SECURITY'),
}


def _button(code: str):
    label, category = BUTTONS[code]
    label, emoji_kwargs = icon_for_button(label, category)
    return InlineKeyboardButton(label, callback_data=code, **emoji_kwargs)


def group_menu():
    return InlineKeyboardMarkup([
        [_button('kh:bio'), _button('kh:quiz')],
        [_button('kh:stats'), _button('kh:top')],
        [_button('kh:lockhelp'), _button('kh:promotehelp')],
        [_button('join:menu'), _button('kh:instructions')],
    ])
