"""重掃來源（v25）、抓全部新話（v24），和換網站視窗關掉後不留下東西。"""

import sys
import threading
import unittest
from unittest import mock

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QDialog

from tests.helper import JPG
from tests.test_manage import ManageCase
from core import chapter_store as cs
from core.http_gateway import HttpPolicy
from core.sources import SourceBook, SourceScanner, Wanted
from core.updates import UpdateBook
from engine.rescan import SILENT
from gui.rescan_dialog import RescanDialog
from gui.shelf_page import GrabDialog
from gui.source_dialog import SourceDialog


class BulkCase(ManageCase):
    def setUp(self):
        super().setUp()
        self.w.download_root = self.dir / "Comic"
        for name in ("core.by_name.PAUSE",):
            p = mock.patch(name, 0.0)
            p.start()
            self.addCleanup(p.stop)

    def on_disk(self, title, *chapters):
        """別的工具抓的漫畫：有圖，沒有標記。"""
        folder = self.dir / "Comic" / title
        folder.mkdir(parents=True, exist_ok=True)
        for c in chapters:
            (folder / c).mkdir()
            (folder / c / "001.jpg").write_bytes(JPG)
        return folder

    def scan(self, title, folder, url="", book=None):
        """問假網站一次，回傳（Offer 或 None, 網站有沒有回答）。"""
        w = self.w
        s = SourceScanner(w.registry.sites["fake"], [Wanted("d", title, folder, url)], book or SourceBook(self.dir / "s.json"),
                          HttpPolicy(backoff_base=0.01), w.dl.gate_of)
        got = []
        s.offered.connect(lambda *a: got.append(a))
        s.start()
        self.pump(s.isFinished)
        s.wait()
        self.app.processEvents()
        return got[0][2:]

    def bookmarks(self):
        return [b["title"] for b in self.w.bookmarks.all()]


class LeftoverTest(BulkCase):
    def test_closed_source_dialog_leaves_nothing_behind(self):
        """v22、v23：每關一次換網站視窗，之後每來一張封面就多出錯一次。"""
        errors = []
        with mock.patch.object(sys, "excepthook", lambda _t, value, _tb: errors.append(str(value))):
            for _ in range(3):
                d = SourceDialog(self.w, "漫畫1", self.dir, skip_url="-")
                d.reject()
                d.deleteLater()
                QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            self.w.search_covers.ready.emit("x")
            self.app.processEvents()
        self.assertEqual(errors, [])

    def test_site_answers_just_as_the_dialog_closes(self):
        """真的閃退過（很少見）：關掉視窗的那一瞬間，網站剛好回答。"""
        from core.search import _Job
        bridge, cancel, telling = mock.Mock(), threading.Event(), threading.Lock()
        with mock.patch("core.search.ask_site", side_effect=lambda *_a: cancel.set() or []):
            _Job(bridge, 1, mock.Mock(), "x", mock.Mock(gate=None), cancel, telling).run()
        bridge.done.emit.assert_not_called()
        cancel.clear()
        with mock.patch("core.search.ask_site", return_value=[]):
            _Job(bridge, 1, mock.Mock(), "x", mock.Mock(gate=None), cancel, telling).run()
        bridge.done.emit.assert_called_once()


class ScanTest(BulkCase):
    def test_same_title_is_checked_against_the_chapters_on_disk(self):
        """兩部都叫這個名稱：選話數對得上的那一部。"""
        folder = self.on_disk("漫畫甲", "1話", "2話", "第005话")
        self.site.search = {"漫畫甲": [(1, "漫畫甲"), (2, "漫画甲"), (3, "漫畫甲外傳")]}
        o, _ok = self.scan("漫畫甲", folder)
        self.assertEqual((o.url, len(o.pairs), o.sure, o.latest), (self.url(2), 3, True, 5))
        self.assertEqual({(f.name, c.title) for f, c in o.pairs}, {("1話", "第1話"), ("2話", "第2話"), ("第005话", "第5話")})
        self.assertFalse((folder / "1話" / cs.ORIGIN).exists(), "只看不寫")

    def test_poor_match_is_not_sure(self):
        folder = self.on_disk("漫畫甲", "第1話", "第9話", "第10話")
        self.site.search = {"漫畫甲": [(1, "漫畫甲")], "漫畫乙": [(1, "漫畫乙")]}
        self.assertFalse(self.scan("漫畫甲", folder)[0].sure)
        loose = self.on_disk("漫畫乙")
        self.assertTrue(self.scan("漫畫乙", loose)[0].sure, "還沒抓過的，名稱一樣就算")
        (loose / "001.jpg").write_bytes(JPG)
        self.assertFalse(self.scan("漫畫乙", loose)[0].sure, "有圖卻沒有分話，沒辦法對照，不要自己決定")

    def test_silent_site_is_not_the_same_as_not_found(self):
        folder, book = self.on_disk("漫畫甲", "第1話"), SourceBook(self.dir / "s.json")
        self.site.down = True
        self.assertEqual(self.scan("漫畫甲", folder, book=book), (None, False))
        self.site.down = False
        self.assertEqual(self.scan("漫畫甲", folder, book=book), (None, True), "沒回應的不能記成沒有")

    def test_known_page_and_a_day_of_memory(self):
        folder, book = self.on_disk("漫畫甲", "第1話"), SourceBook(self.dir / "s.json")
        self.assertEqual(self.scan("改過的名稱", folder, self.url(2), book)[0].url, self.url(2), "知道主頁就不用再搜尋")
        self.assertEqual(self.site.searched, [])
        book.save()
        before = self.site.requests
        self.assertEqual(self.scan("改過的名稱", folder, book=SourceBook(self.dir / "s.json"))[0].latest, 5)
        self.assertEqual(self.site.requests, before, "一天內不用再問")
        with mock.patch("core.sources.time.time", lambda: 9e9):
            self.assertIsNone(SourceBook(self.dir / "s.json").get(folder, "fake"))


