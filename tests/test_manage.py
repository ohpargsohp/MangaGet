"""書架管理、換網站追、整話換一站抓、只能開一個（v22）。"""

import json
import os
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from core import chapter_store as cs
from core import task_store
from core.chapters import chapter_key, match, newest_number, site_newest
from core.one_copy import OneCopy
from core.parser_engine import Chapter
from core.shelf import Shelf
from core.trash import why_not
from core.updates import UpdateBook
from tests.helper import JPG, ROOT, Case, picture
from tests.test_search import SearchCase

OTHER = JPG.replace(b"JFIF", b"JFXX")          # 另一個網站的圖：一樣完整，但看得出不是同一張


class MatchTest(unittest.TestCase):
    def test_same_chapter_written_differently(self):
        for a, b in (("第73话", "73話"), ("第073集", "第73话 烈海王"), ("第97.2话", "97.2話"), ("番外3", "番外第3話"),
                     ("第12话(上)", "第12話 上"), ("17卷", "第17卷"), ("Vol.3", "第3卷"), ("第5話 特別的一天", "5话"), ("第44话 试看", "44話"),
                     ("第038_1話", "第38.1话"), ("第002_1話 向著城鎮出發吧！（1）", "第2.1話"), ("第027_10話 試看版", "27.10話")):
            self.assertEqual(chapter_key(a), chapter_key(b), (a, b))

    def test_different_chapters_stay_apart(self):
        for a, b in (("第3卷", "第3话"), ("外传：第3话  莲华", "第3話"), ("第1卷附录", "第1卷"), ("006_小圖", "6話"),
                     ("第12话(上)", "第12话(下)"), ("動畫化2", "第2话"), ("第1話", "第10話"), ("第1话", "第1.5话"), ("第4.5話", "第45話"), ("第4_5話", "第45話"), ("第1.5卷附录", "第15卷附录")):
            self.assertNotEqual(chapter_key(a), chapter_key(b), (a, b))

    def test_match_refuses_to_guess(self):
        mine = ["第1话", "第2话", "第3话", "番外", "第5话 a", "第5话 b"]
        theirs = ["3話", "2話", "1話", "番外", "5話"]
        self.assertEqual(match(mine, theirs), {0: 2, 1: 1, 2: 0, 3: 3}, "兩個第5話分不出來，就都不對照")

    def test_point_is_not_dropped(self):
        self.assertEqual(match(["第4.5話"], ["第45話", "第4話"]), {})

    def test_comic_name_in_front(self):
        self.assertEqual(match(["鬼滅之刃 001集", "鬼滅之刃 番外006", "第171話 變化"], ["171話", "6話", "1話"], "鬼滅之刃"), {0: 2, 2: 0})
        self.assertEqual(match(["RE 001", "第012卷"], ["1话", "12话", "12卷"], "東京食屍鬼 Re"), {0: 0, 1: 2})
        self.assertEqual(match(["鬼滅之刃 171集", "第171話"], ["171話"], "鬼滅之刃"), {1: 0}, "已經對上的不會再給另一話")
        self.assertEqual(match(["外传：第3话"], ["第3話"], "范马刃牙"), {}, "不是漫畫名稱的前綴要留著")

    def test_newest(self):
        self.assertEqual(newest_number(["第1卷", "第72话", "外传：第99话", "第73話", "特别篇2"]), 73)
        self.assertEqual(newest_number(["序章"]), -1)

    def test_site_typo_is_not_the_newest(self):
        self.assertEqual(site_newest(["第12319話", "第329話", "第328話"]), 329)
        self.assertEqual(site_newest(["第1186話", "第1185話", "第1話"]), 1186)
        self.assertEqual(site_newest(["序章"]), -1)


