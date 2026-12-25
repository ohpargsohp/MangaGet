"""CBZ：打包內容、狀態、存放位置、自動轉，以及管理頁。"""

import json
import os
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from PySide6.QtCore import Qt

from tests.helper import JPG, NO_END, Case, qt_app
from tests.test_sources import TwoSites
from core import cbz
from core.cbz import CbzBook, Job, Maker, Move, look, look_all, place
from gui.cbz_page import AUTO, CHECK, EachDialog

PNG = b"\x89PNG\r\n\x1a\n" + bytes(200) + b"IEND\xaeB`\x82"


def chapter(folder, pages=3, sure=True):
    folder.mkdir(parents=True, exist_ok=True)
    for p in range(1, pages + 1):
        (folder / f"{p:03d}.jpg").write_bytes(JPG + bytes([p]) + b"\xff\xd9")
    if sure:
        (folder / ".done").write_text(json.dumps({"images": pages, "checked": True}))
    return folder


class PackTest(Case):
    def setUp(self):
        super().setUp()
        self.app = qt_app()
        self.comic = self.dir / "漫畫"
        self.key = place(self.comic)
        self.book = CbzBook(self.dir / "cbz.json")
        self.maker = Maker(self.book, self.dir / "CBZ")
        self.said = []
        self.maker._tell = lambda text, **a: self.said.append((text, a))

    def run_jobs(self, *jobs):
        self.maker.add(list(jobs))
        self.wait()

    def wait(self):
        for t in threading.enumerate():         # 等到執行緒真的結束，最後一次存檔才算數
            if t.name == "CBZ":
                t.join(20)

    def job(self, name, **more):
        return Job(self.key, "漫畫", self.comic / name, **more)

    def state(self, name):
        return self.book.state(self.key, look(self.comic / name))

    def test_images_are_exactly_the_same(self):
        f = chapter(self.comic / "第10.5話", 3)
        (f / "004.jpg").write_bytes(PNG)                    # 網站把 PNG 存成 .jpg
        (f / ".done").write_text('{"images": 4}')
        before = {p.name: p.read_bytes() for p in f.iterdir()}
        self.run_jobs(self.job("第10.5話", web="http://a/", summary="簡介 & <說明>"))
        with zipfile.ZipFile(self.dir / "CBZ" / "漫畫" / "第10.5話.cbz") as z:
            self.assertEqual(z.namelist(), ["001.jpg", "002.jpg", "003.jpg", "004.png", "ComicInfo.xml"])
            self.assertEqual([z.read(n) for n in z.namelist()[:4]], [before[f"00{i}.jpg"] for i in range(1, 5)])
            self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist()))
            info = {e.tag: e.text for e in ElementTree.fromstring(z.read("ComicInfo.xml"))}
        self.assertEqual((info["Series"], info["Number"], info["PageCount"], info["Summary"]), ("漫畫", "10.5", "4", "簡介 & <說明>"))
        self.assertEqual({p.name: p.read_bytes() for p in f.iterdir()}, before, "原圖不能動")
        self.assertEqual(self.state("第10.5話"), "done")

    def test_states(self):
        f = chapter(self.comic / "第1話")
        self.assertEqual(self.state("第1話"), "new")
        self.run_jobs(self.job("第1話"))
        file = self.book.file(self.key, "第1話")
        (f / "002.jpg").write_bytes(JPG * 2)                # 換過網站或補過圖
        self.assertEqual(self.state("第1話"), "redo")
        self.run_jobs(self.job("第1話"))
        self.assertEqual((self.state("第1話"), self.book.file(self.key, "第1話")), ("done", file), "重轉放回原本的位置")
        file.unlink()
        self.assertEqual(self.state("第1話"), "gone")
        self.run_jobs(self.job("第1話"))
        self.assertFalse(file.exists(), "使用者搬走的不要自己補回來")
        self.run_jobs(self.job("第1話", force=True))
        self.assertTrue(file.exists())
        self.book.set_skip(self.key, ["第1話"], True)
        self.assertEqual(self.state("第1話"), "skip")
        self.book.save()
        again = CbzBook(self.dir / "cbz.json")
        again.set_skip(self.key, ["第1話"], False)
        self.assertEqual(again.state(self.key, look(f)), "done")

    def test_holes_and_unchecked(self):
        f = chapter(self.comic / "缺", 5, sure=False)
        (f / "003.jpg").unlink()
        self.assertEqual((look(f).missing, self.state("缺")), ([3], "holes"))
        self.run_jobs(self.job("缺", force=True))
        self.assertIn("沒有轉", self.said[0][0])
        g = chapter(self.comic / "尾巴", 5)
        (g / "005.jpg").unlink()                            # 標記說有 5 張，看得出少了最後一張
        self.assertEqual(look(g).missing, [5])
        (g / ".done").write_text(json.dumps({"images": 5, "site_missing": [5]}))
        self.assertEqual(look(g).missing, [], "網站本來就缺的不算")

    def test_broken_image_leaves_nothing(self):
        f = chapter(self.comic / "壞", 3, sure=False)
        (f / "002.jpg").write_bytes(NO_END)
        self.run_jobs(self.job("壞"))
        self.assertEqual(self.state("壞"), "new")
        self.assertEqual(list((self.dir / "CBZ").rglob("*.*")), [])
        (f / ".done").write_text('{"images": 3}')           # 下載時確認過，網站上就是長這樣
        self.run_jobs(self.job("壞"))
        self.assertEqual(self.state("壞"), "done")

    def test_auto_takes_only_new_and_confirmed(self):
        chapter(self.comic / "舊")
        os.utime(self.comic / "舊" / ".done", (1, 1))
        chapter(self.comic / "沒確認", sure=False)
        chapter(self.comic / "新")
        self.run_jobs(*(self.job(n, auto=1000.0) for n in ("舊", "沒確認", "新")))
        self.assertEqual([self.state(n) for n in ("舊", "沒確認", "新")], ["new", "new", "done"])

    def test_names_do_not_collide(self):
        chapter(self.comic / "第1話")
        other = self.dir / "別的磁碟" / "漫畫"
        chapter(other / "第1話", 2)
        (self.dir / "CBZ" / "漫畫").mkdir(parents=True)
        (self.dir / "CBZ" / "漫畫" / "第1話.cbz").write_bytes(b"not ours")
        self.run_jobs(self.job("第1話"), Job(place(other), "漫畫", other / "第1話"))
        self.assertEqual((self.dir / "CBZ" / "漫畫" / "第1話.cbz").read_bytes(), b"not ours")
        self.assertTrue((self.dir / "CBZ" / "漫畫" / "第1話 (2).cbz").exists())
        self.assertTrue((self.dir / "CBZ" / "漫畫 (2)" / "第1話.cbz").exists())

    def test_lost_record_finds_the_file_again(self):
        chapter(self.comic / "第1話")
        self.run_jobs(self.job("第1話"))
        file = self.book.file(self.key, "第1話")
        when = file.stat().st_mtime_ns
        self.maker.book = self.book = CbzBook(self.dir / "nothing.json")
        self.run_jobs(self.job("第1話"))
        self.assertEqual((self.state("第1話"), file.stat().st_mtime_ns), ("done", when))

    def test_missing_disk_waits_and_full_disk_stops(self):
        for n in range(3):
            chapter(self.comic / f"第{n}話")
        plugged = threading.Event()
        with mock.patch("core.cbz.has_disk", lambda _: plugged.is_set()), mock.patch("core.cbz.WAIT_DISK", 0.02):
            self.maker.add([self.job("第0話")])
            time.sleep(0.2)
            self.assertTrue(self.maker.waiting)
            self.assertFalse((self.dir / "CBZ").exists())
            plugged.set()
            self.wait()
        self.assertEqual(self.state("第0話"), "done")
        self.assertEqual(len(self.said), 1, "只說一次")
        with mock.patch("core.cbz.shutil.disk_usage") as disk:
            disk.return_value.free = 1000
            self.run_jobs(self.job("第1話"), self.job("第2話"))
        self.assertEqual((self.state("第1話"), self.maker.left()), ("new", 0))
        self.assertIn("快滿", self.said[-1][0])

    def test_unplugged_is_not_missing(self):
        with mock.patch("core.cbz.has_disk", return_value=False):
            self.assertTrue(cbz.Files()(str(self.dir / "CBZ" / "a.cbz")))

    def test_move_to_another_place(self):
        chapter(self.comic / "第1話")
        self.run_jobs(self.job("第1話"))
        old = self.book.file(self.key, "第1話")
        data = old.read_bytes()
        self.maker.root = self.dir / "新位置"
        self.run_jobs(*(Move(*m) for m in self.book.files()))
        new = self.book.file(self.key, "第1話")
        self.assertEqual((new, new.read_bytes()), (self.dir / "新位置" / "漫畫" / "第1話.cbz", data))
        self.assertFalse(old.parent.exists())

    def test_move_with_the_old_file_open(self):
        """閱讀器正開著舊的：新位置那份已經好了，要講清楚，不能說沒有搬成。"""
        chapter(self.comic / "第1話")
        self.run_jobs(self.job("第1話"))
        self.maker.root = self.dir / "新位置"
        real = Path.unlink

        def unlink(p, *a, **k):
            if p.suffix == ".cbz":
                raise PermissionError("使用中")
            real(p, *a, **k)
        with mock.patch.object(Path, "unlink", unlink):
            self.run_jobs(*(Move(*m) for m in self.book.files()))
        self.assertEqual((self.maker.moved, self.maker.failed), (1, 0))
        self.assertIn("搬好了", self.said[0][0])
        self.assertEqual(self.said[0][1]["title"], "漫畫")
        self.assertTrue(self.book.file(self.key, "第1話").is_relative_to(self.dir / "新位置"))

    def test_list_is_on_disk_while_working(self):
        """當機、停電也接得上：不能等正常關閉才存。"""
        for n in (1, 2):
            chapter(self.comic / f"第{n}話")
        self.maker.later = [["別部", "第9話", False]]
        with mock.patch("core.cbz.has_disk", return_value=False), mock.patch("core.cbz.WAIT_DISK", 0.02):
            self.maker.add([self.job("第1話"), self.job("第2話", force=True)])
            while not self.maker.waiting:
                time.sleep(0.01)
            self.assertEqual(CbzBook(self.dir / "cbz.json").pending,
                             [[self.key, "第1話", False], [self.key, "第2話", True], ["別部", "第9話", False]])
        self.run_jobs()
        self.assertEqual(CbzBook(self.dir / "cbz.json").pending, [["別部", "第9話", False]])

    def test_order(self):
        for n in ("第10話", "第2話", "番外", "第1.5話"):
            chapter(self.comic / n)
        self.assertEqual([s.name for s in look_all(self.comic)], ["番外", "第1.5話", "第2話", "第10話"])
        self.assertIsNone(look_all(self.dir / "沒有"))


