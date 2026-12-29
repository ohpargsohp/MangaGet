"""書架備份：每天一份、拿掉很多部之前多留一份、還原、別人給的檔案。"""

import json
import time
import tracemalloc
import unittest
import zipfile
from unittest import mock

from core import backup, safe_json
from core.ai_tools import TOOLS
from core.backup import Backups, NotABackup, read
from core.shelf import record_id
from tests.helper import Case
from tests.test_window import WindowTest as _Window


def book(n):
    return {"title": f"T{n}", "url": f"http://127.0.0.1/m/{n}", "site": "假站", "site_key": "fake", "time": "2026-12-01 00:00:00", "path": ""}


class BackupsTest(Case):
    def setUp(self):
        super().setUp()
        self.b = Backups(self.dir)

    def fill(self, n=3):
        safe_json.save(self.dir / "shelf.json", [book(i) for i in range(n)])
        safe_json.save(self.dir / "history.json", [book(1)])
        safe_json.save(self.dir / "settings.json", {"proxy": "secret"})

    def on(self, day):
        """假裝今天是 12 月 day 日。"""
        real = time.strftime
        return mock.patch.object(backup.time, "strftime", lambda f, *a: f"2026-12-{day:02}_120000" if "%H" in f else f"2026-12-{day:02}" if not a else real(f, *a))

    def test_one_a_day_and_only_the_newest_days_stay(self):
        self.fill()
        for day in (1, 1, 2, *range(10, 24)):
            with self.on(day):
                self.b.daily()
        self.assertEqual([x.when[8:10] for x in self.b.all()], [f"{d:02}" for d in range(23, 9, -1)])
        with self.on(31):                                           # 一個禮拜沒打開，舊的也不會被清光
            self.b.daily()
        self.assertEqual(len(self.b.all()), backup.KEEP_DAYS)

    def test_settings_and_pictures_are_never_inside(self):
        self.fill()
        with zipfile.ZipFile(self.b.make()) as z:
            self.assertEqual(set(z.namelist()), set(backup.PARTS))

    def test_empty_shelf_never_pushes_out_a_good_copy(self):
        self.assertIsNone(self.b.make())
        self.fill(0)
        self.b.daily()
        self.assertEqual(self.b.all(), [])

    def test_disk_full_is_only_a_warning(self):
        said = []
        b = Backups(self.dir, said.append)
        self.fill()
        with mock.patch.object(backup.os, "replace", side_effect=OSError("no space")):
            b.daily()
        self.assertIn("no space", said[0])
        self.assertEqual(list((self.dir / backup.FOLDER).iterdir()), [], "不留下寫一半的")

    def test_cleared_history_is_gone_from_the_backups_too(self):
        self.fill()
        self.b.make()
        self.b.forget("history.json")
        self.assertEqual([sorted(read(x.path)) for x in self.b.all()], [["bookmarks.json", "shelf.json", "updates.json"]])

    def test_files_from_somewhere_else(self):
        def zipped(**files):
            with zipfile.ZipFile(self.dir / "x.zip", "w") as z:
                for name, data in files.items():
                    z.writestr(f"{name}.json", data, zipfile.ZIP_DEFLATED)
            return self.dir / "x.zip"
        (self.dir / "a.zip").write_bytes(b"not a zip")
        for bad in (self.dir / "a.zip", self.dir / "none.zip", zipped(settings="{}"), zipped(shelf="{}"), zipped(shelf="[")):
            with self.assertRaises(NotABackup):
                read(bad)
        with mock.patch.object(backup, "BIGGEST", 100), self.assertRaises(NotABackup):
            read(zipped(shelf=" " * 200 + "[]"))
        # 很小的檔案、解開很大，還在檔頭謊報大小：不能先全部解開才發現
        lie = zipped(shelf=b"[" + b" " * 60_000_000 + b"]").read_bytes().replace((60_000_002).to_bytes(4, "little"), (9).to_bytes(4, "little"))
        (self.dir / "lie.zip").write_bytes(lie)
        with mock.patch.object(backup, "BIGGEST", 1_000_000):
            tracemalloc.start()
            self.addCleanup(tracemalloc.stop)
            with self.assertRaises(NotABackup):
                read(self.dir / "lie.zip")
            self.assertLess(tracemalloc.get_traced_memory()[1], 10_000_000)
        got = read(zipped(shelf=json.dumps([book(1), 5, {"url": "x"}, book(2) | {"path": 9}, book(3) | {"title": ""}]), other="[]"))
        self.assertEqual(got, {"shelf.json": [book(1)]}, "不像樣的那幾筆不要，才不會打不開書架")


