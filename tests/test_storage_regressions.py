import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from khan_bot.db import DB, MIGRATIONS
from khan_bot.group_extras import GroupExtras
from khan_bot.store import Store


class StorageRegressionTests(unittest.TestCase):
    def test_retention_with_out_of_order_ids_duplicates_expiry_and_two_groups(self):
        db = DB(":memory:")
        self.addCleanup(db.close)
        extras = GroupExtras(Store(db), None)
        with patch("khan_bot.group_extras.MAX_DELETE", 3):
            extras.record(-2, 1, 1)
            extras.record(-1, 99, 1)
            for mid in (10, 12, 9, 11, 12):
                extras.record(-1, mid, 200000)
        rows = db.all("SELECT chat_id,message_id FROM group_recent_messages ORDER BY chat_id,message_id")
        self.assertEqual([tuple(row) for row in rows], [(-2, 1), (-1, 10), (-1, 11), (-1, 12)])

    def test_migration_backup_includes_wal_with_active_reader(self):
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root) / "group.db")
            with closing(DB(path, MIGRATIONS[:-1])) as old, closing(sqlite3.connect(path)) as reader:
                reader.execute("BEGIN")
                reader.execute("SELECT count(*) FROM groups").fetchone()
                old.execute("INSERT INTO groups(chat_id,title) VALUES(-1,'test')")
                with closing(DB(path)) as new:
                    self.assertEqual(new.version(), MIGRATIONS[-1][0])
                with closing(sqlite3.connect(f"{path}.backup-v{MIGRATIONS[-2][0]}")) as backup:
                    self.assertEqual(backup.execute("SELECT title FROM groups").fetchone(), ("test",))
                    self.assertEqual(backup.execute("PRAGMA integrity_check").fetchone(), ("ok",))