class MatchPageTest(BulkCase):
    def setUp(self):
        super().setUp()
        self.good = self.on_disk("漫畫甲", "第1話", "第2話", "第3話")
        self.poor = self.on_disk("漫畫乙", "第1話", "第8話", "第9話")
        self.none = self.on_disk("沒人知道的", "第1話")
        self.site.search = {"漫畫甲": [(2, "漫畫甲")], "漫畫乙": [(1, "漫畫乙")]}
        self.w._add_folders([self.good, self.poor, self.none])

    def dialog(self):
        d = RescanDialog(self.w, self.w._siteless(), "幫書架找網站", follow=True)
        d.show()
        self.addCleanup(d.close)
        return d

    def accept(self, d):
        d.accept()
        self.pump(lambda: d.result() == QDialog.Accepted)
        self.w._apply_sources(d.picked, d.plans, d.follow.isChecked(), d.looked)

    def sites(self):
        return {r["title"]: r["url"] for r in self.w.shelf.all()}

    def test_find_confirm_and_undo(self):
        w = self.w
        self.assertFalse(w.match_bar.isHidden())
        self.assertIn("3", w.match_label.full())
        before = {f: f.read_bytes() for f in (self.dir / "Comic").rglob("*.jpg")}
        d = self.dialog()
        self.pump(lambda: not d._scanners)
        self.assertEqual({r.title: d._cell(i, 1)[1:3] for i, r in enumerate(d.rows)},
                         {"漫畫甲": ("建議", False), "漫畫乙": ("對得上 1 / 3", True), "沒人知道的": ("", False)})
        self.assertEqual([r.title for r in d._changes()], ["漫畫甲"], "對得上九成以上的才先選")
        self.accept(d)
        self.assertEqual(self.sites(), {"漫畫甲": self.url(2), "漫畫乙": "", "沒人知道的": ""})
        self.assertEqual(self.bookmarks(), ["漫畫甲"])
        self.assertEqual([c.title for c in w.updates.new(self.url(2))], ["第5話", "第4話"], "硬碟上到第3話，後面的都算新的")
        self.assertEqual({f: f.read_bytes() for f in (self.dir / "Comic").rglob("*.jpg")}, before, "圖不能動")
        self.assertTrue(w.match_bar.isHidden(), "看過、沒有要換的，不要一直提醒")
        w.toast._on_undo()
        self.assertEqual((set(self.sites().values()), self.bookmarks()), ({""}, []))
        self.assertEqual(w.updates.new(self.url(2)), [])
        self.assertFalse(w.match_bar.isHidden())

    def test_without_bookmarks(self):
        d = self.dialog()
        self.pump(lambda: not d._scanners)
        d.follow.setChecked(False)
        self.accept(d)
        self.assertEqual((self.sites()["漫畫甲"], self.bookmarks()), (self.url(2), []))

    def test_matched_folders_are_recognised(self):
        w = self.w
        d = self.dialog()
        self.pump(lambda: not d._scanners)
        self.accept(d)
        self.parse(2)
        self.assertEqual(w._current_title, "漫畫甲")
        self.assertEqual([it.data(257) for it in w._chapter_items()], ["", "", "some", "some", "some"])
        self.assertEqual([it.text() for it in w._chapter_items() if it.isSelected()], ["第5話", "第4話"], "只幫忙選新的")

    def test_cancel_or_close_while_looking(self):
        w = self.w
        with mock.patch("engine.base.CHECK_SECOND", 60):
            d = self.dialog()
            self.pump(lambda: any(r.offers for r in d.rows))
            d.reject()
            self.assertEqual(set(self.sites().values()), {""})
            self.assertFalse(w.match_bar.isHidden(), "取消不算不用了")
            w.close()
        self.assertFalse(w.still_busy())

    def test_use_what_is_found_before_the_rest(self):
        self.w._set_speed("fake", checks=1)
        with mock.patch("engine.base.CHECK_SECOND", 60):
            d = self.dialog()
            self.pump(lambda: any(r.offers for r in d.rows))
            if not d._changes():                    # 先問到的那部對不齊：自己選
                d._choose(next(i for i, r in enumerate(d.rows) if r.offers), 1)
            self.accept(d)
        self.assertEqual(sum(bool(u) for u in self.sites().values()), 1)
        self.assertFalse(self.w.match_bar.isHidden(), "還沒找的那幾部，下次還會問")

    def test_no_thanks(self):
        w = self.w
        w._skip_matching()
        self.assertTrue(w.match_bar.isHidden())
        extra = self.on_disk("新加的", "第1話")
        w._add_folders([extra])
        self.assertIn("1", w.match_label.full(), "之後加入的還是會提醒")
        self.assertFalse(w.match_bar.isHidden())

    def test_silent_site_is_asked_again_next_time(self):
        self.site.down = True
        d = self.dialog()
        self.pump(lambda: not d._scanners)
        self.assertEqual({o for r in d.rows for o in r.offers.values()}, {SILENT})
        self.w._apply_sources([], [], True, d.looked)
        self.assertFalse(self.w.match_bar.isHidden())