class FolderTest(Case):
    def chapter(self, name, url="", pages=2, done=True):
        f = self.dir / name
        f.mkdir()
        for p in range(1, pages + 1):
            (f / f"{p:03d}.jpg").write_bytes(picture(p))
        if done:
            cs.mark_complete(f, pages, url)
        return f

    def test_linked_url_finds_the_old_folder(self):
        f = self.chapter("第1话", "https://a/m1/")
        cs.link(f, "https://b/c?ch=1")
        cs.link(f, "https://b/c?ch=1")
        self.assertEqual(cs.origin(f), {"url": "https://a/m1/", "also": ["https://b/c?ch=1"]})
        index = cs.FolderIndex(self.dir)
        for name, url in (("第1话", "https://a/m1/"), ("1話", "https://b/c?ch=1")):
            self.assertEqual(cs.quick_status(self.dir, name, url, index), "done")
            self.assertEqual(cs.pick_folder(self.dir, name, url, set(), index), f)
        self.assertTrue(cs.is_complete(f))
        self.assertEqual(cs.quick_status(self.dir, "1話", "https://b/c?ch=2", index), "")

    def test_marker_keeps_links_when_chapter_is_completed_later(self):
        f = self.chapter("第1话", done=False)
        cs.link(f, "https://b/b1", known_as="https://a/a1")
        self.assertTrue((f / cs.ORIGIN).exists())
        cs.mark_complete(f, 2, "https://b/b1")
        self.assertEqual(cs.origin(f), {"url": "https://b/b1", "also": ["https://a/a1"]})
        self.assertFalse((f / cs.ORIGIN).exists())

    def test_work_folder_never_mixes_two_sites(self):
        half = self.chapter("甲", done=False)
        self.assertEqual(cs.work_folder(half, "https://a/a1"), half, "v21 以前抓到一半的照舊接著補")
        cs.begin(half, "https://a/a1")
        self.assertEqual(cs.work_folder(half, "http://a.com/a1"), half, "同一頁")
        fresh = cs.work_folder(half, "https://b/b1")
        self.assertNotEqual(fresh, half)
        cs.begin(fresh, "https://b/b1")
        (fresh / "001.jpg").write_bytes(OTHER)
        self.assertTrue(cs.work_folder(half, "https://b/b1").exists(), "上次換到一半的接著用")
        self.assertFalse(cs.work_folder(half, "https://c/c1").exists(), "又改換第三個網站，之前的不能用")

    def test_unfinished_swap_is_invisible(self):
        self.chapter("第1話", "u")
        (self.dir / ("第1話" + cs.FRESH)).mkdir()
        self.assertEqual(cs.count_saved(self.dir), (1, 0))
        self.assertEqual([f.name for f in cs.chapter_folders(self.dir)], ["第1話"])

    def test_loose_images_count_as_one(self):
        (self.dir / "a.jpg").write_bytes(JPG)
        self.assertEqual(cs.count_saved(self.dir), (0, 1))


class TrashTest(Case):
    def test_folders_that_must_never_be_deleted(self):
        root = self.dir / "Comic"
        comic = root / "甲"
        comic.mkdir(parents=True)
        app = root / "MangaGet"
        app.mkdir()
        keep = [root, app]
        self.assertFalse(why_not(comic, keep))
        for bad in (root, self.dir, app, Path(comic.anchor), Path.home(), Path.home().parent, root / "沒有這個", Path("甲"), comic / ".."):
            self.assertTrue(why_not(bad, keep), bad)
        if hasattr(os, "symlink") and sys.platform != "win32":
            (root / "連結").symlink_to(comic)
            self.assertTrue(why_not(root / "連結", keep))


