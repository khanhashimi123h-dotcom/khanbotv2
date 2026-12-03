"""اتصال SQLite و مهاجرت (migration) امن ساختار دیتابیس."""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing, contextmanager

SCHEMA_V1 = """
CREATE TABLE groups(
  chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1, present INTEGER NOT NULL DEFAULT 1, added_at INTEGER);
CREATE TABLE managers(
  user_id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
  can_global INTEGER NOT NULL DEFAULT 0, added_by INTEGER, added_at INTEGER);
CREATE TABLE settings(
  scope TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, updated_at INTEGER,
  PRIMARY KEY(scope, key));
CREATE TABLE messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, scope TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '', photo TEXT,
  buttons TEXT NOT NULL DEFAULT '[]', version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER,
  UNIQUE(key, scope));
CREATE TABLE rules(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
  priority INTEGER NOT NULL DEFAULT 50, target TEXT NOT NULL, trigger TEXT NOT NULL,
  conditions TEXT NOT NULL DEFAULT '[]', actions TEXT NOT NULL DEFAULT '[]',
  stop_after INTEGER NOT NULL DEFAULT 0, cooldown INTEGER NOT NULL DEFAULT 3,
  version INTEGER NOT NULL DEFAULT 1, updated_at INTEGER);
CREATE TABLE versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, ref TEXT NOT NULL,
  version INTEGER NOT NULL, data TEXT NOT NULL, ts INTEGER, by_user INTEGER);
CREATE INDEX ix_versions ON versions(kind, ref, version);
CREATE TABLE audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, user_id INTEGER, user_name TEXT,
  area TEXT NOT NULL, action TEXT NOT NULL, scope TEXT, summary TEXT NOT NULL);
CREATE TABLE warns(
  chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, count INTEGER NOT NULL DEFAULT 0,
  updated_at INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE user_state(user_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated_at INTEGER);
"""

# هر مهاجرت تازه را فقط به انتهای این فهرست اضافه کنید؛ داده‌های قبلی حفظ می‌شوند.
SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS activity_daily(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, day TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '', messages INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id,user_id,day));
CREATE INDEX IF NOT EXISTS ix_activity_chat_day ON activity_daily(chat_id,day);
CREATE TABLE IF NOT EXISTS fun_points(
    chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,
    name TEXT NOT NULL DEFAULT '',points INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id,user_id));
"""

SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS member_profiles(
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL DEFAULT '',
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    PRIMARY KEY(chat_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_profiles_last_seen ON member_profiles(chat_id,last_seen);
"""

SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS group_honorary_roles(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT 'مالک افتخاری', assigned_by INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(chat_id, user_id));
"""

SCHEMA_V5 = """
CREATE TABLE IF NOT EXISTS group_actions(
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    action TEXT NOT NULL CHECK(action IN ('ban','mute')),
    expires_at INTEGER NOT NULL DEFAULT 0,
    by_user INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id, action)
);
CREATE TABLE IF NOT EXISTS group_special_members(
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    by_user INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
"""

# Only one deputy may exist in each group. The Telegram owner alone appoints or revokes.
SCHEMA_V6 = """
CREATE TABLE IF NOT EXISTS group_deputies(
    chat_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    assigned_by INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
"""

SCHEMA_V7 = """
CREATE TABLE IF NOT EXISTS group_recent_messages(
    chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
    seen_at INTEGER NOT NULL,
    PRIMARY KEY(chat_id,message_id)
);
CREATE TABLE IF NOT EXISTS group_whispers(
    token TEXT PRIMARY KEY, sender_id INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL, body TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_whisper_expires ON group_whispers(expires_at);
"""

SCHEMA_V8 = """
CREATE TABLE IF NOT EXISTS group_bio_progress(
    chat_id INTEGER PRIMARY KEY,
    position INTEGER NOT NULL DEFAULT 0,
    offset INTEGER NOT NULL,
    step INTEGER NOT NULL
);
"""

SCHEMA_V9 = """
CREATE TABLE member_nicknames(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, nickname TEXT NOT NULL,
    PRIMARY KEY(chat_id, user_id)
);
CREATE TABLE member_shortcuts(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY(chat_id, user_id, name)
);
"""

SCHEMA_V10 = """
CREATE TABLE IF NOT EXISTS group_activity_daily(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, day TEXT NOT NULL,
    kind TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id,user_id,day,kind));
CREATE INDEX IF NOT EXISTS ix_group_activity_kind ON group_activity_daily(chat_id,kind,day);
"""

SCHEMA_V11 = """
ALTER TABLE groups ADD COLUMN access_status TEXT NOT NULL DEFAULT 'approved';
ALTER TABLE groups ADD COLUMN access_until INTEGER;
ALTER TABLE groups ADD COLUMN access_notified INTEGER NOT NULL DEFAULT 0;
"""

SCHEMA_V12 = """
CREATE TABLE IF NOT EXISTS group_link_strikes(
  chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  count INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL,
  PRIMARY KEY(chat_id,user_id)
);
"""

SCHEMA_V13 = """
CREATE TABLE game_question_history(
    chat_id INTEGER NOT NULL, question TEXT NOT NULL, shown_at INTEGER NOT NULL,
    PRIMARY KEY(chat_id, question)
);
CREATE INDEX game_history_time ON game_question_history(shown_at);
CREATE TABLE game_question_button(
    chat_id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL, callback TEXT NOT NULL
);
"""

SCHEMA_V14 = """
CREATE TABLE admin_idle(
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    last_activity INTEGER NOT NULL, reminded INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id, user_id)
);
"""

SCHEMA_V15 = """
CREATE TABLE group_birthdays(
    chat_id INTEGER PRIMARY KEY, born TEXT NOT NULL, sent_year INTEGER,
    message_id INTEGER, pinned INTEGER NOT NULL DEFAULT 0
);
"""

SCHEMA_V16 = """
CREATE INDEX IF NOT EXISTS ix_recent_seen ON group_recent_messages(chat_id, seen_at);
"""

SCHEMA_V17 = "ALTER TABLE group_whispers ADD COLUMN chat_id INTEGER;"

SCHEMA_V18 = """
CREATE TABLE command_messages (
    chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    PRIMARY KEY(chat_id,message_id)
);
CREATE TABLE whisper_drafts (
    token TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, sender_id INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
"""

SCHEMA_V19 = "CREATE TABLE group_bot_admins (chat_id INTEGER, user_id INTEGER, PRIMARY KEY(chat_id,user_id));"

SCHEMA_V20 = "ALTER TABLE group_bot_admins ADD COLUMN expires_at INTEGER;"

MIGRATIONS = [(1, SCHEMA_V1), (2, SCHEMA_V2), (3, SCHEMA_V3), (4, SCHEMA_V4), (5, SCHEMA_V5), (6, SCHEMA_V6), (7, SCHEMA_V7), (8, SCHEMA_V8), (9, SCHEMA_V9), (10, SCHEMA_V10), (11, SCHEMA_V11), (12, SCHEMA_V12), (13, SCHEMA_V13), (14, SCHEMA_V14), (15, SCHEMA_V15), (16, SCHEMA_V16), (17, SCHEMA_V17), (18, SCHEMA_V18), (19, SCHEMA_V19), (20, SCHEMA_V20)]


class DB:
    def __init__(self, path: str, migrations=None):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self._depth = 0
        self.migrate(migrations if migrations is not None else MIGRATIONS)

    def execute(self, sql, params=()):
        return self.conn.execute(sql, params)

    def one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    def all(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    @contextmanager
    def tx(self):
        if self._depth:
            yield
            return
        self.conn.execute("BEGIN")
        self._depth += 1
        try:
            yield
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        finally:
            self._depth -= 1

    def close(self):
        self.conn.close()

    def version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self, migrations):
        current = self.version()
        pending = sorted((v, sql) for v, sql in migrations if v > current)
        if not pending:
            return
        if current > 0 and self.path != ":memory:":
            with closing(sqlite3.connect(f"{self.path}.backup-v{current}")) as backup:
                self.conn.backup(backup)
        for v, sql in pending:
            try:
                self.conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version={v};\nCOMMIT;")
            except BaseException:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                raise
