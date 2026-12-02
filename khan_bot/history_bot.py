"""Index Bot API send results, including replies and copies made outside the gateway."""
import logging
import sqlite3
import time

from telegram.ext import ExtBot


class HistoryBot(ExtBot):
    __slots__ = ("_history",)

    def __init__(self, token, *, history, **kwargs):
        super().__init__(token, **kwargs)
        self._history = history

    async def _post(self, endpoint, data=None, **kwargs):
        result = await super()._post(endpoint, data, **kwargs)
        if data and endpoint.startswith(("send", "copyMessage", "forwardMessage", "deleteMessage")):
            cid = data.get("chat_id")
            if isinstance(cid, int) and cid < 0:
                try:
                    self._index_result(cid, endpoint, data, result)
                except sqlite3.Error:
                    logging.getLogger(__name__).exception("Could not update group message index")
        return result

    def _index_result(self, cid, endpoint, data, result):
        if endpoint in ("deleteMessage", "deleteMessages") and result is True:
            ids = data.get("message_ids") or [data["message_id"]]
            self._history.store.db.execute(
                "DELETE FROM group_recent_messages WHERE chat_id=? AND message_id IN ("
                + ",".join("?" for _ in ids) + ")", (cid, *ids))
            return
        for item in result if isinstance(result, list) else [result]:
            if isinstance(item, dict) and item.get("message_id", 0) > 0:
                self._history.record(cid, item["message_id"], item.get("date") or int(time.time()))