class ShelfStoreTest(Case):
    def shelf(self):
        return Shelf(self.dir / "shelf.json")

    def rec(self, n, **more):
        return {"title": f"T{n}", "url": f"u{n}", "path": str(self.dir / f"T{n}"), "time": f"2026-12-{n:02d}"} | more

    def test_first_run_moves_history_and_bookmarks(self):
        s = self.shelf()
        self.assertTrue(s.first_time)
        s.move_in([self.rec(3, chapters=9), self.rec(1)], [self.rec(3, time="2026-12-09"), self.rec(2)], lambda r: r["path"])
        self.assertEqual([r["title"] for r in s.all()], ["T3", "T2", "T1"])
        self.assertNotIn("chapters", s.all()[0])
        again = self.shelf()
        self.assertFalse(again.first_time)
        self.assertEqual(again.all(), s.all())

    def test_add_keeps_name_and_folder(self):
        s = self.shelf()
        s.add(self.rec(1))
        s.add({"title": "網站改名", "url": "u1", "path": "別的地方", "time": "2026-12-31"})
        self.assertEqual(s.all(), [self.rec(1, time="2026-12-31")])

    def test_remove_and_undo_keeps_order_and_newcomers(self):
        s = self.shelf()
        for n in (1, 2, 3, 4):
            s.add(self.rec(n))
        before = s.remove({"u2", "u3"})
        s.add(self.rec(5))
        s.remove({"u1"})
        s.put_back(before, {"u2", "u3"})
        self.assertEqual([r["title"] for r in s.all()], ["T5", "T4", "T3", "T2"], "復原的回到原位；之後移除的不會復活")

    def test_same_folder_is_added_once(self):
        s = self.shelf()
        s.add(self.rec(1))
        self.assertEqual(s.add_many([{"title": "T1", "url": "", "path": str(self.dir / "." / "T1")}]), [])


class MoveUpdatesTest(Case):
    def test_site_typo_does_not_hide_new_chapters(self):
        book = UpdateBook(self.dir / "typo.json")
        book.follow("a", [Chapter(t, f"/{t}") for t in ("第12319話", "第330話", "第329話")], ["第12319話", "第329話"])
        self.assertEqual([c.title for c in book.new("a")], ["第330話"])

    def test_only_later_chapters_are_new_after_a_switch(self):
        b = UpdateBook(self.dir / "u.json")
        b.seen("old", [Chapter(f"第{n}话", f"https://a/{n}") for n in (3, 2, 1)])
        before = b.move("old", "new", [Chapter(f"{n}話", f"https://b/b{n}") for n in (5, 4, 3, 2, 1)] + [Chapter("番外", "https://b/x")])
        self.assertEqual([c.title for c in b.new("new")], ["5話", "4話"])
        self.assertEqual(b.checked("old"), 0)
        b.put_back("old", before)
        self.assertEqual(b.comic_of("http://a.com/2"), "old")

    def test_failures_in_a_row(self):
        b = UpdateBook(self.dir / "u.json")
        for _ in range(3):
            b.fail("u", "HTTP 500")
        self.assertEqual(b.fails("u"), 3)
        b.record("u", [Chapter("1", "1")])
        self.assertEqual(b.fails("u"), 0)