class RestoreTest(_Window):
    def setUp(self):
        super().setUp()
        self.w = self.open()
        self.addCleanup(self.w.close)

    def shelve(self, *numbers):
        for n in numbers:
            self.w.shelf.add(book(n))

    def titles(self):
        return sorted(r["title"] for r in self.w.shelf.all())

    def test_big_removal_can_be_taken_back_days_later(self):
        w = self.w
        self.shelve(*range(1, 8))
        w.bookmarks.set_all([book(1)])
        w._take_off([book(7)])
        self.assertEqual(w.backups.all(), [], "只拿掉一部，等每天那份就好")
        w._take_off([book(n) for n in range(1, 7)])
        self.shelve(9)
        self.assertEqual(self.titles(), ["T9"])
        saved = w.backups.all()
        self.assertEqual([b.before for b in saved], [True])

        undo = w._restore(saved[0].path)
        self.assertEqual((self.titles(), len(w.bookmarks.all())), ([f"T{n}" for n in range(1, 7)], 1))
        undo()
        self.assertEqual((self.titles(), w.bookmarks.all()), (["T9"], []))

    def test_seen_chapters_do_not_turn_new_again(self):
        w = self.w
        self.shelve(1, 2)
        a, b = record_id(book(1)), record_id(book(2))
        w.updates._books = {a: {"titles": ["1"]}, b: {"titles": ["1"]}}
        w.updates.save()
        path = w.backups.make()
        w.updates._books[a]["titles"].append("2")                   # 備份之後又看過一話
        w.updates.forget(b)
        undo = w._restore(path)
        self.assertEqual(w.updates._books, {a: {"titles": ["1", "2"]}, b: {"titles": ["1"]}})
        undo()
        self.assertEqual(list(w.updates._books), [a])

    def test_nothing_changes_when_the_current_shelf_cannot_be_saved_first(self):
        self.shelve(1)
        path = self.w.backups.make()
        self.shelve(2)
        with mock.patch.object(backup.os, "replace", side_effect=OSError("full")), self.assertRaises(OSError):
            self.w._restore(path)
        self.assertEqual(self.titles(), ["T1", "T2"])

    def test_dialog_and_buttons(self):
        from gui.backup_dialog import BackupDialog
        w = self.w
        self.shelve(1, 2)
        w.backups.make()
        self.shelve(3)
        (w.backups.dir / "2026-01-01_000000.zip").write_bytes(b"broken")
        with mock.patch("gui.settings_pages.QFileDialog.getSaveFileName", return_value=(str(self.dir / "copy.zip"), "")):
            w._on_backup_save()
        self.assertEqual(len(read(self.dir / "copy.zip")["shelf.json"]), 3)

        dlg = BackupDialog(w, w.backups.all())
        self.assertEqual((dlg.list.count(), dlg.ok_btn.isEnabled()), (1, False), "壞掉的不列；沒選不能按")
        dlg.list.setCurrentRow(0)
        dlg.accept()
        self.assertEqual(dlg.path, w.backups.all()[0].path)

        def choose(path):
            def run(d):
                d.path = path
                return True
            with mock.patch.object(BackupDialog, "exec", run):
                w._on_restore()
        choose(self.dir / "settings.json")
        self.assertEqual(len(self.titles()), 3)
        self.assertIn("不是 MangaGet 的備份", w.toast.words.text())
        choose(dlg.path)
        self.assertEqual(self.titles(), ["T1", "T2"])
        w.toast.btn.click()
        self.assertEqual(self.titles(), ["T1", "T2", "T3"])

    def test_opening_saves_one_and_clearing_history_clears_the_copy(self):
        self.shelve(1)
        self.w.history.add(book(1))
        self.w.close()
        self.w = self.open()
        self.assertEqual(len(self.w.backups.all()), 1)
        self.w._clear_history()
        self.assertNotIn("history.json", read(self.w.backups.all()[0].path))

    def test_ai_has_no_way_to_restore(self):
        for t in TOOLS:
            self.assertNotRegex(json.dumps(t).lower(), "backup copy|restore the shelf|backups/", t["name"])


for _name in dir(_Window):                      # 只借用準備工作，不重跑它自己的測試
    if _name.startswith("test_") and _name not in RestoreTest.__dict__:
        setattr(RestoreTest, _name, None)
del _Window


if __name__ == "__main__":
    unittest.main()
