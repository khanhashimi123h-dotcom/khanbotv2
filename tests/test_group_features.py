"""آزمایش‌های آفلاین برای قابلیت‌های تازه؛ بدون اتصال به تلگرام."""
import unittest
import time

from khan_bot.db import MIGRATIONS, DB, SCHEMA_V1
from khan_bot.group_features import SpamGuard, GroupFun, record_activity, activity_stats, activity_top
from khan_bot.store import Store


class GroupFeaturesTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(":memory:")
        self.store = Store(self.db)

    def tearDown(self):
        self.db.close()

    def test_spam_fast_messages(self):
        s = SpamGuard()
        for i in range(6):
            self.assertIsNone(s.check(-1, 10, f"متن متفاوت شماره {i}", now=i * .2))
        self.assertEqual(s.check(-1, 10, "بعدی", now=1.2), "پیام‌های خیلی سریع")

    def test_spam_repeat_normalized(self):
        s = SpamGuard()
        self.assertIsNone(s.check(-1, 10, "سلام دوستان", now=1))
        self.assertIsNone(s.check(-1, 10, "سلام دوستان", now=2))
        self.assertEqual(s.check(-1, 10, "سلام دوستان", now=3), "پیام‌های تکراری")

    def test_spam_isolated_by_user_and_group(self):
        s = SpamGuard()
        for n in (1, 2):
            self.assertIsNone(s.check(-1, 10, "پیام سلام", now=n))
        self.assertIsNone(s.check(-1, 11, "پیام سلام", now=3))
        self.assertIsNone(s.check(-2, 10, "پیام سلام", now=3))

    def test_spam_expiry(self):
        s = SpamGuard()
        for n in (0, 1):
            self.assertIsNone(s.check(-1, 5, "پیام خوب", now=n))
        self.assertIsNone(s.check(-1, 5, "پیام خوب", now=35))

    def test_fun_answer_and_points(self):
        f = GroupFun(self.store)
        f.open_questions[-1, 8] = (("کابل",), "کابل", time.monotonic() + 30)
        self.assertIn("هنوز درست نیست", f.answer(-1, 8, "علی", "هرات"))
        self.assertIn("یک امتیاز", f.answer(-1, 8, "علی", "کابل"))
        self.assertEqual(activity_stats(self.store, -1, 8)[2], 1)
        self.assertIn("فعال نیست", f.answer(-1, 8, "علی", "کابل"))

    def test_activity_scoped_and_persistent(self):
        record_activity(self.store, -1, 8, "علی")
        record_activity(self.store, -1, 8, "علی")
        record_activity(self.store, -1, 9, "حسین")
        record_activity(self.store, -2, 8, "علی")
        self.assertEqual(activity_stats(self.store, -1, 8), (2, 2, 0))
        self.assertEqual(activity_stats(self.store, -2, 8), (1, 1, 0))
        self.assertEqual(activity_top(self.store, -1)[0]["user_id"], 8)

    def test_sqlite_migration_from_previous_schema(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bot.db")
            old = DB(path, [(1, SCHEMA_V1)])
            old.execute("INSERT INTO groups(chat_id,title) VALUES(-1,'دوستان')")
            old.close()
            new = DB(path)
            try:
                self.assertEqual(new.version(), MIGRATIONS[-1][0])
                self.assertEqual(new.one("SELECT title FROM groups WHERE chat_id=-1")["title"], "دوستان")
                self.assertTrue(os.path.isfile(path + ".backup-v1"))
            finally:
                new.close()


if __name__ == "__main__":
    unittest.main()