class ManageCase(SearchCase):
    """假網站上有兩部同名漫畫：/m/1 和 /m/2，當成兩個網站。"""

    def setUp(self):
        super().setUp()
        (self.dir / "settings.json").write_text(
            '{"language": "zh", "auto_check": false, "site_speed": {"fake": {"rest": 0}}}', encoding="utf-8")
        (self.dir / "sites").mkdir()
        (self.dir / "sites" / "fake.yaml").write_text(
            f"name: 假站\nurl_patterns: ['127.0.0.1:{self.site.server.server_port}/m/']\nlist_item: a\n"
            f"title_selector: h1\nimage_plugin: fakeplug\nbase_url: {self.site.url}\n", encoding="utf-8")
        with open(self.dir / "plugins" / "fakeplug.py", "a", encoding="utf-8") as f:
            f.write(textwrap.dedent("""
                def resolve(gw, cfg, url):
                    from bs4 import BeautifulSoup
                    r = gw.get(url)
                    return [cfg.base_url + i["src"] for i in BeautifulSoup(r.text, "html.parser").select("img")]
                def comic_of(gw, cfg, url):
                    return f"{cfg.base_url}/m/{int(url.rsplit('/', 1)[1]) // 1000}" if "/c/" in url else ""
            """))
        self.site.comics = {1: 3, 2: 5}
        self.comic = self.dir / "Comic" / "漫畫1"
        self.bin = self.dir / "回收筒"
        self.bin.mkdir()
        for name in ("core.download_manager.to_trash", "engine.base.to_trash"):
            p = mock.patch(name, self.to_bin)
            p.start()
            self.addCleanup(p.stop)
        self.w = self.open()

    def to_bin(self, folder):
        Path(folder).rename(self.bin / f"{len(list(self.bin.iterdir()))}_{Path(folder).name}")
        return True

    def open(self):
        from gui.main_window import MainWindow
        w = MainWindow(self.dir)
        w.gw.policy.backoff_base = 0.01
        w.searcher.policy.backoff_base = 0.01
        w.show()
        self.addCleanup(w.close)
        return w

    def pump(self, done, seconds=15):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "等太久")
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()

    def url(self, comic):
        return f"{self.site.url}/m/{comic}"

    def parse(self, comic):
        w = self.w
        w._current_url = ""
        w._open_comic({"url": self.url(comic)})
        self.pump(lambda: w._current_url == self.url(comic) and w.parse_btn.isEnabled())

    def select(self, *titles):
        for it in self.w._chapter_items():
            it.setSelected(it.text() in titles)

    def finish(self):
        self.pump(lambda: self.w.dl.tasks and all(not t._submitted for t in self.w.dl.tasks))

    def pages(self):
        """抓過的漫畫頁。搜尋結果的封面（話數小於 1000）在背景載入，什麼時候到不一定，不能算進來。"""
        return [h for h in self.site.hits if h[0] >= 1000]

    def download(self, comic, *titles):
        self.parse(comic)
        self.select(*titles)
        self.w._on_download()
        self.finish()

    def titles(self):
        wall = self.w.shelf_wall
        return [wall.item(i).text() for i in range(wall.count())]

    def rec(self, comic=1):
        return self.w.shelf.get(self.url(comic))


