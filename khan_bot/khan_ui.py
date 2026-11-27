"""منوی مدیریتی فارسی، قابل ارتقای اختیاری به ایموجی سفارشی تلگرام.

تا زمانی که مالک ربات از Emoji ID معتبر و دسترسی Premium استفاده نکند،
دکمه‌ها با ایموجی معمولی دیده می‌شوند. هیچ ID ساختگی وارد نشده است.
"""
from __future__ import annotations

import os
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


BUTTONS = {
    'kh:joke': ('😂 جوک', 'FUN'),
    'kh:quiz': ('🎮 بازی', 'FUN'),
    'kh:stats': ('📊 آمار من', 'STATS'),
    'kh:top': ('🏆 برترین‌ها', 'STATS'),
    'kh:instructions': ('📖 کاربرد فرمان‌ها', 'HELP'),
    'kh:lockhelp': ('🔒 قفل گروه', 'SECURITY'),
    'kh:promotehelp': ('👑 ترفیع و مالک', 'SECURITY'),
}


def _button(code: str):
    label, category = BUTTONS[code]
    emoji_id = os.getenv(f'KHAN_PREMIUM_EMOJI_{category}_ID', '').strip()
    kwargs = {'callback_data': code}
    # PTB v21 هم API kwargs را پشتیبانی می‌کند؛ Telegram Bot API در صورت
    # Premium بودن مالک و داشتن شناسه معتبر، آیکن را نشان می‌دهد.
    if emoji_id.isdigit():
        kwargs['api_kwargs'] = {'icon_custom_emoji_id': emoji_id}
    return InlineKeyboardButton(label, **kwargs)


def group_menu():
    return InlineKeyboardMarkup([
        [_button('kh:joke'), _button('kh:quiz')],
        [_button('kh:stats'), _button('kh:top')],
        [_button('kh:lockhelp'), _button('kh:promotehelp')],
        [_button('kh:instructions')],
    ])
