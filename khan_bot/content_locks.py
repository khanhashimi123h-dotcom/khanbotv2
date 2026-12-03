"""Independent group locks for Telegram message types and caption content."""
import re

from .group_features import message_kinds
from .text import norm

LOCKS = {
    "anti_link": "قفل لینک",
    "username_lock": "قفل یوزرنیم",
    "hashtag_lock": "قفل هشتگ",
    "forward_lock": "قفل فوروارد",
    "music_lock": "قفل موزیک",
    "sticker_lock": "قفل استیکر",
    "gif_lock": "قفل گیف",
    "profanity_lock": "قفل فحش",
    "file_lock": "قفل فایل",
    "selfie_lock": "قفل سلفی",
    "photo_lock": "قفل عکس",
    "video_lock": "قفل ویدیو",
}

USERNAME = re.compile(r"(?<![\w@])@[a-zA-Z][a-zA-Z0-9_]{2,31}\b")
HASHTAG = re.compile(r"(?<![\w#])#[\w\u200c]+")
PROFANITY = re.compile(
    r"\b(?:بی ?شرف|بی ?ناموس|حرام ?زاده|حرام ?لقمه|پدر ?سوخته|مادر ?جنده|"
    r"مادر ?قحبه|پدر ?سگ|توله ?سگ|جنده|کثافت|احمق|عوضی|گوه|کیر|کسکش|کصکش|"
    r"کوس ?کش|کونی|کوس ?مادر|کص ?مادر|کیرم|لعنتی|بیشعور|بی شعور|fuck|shit|bitch)"
    r"(?:ها|های|ی|م|ت|ش)?\b"
)


def matching_locks(message, text, entities):
    types = {entity.type for entity in entities}
    if "mention" in types or USERNAME.search(text):
        yield "username_lock"
    if "hashtag" in types or HASHTAG.search(text):
        yield "hashtag_lock"
    if text and PROFANITY.search(norm(text)):
        yield "profanity_lock"
    for kind in message_kinds(message):
        # Telegram also supplies a document for animations.
        if kind == "file" and getattr(message, "animation", None):
            continue
        key = kind + "_lock"
        if key in LOCKS and key != "sticker_lock":
            yield key