class ShelfPageTest(ManageCase):
    def test_clearing_history_leaves_the_shelf(self):
        """v21：清空歷史，書架就整個空了。"""
        w = self.w
        self.download(1, "第1話")
        self.assertEqual((len(w.history.all()), self.titles()), (1, ["漫畫1"]))
        from PySide6.QtWidgets import QMessageBox
        with mock.patch("gui.main_window.QMessageBox.question", return_value=QMessageBox.Yes):
            w._on_clear_history()
        self.assertEqual((w.history.all(), self.titles()), ([], ["漫畫1"]))
        w.toast.btn.click()
        self.assertEqual(len(w.history.all()), 1, "可以復原")
        w._forget_history(w.history.all()[0])
        self.assertEqual((w.history.all(), len(self.titles())), ([], 1))

    def test_bookmark_puts_it_on_the_shelf_and_removing_asks_nothing_but_can_be_undone(self):
        w = self.w
        self.parse(1)
        w._on_add_bookmark()
        w._close_comic()
        w.url_input.clear()
        self.assertEqual(self.titles(), ["漫畫1"])
        w._unshelve([self.rec()])
        self.assertEqual((self.titles(), w.bookmarks.all(), w.updates.checked(self.url(1))), ([], [], 0))
        self.assertIn("檔案都還在", w.toast.words.text())
        w.toast.btn.click()
        self.assertEqual((self.titles(), len(w.bookmarks.all())), (["漫畫1"], 1))
        self.assertGreater(w.updates.checked(self.url(1)), 0)

    def fill(self):
        for n, title in ((1, "龍珠超"), (2, "刃牙道"), (3, "坂本 DAYS")):
            self.w.shelf.add({"title": title, "url": f"https://x/{n}", "path": str(self.dir / "Comic" / title), "time": f"2026-12-0{n}"})
        self.w._refresh_lists()

    def test_typing_filters_the_shelf_in_either_script(self):
        w = self.w
        self.fill()
        self.assertEqual(self.titles(), ["坂本 DAYS", "刃牙道", "龍珠超"])
        for text, want in (("龙珠", ["龍珠超"]), ("days", ["坂本 DAYS"]), ("沒有", []), ("https://a.com/x", ["坂本 DAYS", "刃牙道", "龍珠超"])):
            w.url_input.setText(text)
            self.assertEqual(self.titles(), want, text)
        w.url_input.clear()
        w._set_shelf_sort("name")
        self.assertEqual(len(self.titles()), 3)
        self.assertEqual(json.loads((self.dir / "settings.json").read_text("utf-8"))["shelf_sort"], "name")

    def test_manage_mode_picks_many(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        w, wall = self.w, self.w.shelf_wall
        self.fill()
        w.manage_btn.click()
        self.assertFalse(w.unshelve_btn.isEnabled())
        self.app.processEvents()
        for i in (0, 1, 2, 1):                          # 第二本點兩次：取消
            QTest.mouseClick(wall.viewport(), Qt.LeftButton, Qt.NoModifier, wall.visualItemRect(wall.item(i)).center())
        self.assertEqual([r["title"] for r in wall.picked()], ["坂本 DAYS", "龍珠超"])
        self.assertEqual(w.download_stack.currentIndex(), 0, "選的時候不會打開漫畫")
        w.unshelve_btn.click()
        self.assertEqual(self.titles(), ["刃牙道"])
        w._toggle_manage()
        self.assertTrue(w.manage_bar.isHidden())
        self.assertFalse(w.manage_btn.isHidden())

    def test_delete_files_goes_to_the_bin_only(self):
        w = self.w
        self.download(1, "第1話")
        rec = self.rec()
        w._do_trash([rec], unshelve=False)
        self.assertFalse(self.comic.exists())
        self.assertEqual(len(list(self.bin.iterdir())), 1)
        self.pump(lambda: w._shelf_note(self.rec()) == "還沒下載")
        self.assertEqual(self.titles(), ["漫畫1"], "可以只刪檔案，書架留著")
        with mock.patch("gui.shelf_page.QMessageBox.information") as box, mock.patch.object(w, "_do_trash") as do:
            w._trash([rec])
            box.assert_called_once()
            do.assert_not_called()

    def test_files_that_cannot_be_deleted_stay(self):
        w = self.w
        self.download(1, "第1話")
        with mock.patch("engine.base.to_trash", return_value=False), mock.patch("gui.shelf_page.QMessageBox.warning") as box:
            w._do_trash([self.rec()], unshelve=True)
        box.assert_called_once()
        self.assertTrue(self.comic.exists())
        self.assertEqual(self.titles(), ["漫畫1"], "沒刪成功就不能從書架消失")

    def test_downloading_comics_are_refused(self):
        w = self.w
        self.site.rules = {(1001, 1): "hang"}
        self.parse(1)
        self.select("第1話")
        w._on_download()
        with mock.patch("gui.shelf_page.QMessageBox.information") as box:
            w._unshelve([self.rec()])
            w._trash([self.rec()])
            w._switch_source(self.rec())
        self.assertEqual(box.call_count, 3)
        self.assertEqual(len(w.shelf.all()), 1)
        self.site.release.set()

    def test_add_from_disk_finds_the_comic_again(self):
        w = self.w
        self.download(1, "第1話", "第2話")
        w._unshelve([self.rec()])
        old = self.dir / "Comic" / "別的工具抓的" / "001"
        old.mkdir(parents=True)
        (old / "a.jpg").write_bytes(JPG)
        from gui.shelf_page import AddFolders
        w.download_root = self.dir / "Comic"
        dlg = AddFolders(w, w.download_root)
        self.pump(lambda: dlg.list.count() == 2)
        self.assertFalse(dlg.ok_btn.isEnabled())
        dlg.list.toggle_all()
        folders = dlg.chosen()
        dlg.close()
        with mock.patch("gui.shelf_page.LOOKUP_PAUSE", 0.0):
            w._add_folders(folders)
            self.pump(lambda: w._finder is None)
        got = {r["title"]: r["url"] for r in w.shelf.all()}
        self.assertEqual(got, {"漫畫1": self.url(1), "別的工具抓的": ""})
        self.assertIn("還不知道是哪個網站", w._shelf_note(w.shelf.by_folder(old.parent)))
        self.parse(1)
        self.assertEqual([w.chapter_grid.item(i).data(257) for i in range(3)], ["", "done", "done"], "認得出已經抓過的")
        dlg = AddFolders(w, w.download_root)
        self.pump(lambda: dlg.hint.full() == "這裡的漫畫都已經在書架上了。")
        dlg.close()


class SwitchTest(ManageCase):
    def dialog(self, **kw):
        from gui.source_dialog import SourceDialog
        self.site.search = {"漫画1": [(1, "漫畫1"), (2, "漫畫1")], "漫畫1": []}
        d = SourceDialog(self.w, "漫畫1", self.w._folder_of(self.rec()), skip_url=self.url(1), **kw)
        d.show()
        self.pump(lambda: not d.searcher.waiting)
        self.assertEqual([d.wall.item(i).data(256)["url"] for i in range(d.wall.count())], [self.url(2)], "不列出現在這個網站的")
        d.wall.open_comic.emit(d.wall.item(0).data(256))
        self.pump(lambda: d.ok_btn.isEnabled())
        return d

    def test_switch_does_not_download_again(self):
        w = self.w
        self.download(1, "第1話", "第2話")
        w._set_followed(self.rec(), True)
        self.pump(lambda: w._checker is None)
        d = self.dialog()
        self.assertIn("2 話對得上", d.result.text())
        self.assertIn("5 話", d.result.text())
        d.ok_btn.click()
        self.pump(lambda: d.picked is not None)
        w._apply_source(self.rec(), d.picked)
        self.assertIsNone(self.rec(1))
        self.assertEqual((self.rec(2)["title"], self.rec(2)["path"], self.rec(2)["was"]), ("漫畫1", str(self.comic), [self.url(1)]))
        self.assertEqual([b["url"] for b in w.bookmarks.all()], [self.url(2)])
        self.assertEqual([c.title for c in w.updates.new(self.url(2))], ["第5話", "第4話"], "舊網站沒有的才算新")

        self.parse(2)
        self.assertEqual(w._current_title, "漫畫1", "名稱和資料夾照舊")
        self.assertEqual([w.chapter_grid.item(i).data(257) for i in range(5)], ["", "", "", "done", "done"])
        before = len(self.pages())
        w.chapter_grid.selectAll()
        w._on_download()
        self.finish()
        self.assertEqual({h[0] for h in self.pages()[before:]}, {2003, 2004, 2005}, "已經有的兩話不重抓")
        self.assertEqual(cs.count_saved(self.comic), (5, 0))
        self.assertFalse((self.dir / "Comic" / "漫畫2").exists())

    def test_undo_switch(self):
        w = self.w
        self.download(1, "第1話")
        d = self.dialog()
        d.ok_btn.click()
        self.pump(lambda: d.picked is not None)
        w._apply_source(self.rec(), d.picked)
        w.toast.btn.click()
        self.assertEqual([r["url"] for r in w.shelf.all()], [self.url(1)])
        self.parse(1)
        self.assertEqual(w.chapter_grid.item(2).data(257), "done")

    def test_borrow_replaces_only_when_complete(self):
        """《龍珠超》第 53 話那種：同一站一直抓不齊，改抓另一站的。"""
        w = self.w
        self.site.rules = {(1002, 3): 500, (1002, 4): 500}
        self.download(1, "第1話", "第2話")
        broken = self.comic / "第2話"
        self.assertFalse(cs.is_complete(broken))
        kept = {f.name for f in broken.glob("*.jpg")}
        self.parse(1)
        self.select("第2話")
        chosen = [it.data(256) for it in w._chapter_items() if it.isSelected()]
        d = self.dialog(wanted=chosen)
        d.ok_btn.click()
        picked = d.picked

        self.site.rules[(2002, 5)] = 500                    # 新網站第一次也沒抓齊
        w._start_borrow(picked)
        self.finish()
        self.assertEqual({f.name for f in broken.glob("*.jpg")}, kept, "沒抓齊之前，舊的一張都不能動")
        self.assertEqual(list(self.bin.iterdir()), [])

        saved = task_store.dump(w.dl.tasks)                 # 關掉再開也記得是要換掉
        self.assertTrue(any(c[2:] == [True] for t in saved for c in t["chapters"]))
        self.site.rules.clear()
        before = len(self.pages())
        w.dl.start_task(w.dl.tasks[-1])
        self.finish()
        self.assertEqual(self.pages()[before:], [(2002, 5)], "接著補就好")
        self.assertTrue(cs.is_complete(broken))
        self.assertEqual(len(list(self.bin.iterdir())), 1)
        self.assertEqual(sorted(p.name for p in self.comic.iterdir()), ["第1話", "第2話"])
        self.parse(1)
        self.assertEqual([w.chapter_grid.item(i).data(257) for i in range(3)], ["", "done", "done"], "原本的網站也算抓過了")

    def test_borrow_also_replaces_a_finished_chapter(self):
        w = self.w
        self.download(1, "第1話")
        self.parse(1)
        self.select("第1話")
        d = self.dialog(wanted=[it.data(256) for it in w._chapter_items() if it.isSelected()])
        d.ok_btn.click()
        w._start_borrow(d.picked)
        self.finish()
        self.assertEqual(cs.origin(self.comic / "第1話")["url"], f"{self.site.url}/c/2001")
        before = len(self.pages())
        w.dl.tasks[-1].state = w.dl.tasks[-1].state.STOPPED
        w.dl.start_task(w.dl.tasks[-1])
        self.finish()
        self.assertEqual(len(self.pages()), before, "換過了就不會再換一次")

    def test_closing_while_the_dialog_waits_for_a_site(self):
        w = self.w
        self.download(1, "第1話")
        d = self.dialog()
        with mock.patch("gui.source_dialog.ParseThread.run", lambda s: time.sleep(0.6)):
            d._read({"title": "漫畫1", "url": self.url(2)})
            d.reject()
        self.assertTrue(w.still_busy())
        self.pump(lambda: not w.still_busy())


class OneCopyTest(Case):
    def test_second_one_is_refused_and_crash_leaves_no_trace(self):
        a, b = OneCopy(self.dir), OneCopy(self.dir)
        self.assertTrue(a.take())
        self.assertFalse(b.take())
        self.assertEqual(b.holder()[0], os.getpid())
        a._lock.unlock()
        code = (f"import sys,os;sys.path.insert(0,{str(ROOT)!r})\nfrom pathlib import Path\nfrom core.one_copy import OneCopy\n"
                f"c=OneCopy(Path({str(self.dir)!r}));print(c.take(),flush=True);os._exit(1)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertIn("True", out.stdout, out.stderr)
        self.assertTrue((self.dir / ".lock").exists(), "當掉的程式留下鎖檔")
        self.assertTrue(b.take(), "那個程式已經不在了，要能照常打開")
        b._lock.unlock()

    def test_computer_name_in_another_case_is_still_this_one(self):
        a, b = OneCopy(self.dir), OneCopy(self.dir)
        self.assertTrue(a.take())
        with mock.patch("core.one_copy.QSysInfo") as info:
            info.machineHostName.return_value = a.holder()[1].swapcase()
            self.assertFalse(b.take(), "Windows 兩個地方回報的大小寫不一樣")
            self.assertFalse(b.elsewhere())
        a._lock.unlock()

    def test_lock_that_cannot_be_deleted_means_in_use(self):
        (self.dir / ".lock").write_text(f"{os.getpid()}\npython\nOTHER-PC\n\n\n", encoding="utf-8")
        with mock.patch("core.one_copy.Path.unlink", side_effect=PermissionError):
            self.assertFalse(OneCopy(self.dir).take())

    def test_lock_left_by_another_computer(self):
        (self.dir / ".lock").write_text(f"{os.getpid()}\npython\nOTHER-PC\n\n\n", encoding="utf-8")
        c = OneCopy(self.dir)
        self.assertTrue(c.take())
        c._lock.unlock()


del SearchCase
if __name__ == "__main__":
    unittest.main()
