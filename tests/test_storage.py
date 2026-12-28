"""書籤、歷史、設定：存到一半斷電也不能遺失。"""

import json
import unittest
from unittest import mock

from tests.helper import Case
from core import safe_json
from core.json_store import JsonListStore


class StorageTest(Case):
    def store(self):
        return JsonListStore(self.dir / "bookmarks.json")

    def fill(self, n):
        s = self.store()
        for i in range(n):
            s.add({"url": f"u{i}"}, dedup_key="url")
        return s

    def test_round_trip(self):
        self.fill(3)
        self.assertEqual([x["url"] for x in self.store().all()], ["u2", "u1", "u0"])

    def test_half_written_file_is_recovered(self):
        path = self.fill(50).path
        path.write_text(path.read_text(encoding="utf-8")[:300], encoding="utf-8")
        s = self.store()
        self.assertEqual(len(s.all()), 49)          # 備份是上一次存檔，最多少最後一筆
        self.assertTrue((self.dir / "bookmarks.json.broken").exists())
        s.add({"url": "new"}, dedup_key="url")
        self.assertEqual(len(self.store().all()), 50)

    def test_empty_or_wrong_type_is_recovered(self):
        path = self.fill(3).path
        for bad in ("", "null", '{"a": 1}', "\x00" * 40):
            with self.subTest(bad=bad[:5]):
                path.write_text(bad, encoding="utf-8")
                self.assertEqual(len(self.store().all()), 2)

    def test_crash_while_saving_keeps_old_file(self):
        s = self.fill(5)
        with mock.patch("core.safe_json.os.replace", side_effect=OSError("power cut")):
            s.add({"url": "x"}, dedup_key="url")
        self.assertEqual(len(self.store().all()), 5)

    def test_broken_file_never_overwrites_good_backup(self):
        path = self.fill(5).path
        path.write_text("{", encoding="utf-8")
        safe_json.save(path, [{"url": "only"}])
        self.assertEqual(len(json.loads((self.dir / "bookmarks.json.bak").read_text(encoding="utf-8"))), 4)

    def test_busy_file_is_retried(self):
        real, calls = safe_json.os.replace, []

        def flaky(a, b):
            calls.append(a)
            if len(calls) < 3:
                raise PermissionError
            return real(a, b)
        with mock.patch("core.safe_json.os.replace", flaky):
            self.fill(1)
        self.assertEqual(len(self.store().all()), 1)

    def test_clear_leaves_no_copy(self):
        self.fill(3).clear()
        self.assertEqual(self.store().all(), [])
        self.assertEqual([p.name for p in self.dir.iterdir()], ["bookmarks.json"])

    def test_missing_file_is_recovered(self):
        """例如被防毒軟體拿走了。"""
        path = self.fill(3).path
        path.unlink()
        s = self.store()
        self.assertEqual(len(s.all()), 2)
        s.add({"url": "new"}, dedup_key="url")
        self.assertEqual(len(self.store().all()), 3)

    def test_missing_file_is_just_empty(self):
        self.assertEqual(self.store().all(), [])
        self.assertEqual(safe_json.load(self.dir / "settings.json", dict), {})


if __name__ == "__main__":
    unittest.main()
