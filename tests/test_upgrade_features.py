"""آزمایش مستقل شمارش و گزارش گروه بدون دسترسی اینترنتی."""
import os
import tempfile
import unittest
from datetime import datetime, timezone

from khan_bot.db import MIGRATIONS, DB, SCHEMA_V1, SCHEMA_V2
from khan_bot.group_features import record_activity, activity_details
from khan_bot.store import Store


class ActivityUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.store = Store(self.db)

    def tearDown(self):
        self.db.close()

    def test_counts_by_day_group_and_profile(self):
        ts = datetime(2026, 11, 27, 10, 30, tzinfo=timezone.utc).timestamp()
        record_activity(self.store, -11, 15, "حسین", "hosein", timestamp=ts)
        record_activity(self.store, -11, 15, "حسین", "hosein", timestamp=ts + 10)
        record_activity(self.store, -22, 15, "حسین", timestamp=ts)
        row = self.db.one("SELECT name,username,first_seen,last_seen FROM member_profiles WHERE chat_id=-11 AND user_id=15")
        self.assertEqual((row["name"], row["username"]), ("حسین", "hosein"))
        self.assertEqual(row["last_seen"] - row["first_seen"], 10)
        self.assertEqual(self.db.one("SELECT SUM(messages) AS n FROM activity_daily WHERE chat_id=-11")["n"], 2)
        self.assertEqual(self.db.one("SELECT SUM(messages) AS n FROM activity_daily WHERE chat_id=-22")["n"], 1)

    def test_aggregate_activity_since_install(self):
        record_activity(self.store, -10, 2, "کاربر", timestamp=1770000000)
        record_activity(self.store, -10, 2, "کاربر", timestamp=1770000010)
        d = activity_details(self.store, -10, 2)
        self.assertEqual(d["total"], 2)
        self.assertEqual(d["active_days"], 1)
        self.assertEqual(d["last_seen"], 1770000010)
        self.assertEqual(d["points"], 0)
        self.assertEqual(activity_details(self.store, -10, 999)["total"], 0)

    def test_migrate_existing_db_v2_without_losing_activity(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "khan.db")
            old = DB(path, [(1, SCHEMA_V1), (2, SCHEMA_V2)])
            old.execute("INSERT INTO activity_daily(chat_id,user_id,day,name,messages) VALUES(-1,7,'2026-11-26','Ali',9)")
            old.close()
            new = DB(path)
            try:
                self.assertEqual(new.version(), MIGRATIONS[-1][0])
                self.assertEqual(activity_details(Store(new), -1, 7)["total"], 9)
                self.assertIsNone(activity_details(Store(new), -1, 7)["last_seen"])
                self.assertTrue(os.path.exists(path + ".backup-v2"))
            finally:
                new.close()


if __name__ == "__main__":
    unittest.main()
