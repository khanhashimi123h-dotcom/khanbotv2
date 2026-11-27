"""ابزارهای آزمایش: درگاه جعلی تلگرام که هیچ شبکه‌ای لازم ندارد."""
from khan_bot.db import DB
from khan_bot.engine import Engine
from khan_bot.gateway import BotPerms, Gateway, GatewayError
from khan_bot.perms import Auth
from khan_bot.store import Actor, Store
import khan_bot.builtins  # noqa: F401  (ثبت اجزای آماده)

OWNER = 1000


class FakeGateway(Gateway):
    def __init__(self):
        self.sent, self.deleted, self.restricted = [], [], []
        self.perms = {}        # chat_id -> BotPerms
        self.status = {}       # (chat_id, uid) -> status
        self.blocked_private = set()   # کاربرانی که ربات را استارت نکرده‌اند
        self._mid = 100

    async def send_message(self, chat_id, text, *, photo=None, buttons=None, reply_to=None):
        if chat_id > 0 and chat_id in self.blocked_private:
            raise GatewayError("کاربر هنوز ربات را در چت خصوصی استارت نکرده است (استارت).")
        self._mid += 1
        self.sent.append({"chat": chat_id, "text": text, "photo": photo, "buttons": buttons, "reply_to": reply_to})
        return self._mid

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))

    async def restrict(self, chat_id, user_id, minutes):
        self.restricted.append((chat_id, user_id, minutes))

    async def bot_permissions(self, chat_id):
        return self.perms.get(chat_id, BotPerms())

    async def member_status(self, chat_id, user_id):
        return self.status.get((chat_id, user_id), "member")


def make_env(path=":memory:"):
    db = DB(path)
    store = Store(db)
    store.seed_defaults()
    gw = FakeGateway()
    auth = Auth(store, gw, OWNER)
    engine = Engine(store, auth, gw)
    return db, store, gw, auth, engine


OWNER_ACTOR = Actor(OWNER, "صاحب")