class FollowTest(BulkCase):
    def test_chapters_after_the_newest_one_on_disk_are_new(self):
        from core.parser_engine import Chapter
        theirs = [Chapter(t, f"https://a/{i}") for i, t in enumerate(("第12話", "番外2", "第11話", "第10話", "第9話"))]
        book = UpdateBook(self.dir / "u.json")
        for have, new in ((["第9話", "010話"], ["第12話", "第11話"]), (["第12話"], []), (["第1卷"], []), ([], [])):
            book.forget("u")
            book.follow("u", theirs, have)
            self.assertEqual([c.title for c in book.new("u")], new, have)


class GrabTest(BulkCase):
    def setUp(self):
        super().setUp()
        w = self.w
        for n in (1, 2):
            self.parse(n)
            w._on_add_bookmark()
        w._close_comic()
        self.site.comics = {1: 4, 2: 7}
        w._on_check_clicked()
        self.pump(lambda: w._checker is None)

    def new(self, n):
        return [c.title for c in self.w.updates.new(self.url(n))]

    def test_grab_everything_new(self):
        w = self.w
        self.assertTrue(w.grab_btn.isEnabled())
        d = GrabDialog(w, w._new_jobs())
        self.assertEqual({j[0]: [c.title for c in j[1]] for j in d.chosen()}, {"漫畫1": ["第4話"], "漫畫2": ["第7話", "第6話"]})
        self.assertIn("3", d.ok_btn.text())
        w._grab(d.chosen())
        self.finish()
        self.assertEqual([[c.title for c in t.chapters] for t in w.dl.tasks], [["第6話", "第7話"], ["第4話"]], "一部裡面從比較舊的開始抓")
        self.assertEqual(sorted({h[0] for h in self.pages()}), [1004, 2006, 2007], "只抓新的")
        self.assertEqual((self.new(1), self.new(2), w.grab_btn.isEnabled()), ([], [], False))
        self.assertEqual({r["title"] for r in w.history.all()}, {"漫畫1", "漫畫2"})

    def test_unticked_ones_stay_new(self):
        w = self.w
        w._grab([j for j in w._new_jobs() if j[0] == "漫畫1"])
        self.finish()
        self.assertEqual((self.new(1), self.new(2)), ([], ["第7話", "第6話"]))

    def test_already_downloaded_ones_are_not_listed(self):
        w = self.w
        folder = self.dir / "Comic" / "漫畫1" / "第4話"
        folder.mkdir(parents=True)
        cs.mark_complete(folder, 1, f"{self.site.url}/c/1004")
        self.assertEqual([j[0] for j in w._new_jobs()], ["漫畫2"])
        self.assertEqual(self.new(1), [], "已經有了，提醒也收掉")

    def test_goes_to_the_folder_of_the_shelf(self):
        """換過網站或改過下載目錄的漫畫，要接著放在原本的資料夾。"""
        w = self.w
        (self.dir / "別的地方" / "漫畫1").mkdir(parents=True)
        w.shelf.change(self.url(1), path=str(self.dir / "別的地方" / "漫畫1"), title="我的漫畫")
        job = next(j for j in w._new_jobs() if j[2] == self.url(1))
        self.assertEqual((job[0], job[4]), ("我的漫畫", self.dir / "別的地方" / "漫畫1"))

    def test_disabled_site_is_left_alone(self):
        w = self.w
        w.registry.sites["fake"].enabled = False
        self.assertEqual(w._new_jobs(), [])
        self.assertEqual(self.new(1), ["第4話"], "網站打開後還會提醒")


del ManageCase, BulkCase
if __name__ == "__main__":
    unittest.main()