class PageTest(TwoSites):
    def setUp(self):
        super().setUp()
        self.site.comics = {1: 3, 2: 2}
        self.a = Path(self.shelve("漫甲", self.url(1))["path"])
        self.b = Path(self.shelve("漫乙", self.url(2))["path"])
        self.w.bookmarks.add({"title": "漫甲", "url": self.url(1)}, dedup_key="url")
        for n in (1, 2):
            chapter(self.a / f"第{n}話")
            chapter(self.b / f"第{n}話", sure=n == 1)
        self.root = self.dir / "CBZ"
        self.w._settings["cbz_root"] = str(self.root)

    def look(self):
        w = self.w
        w._go(4)
        self.pump(lambda: w._cbz_comics and all(c.sources is not None or c.gone for c in w._cbz_comics.values()))

    def rest(self):
        w = self.w
        self.pump(lambda: w.maker._thread is None)
        for _ in range(3):                                  # 轉好 → 通知 → 重數 → 畫面
            self.pump(lambda: not w._cbz_timer.isActive() and not w._cbz_dirty)
            w._cbz_pool.waitForDone(3000)
            self.app.processEvents()

    def files(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*.cbz"))

    def titles(self):
        return [c.rec["title"] for c in self.w._cbz_shown]

    def test_pick_from_bookmarks_and_convert(self):
        w = self.w
        self.look()
        self.assertEqual(self.titles(), ["漫甲"])
        w._cbz_set_scope("shelf")
        self.assertEqual(sorted(self.titles()), ["漫乙", "漫甲"])
        w.cbz_table.hit.emit(self.titles().index("漫乙"), CHECK)
        self.assertIn("要轉 2 話", w.cbz_sum.full())
        w.cbz_go_btn.click()
        self.rest()
        self.assertEqual(self.files(), ["漫乙/第1話.cbz", "漫乙/第2話.cbz"])
        w._cbz_set_only("done")
        self.assertEqual(self.titles(), ["漫乙"])
        self.assertEqual(w._cbz_state(w._cbz_shown[0]), ("已轉完", "ok"))
        w._cbz_set_only("new")
        self.assertEqual(self.titles(), ["漫甲"])

    def test_each_chapter(self):
        w = self.w
        self.look()
        c = w._cbz_comics[place(self.a)]
        d = EachDialog(w, c)
        self.addCleanup(d.close)
        self.assertEqual(sorted(d.chosen()), ["第1話", "第2話"])
        d.list.item(0).setCheckState(Qt.Unchecked)      # 新的在前：不要第2話
        d.skip_btn.click()
        self.assertEqual(c.states, {"第1話": "skip", "第2話": "new"})
        self.assertEqual(w._cbz_state(c), ("還沒轉", ""))

    def test_auto_after_download_and_own_switch(self):
        w = self.w
        self.look()
        with mock.patch("gui.cbz_page.QMessageBox.exec") as ask:
            w.cbz_auto.click()
            self.pump(lambda: ask.called)           # 以前的兩話要不要一起轉：沒選就是不要
        self.assertEqual(self.files(), [])
        self.download(1, "第3話")
        self.rest()
        self.assertEqual(self.files(), ["漫甲/第3話.cbz"])
        self.look()
        w.cbz_table.hit.emit(0, AUTO)
        (self.a / "第3話" / ".done").unlink()
        self.site.comics[1] = 4
        self.download(1, "第4話")
        self.rest()
        self.assertEqual(self.files(), ["漫甲/第3話.cbz"], "這部自己的開關關了")

    def test_old_ones_too(self):
        w = self.w
        self.look()

        def yes(box):
            box.buttons()
            next(b for b in box.buttons() if "一起轉" in b.text()).click()
        with mock.patch("gui.cbz_page.QMessageBox.exec", yes):
            w.cbz_auto.click()
            self.pump(lambda: w.maker.left() or self.root.exists())
        self.rest()
        self.assertEqual(self.files(), ["漫甲/第1話.cbz", "漫甲/第2話.cbz"], "只有書籤裡的，漫乙沒有書籤")

    def test_unfinished_ones_continue_after_reopening(self):
        w = self.w
        self.look()
        with mock.patch("core.cbz.has_disk", return_value=False):
            w._cbz_picked = {place(self.a)}
            w._cbz_go()
            self.pump(lambda: w.maker.waiting)
            w.close()
        self.assertEqual(self.files(), [])
        with mock.patch("engine.cbz_work.RESUME_DELAY", 0):
            self.w = w = self.open()
            w._settings["cbz_root"] = str(self.root)        # 測試的 open() 會重寫 settings.json
            w.after_start(False)
            self.pump(lambda: self.root.exists())
        self.rest()
        self.assertEqual(self.files(), ["漫甲/第1話.cbz", "漫甲/第2話.cbz"])

    def test_closing_right_after_opening_keeps_the_list(self):
        w = self.w
        w.maker.later = [[place(self.a), "第1話", False]]
        w._cbz_resume()
        w._cbz_close()
        self.assertEqual(CbzBook(self.dir / "cbz.json").pending, [[place(self.a), "第1話", False]])

    def test_moving_goes_on_after_reopening_or_choosing_again(self):
        w = self.w
        self.look()
        w._cbz_picked = {place(self.a)}
        w._cbz_go()
        self.rest()
        old, new = self.root, self.dir / "新"
        new.mkdir()
        yes = mock.patch("gui.cbz_page.QMessageBox.exec", lambda box: next(b for b in box.buttons() if "搬" in b.text()).click())
        there = mock.patch("gui.cbz_page.QFileDialog.getExistingDirectory", return_value=str(new))
        with yes, there:
            with mock.patch("core.cbz.has_disk", return_value=False):
                w.cbz_root_btn.click()
                self.pump(lambda: w.maker.waiting)
                w.cbz_stop_btn.click()                      # 自己按停止：留在原位，下次打開不會自己又搬
            self.rest()
            self.assertIn("再選一次", w.toast.words.text())
            self.assertEqual((len(self.files()), w.cbz.pending), (2, []))
            with mock.patch("core.cbz.has_disk", return_value=False):
                w.cbz_root_btn.click()                      # 同一個資料夾再選一次
                self.pump(lambda: w.maker.waiting)
                w.close()
            self.assertEqual(len(w.cbz.pending), 2)
        with mock.patch("engine.cbz_work.RESUME_DELAY", 0):
            self.w = w = self.open()
            w._settings["cbz_root"] = str(new)
            w.after_start(False)
            self.pump(lambda: w.maker.moved == 2)
        self.rest()
        self.assertFalse(list(old.rglob("*.cbz")))
        self.root = new
        self.assertEqual(self.files(), ["漫甲/第1話.cbz", "漫甲/第2話.cbz"])

    def test_auto_for_all_picked(self):
        w = self.w
        w._cbz_set_scope("shelf")
        self.look()
        auto = lambda: {c.rec["title"]: w._cbz_auto_on(c) for c in w._cbz_shown}      # noqa: E731
        self.assertFalse(w.cbz_auto_btns[0].isEnabled())
        self.assertEqual(auto(), {"漫甲": True, "漫乙": False})      # 有書籤的預設開
        w._cbz_pick_all()
        w.cbz_auto_btns[0].click()
        self.assertEqual(auto(), {"漫甲": True, "漫乙": True})
        self.assertIn("總開關還關著", w.toast.words.text())
        self.assertIsNone(w.cbz.auto(place(self.a)), "本來就開著的不用動")
        w.cbz_auto_btns[1].click()
        self.assertEqual(auto(), {"漫甲": False, "漫乙": False})
        self.assertEqual(len(w._cbz_picked), 2, "勾選留著")
        again = CbzBook(self.dir / "cbz.json")
        self.assertEqual([again.auto(place(f)) for f in (self.a, self.b)], [False, False])

    def test_missing_pages_are_not_done(self):
        w = self.w
        (self.a / "第2話" / "002.jpg").unlink()
        self.look()
        w._cbz_picked = {place(self.a)}
        w._cbz_go()
        self.rest()
        self.assertEqual(w._cbz_state(w._cbz_shown[0]), ("1 話缺頁", "warn"))
        w._cbz_set_only("done")
        self.assertEqual(self.titles(), [])

    def test_change_place(self):
        w = self.w
        self.look()
        w._cbz_picked = {place(self.a)}
        w._cbz_go()
        self.rest()
        new = self.dir / "新"
        new.mkdir()
        with mock.patch("gui.cbz_page.QFileDialog.getExistingDirectory", return_value=str(new)), \
                mock.patch("gui.cbz_page.QMessageBox.exec", lambda box: next(b for b in box.buttons() if "搬" in b.text()).click()):
            w.cbz_root_btn.click()
        self.rest()
        self.assertEqual(self.files(), [])
        self.root = new
        self.assertEqual(self.files(), ["漫甲/第1話.cbz", "漫甲/第2話.cbz"])
        self.assertEqual(w._cbz_state(w._cbz_comics[place(self.a)]), ("已轉完", "ok"))


if __name__ == "__main__":
    unittest.main()
