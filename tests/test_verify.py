"""核對頁數，和 AI 的換網站、CBZ、刪檔案、改設定、管理網站。用本機假網站，不開畫面。"""

import json
import os
import threading
import unittest
from dataclasses import replace
from unittest import mock

from tests.helper import JPG, Case, picture
from tests.test_manage import ManageCase
from core import chapter_store as cs
from core import mcp
from core.ai_desk import PERMITS
from core.ai_tools import NAMES, REMIND_KEY, TOOLS
from core.shelf import record_id
from core.site_registry import SiteConfig
from core.verify import VerifyBook, judge
from gui.site_editor import SiteEditor
from gui.verify_part import ShortDialog


class JudgeTest(Case):
    def test_judge(self):
        for whole, cut, site, want in (
                ({1, 2, 3}, set(), 3, "ok"), ({1, 2}, set(), 3, "short"), ({1, 3}, set(), 3, "short"), ({1, 2}, {3}, 3, "short"),
                ({1, 2, 3, 4}, set(), 3, "more"), ({1, 2, 3}, {4}, 3, "more"), ({1}, set(), 0, "lost")):
            self.assertEqual(judge(whole, cut, site), want, (whole, cut, site))

    def test_book(self):
        book = VerifyBook(self.dir / "c" / "v.json")
        book.put(self.dir / "甲", "short", 2, 3)
        book.put(self.dir / "乙", "short", 2, 3)
        book.put(self.dir / "乙", "ok", 3, 3)
        book.save()
        book = VerifyBook(self.dir / "c" / "v.json")
        self.assertEqual((book.get(self.dir / "甲", 2), book.get(self.dir / "甲", 3), book.get(self.dir / "乙", 3)), (("short", 3), None, None))
        (self.dir / "c" / "v.json").write_text("[1]", "utf-8")
        self.assertIsNone(VerifyBook(self.dir / "c" / "v.json").get(self.dir / "甲", 2))


class VerifyCase(ManageCase):
    def setUp(self):
        super().setUp()
        for name, how in (("core.verify.PAUSE", 0.0), ("engine.ai_manage.to_trash", self.to_bin)):
            p = mock.patch(name, how)
            p.start()
            self.addCleanup(p.stop)

    def loose(self, name, pages, comic="漫畫1", when=0, blank=False):
        """以前抓的，沒有標記。blank：每一頁都是同一張圖。"""
        f = self.dir / "Comic" / comic / name
        f.mkdir(parents=True, exist_ok=True)
        for p in pages:
            (f / f"{p:03}.jpg").write_bytes(JPG if blank else picture(p))
            if when:
                os.utime(f / f"{p:03}.jpg", (when, when))
        return f

    def shelve(self, comic=1):
        self.w.shelf.add({"title": f"漫畫{comic}", "url": self.url(comic), "site": "假站", "site_key": "fake",
                          "time": "2026-01-01 00:00:00", "path": str(self.dir / "Comic" / f"漫畫{comic}")})
        return self.rec(comic)

    def ask(self, name, **args):
        if not self.w._ai_on():
            self.w._set_ai(True)
        box = []
        threading.Thread(target=lambda: box.append(mcp.Window(self.dir).ask(name, args, "test")), daemon=True).start()
        self.pump(lambda: box)
        return box[0]

    def ok(self, name, **args):
        got = self.ask(name, **args)
        self.assertNotIn("error", got)
        return got["result"]

    def yes(self, name, **args):
        """一定會問的，按允許。"""
        got = self.ok(name, **args)
        self.assertEqual(got["status"], "waiting_for_user")
        r = self.w.desk.requests[got["request"]]
        self.w.desk.decide(r, True)
        return r.answer()

    def do(self, *permits):
        for p in permits:
            self.w._set_level(p, "do")


class VerifyTest(VerifyCase):
    def go(self):
        self.pump(lambda: not self.w._verifiers)

    def test_only_a_perfect_match_is_confirmed(self):
        w = self.w
        self.site.comics = {1: 5}
        good, short = self.loose("第1话", range(1, 6), when=1_600_000_000), self.loose("第2話", (1, 2, 4, 5))
        more, lost = self.loose("第3話", range(1, 8)), self.loose("特別篇", (1, 2))
        self.loose("空的", ())
        self.shelve()
        self.assertEqual(w._verify(w.shelf.all()), 1)
        self.assertEqual(w._verify(w.shelf.all()), 0, "一次只跑一輪")
        self.go()
        self.assertEqual([len(w._verify_with(k)) for k in ("ok", "short", "more", "lost")], [1, 1, 1, 1])
        self.assertEqual((cs.read_marker(good)["images"], cs.origin(good)["url"]), (5, f"{self.site.url}/c/1001"))
        self.assertEqual((good / cs.MARKER).stat().st_mtime, 1_600_000_000, "不然自動轉 CBZ 會把舊的全部當成新抓的")
        self.assertEqual([cs.read_marker(f) for f in (short, more, lost)], [None] * 3)
        self.assertEqual(self.pages(), [], "只問頁數，一張圖都不抓")
        self.assertEqual([b.isVisible() for b in (w.verify_stop_btn, w.verify_short_btn, w.verify_more_btn, w.verify_ok_btn)],
                         [False, True, True, True])

        asked = self.site.requests                          # 對不上的有記著，圖沒變就不再問一次頁數
        w._verify(w.shelf.all())
        self.go()
        self.assertEqual((self.site.requests - asked, len(w._verify_found)), (1, 3))

        w._verify_accept()
        self.assertEqual(cs.read_marker(more)["images"], 7)
        w.toast.btn.click()
        self.assertIsNone(cs.read_marker(more))

        tasks = w._verify_fix(w._verify_with("short"))      # 補在同一個資料夾，只抓少的那一頁
        self.finish()
        self.assertEqual((len(tasks), self.pages(), cs.is_complete(short)), (1, [(1002, 3)], True))
        self.assertEqual(len(list(self.comic.iterdir())), 5)
        w._verify_close()
        self.assertTrue(w.verify_bar.isHidden())

    def test_one_picture_on_every_page(self):
        w = self.w
        self.site.comics = {1: 3}
        same, half = self.loose("第1話", range(1, 6), blank=True), self.loose("第2話", (1, 2, 3), blank=True)
        (half / "004.jpg").write_bytes(picture(4))              # 4 頁有 3 頁一樣
        credits = self.loose("第3話", range(3, 6))
        for p in (1, 2):
            (credits / f"{p:03}.jpg").write_bytes(JPG)          # 只重複兩頁：空白頁、製作名單
        rec = self.shelve()
        w._verify(w.shelf.all())
        self.go()
        self.assertEqual({f.folder.name: (f.verdict, f.have, f.same) for f in w._verify_found},
                         {"第1話": ("same", 5, 5), "第2話": ("same", 4, 3), "第3話": ("ok", 5, 0)})
        self.assertIsNone(cs.read_marker(same))
        self.assertTrue(w.verify_short_btn.isVisible())
        r = self.ok("verify_chapters", action="result")["repeated_picture"]
        self.assertEqual((r["count"], {(c["id"], c["same_picture"]) for c in r["chapters"]}), (2, {(rec["url"], 3), (rec["url"], 5)}))
        self.assertEqual(self.ok("verify_chapters", action="repair")["status"], "nothing_to_do", "AI 的補頁不碰這種")
        self.assertEqual(len(ShortDialog(w, [("漫畫1", f) for f in w._verify_with("same")]).chosen()), 2)

        w._verify_fix(w._verify_with("same"))
        self.finish()
        self.assertEqual([cs.is_complete(f) for f in (same, half)], [True, True])
        self.assertEqual((same / "002.jpg").read_bytes(), picture(2))
        self.assertEqual(sorted(p.name for p in self.comic.iterdir()), ["第1話", "第2話", "第3話"])

    def test_stop_and_close(self):
        self.site.comics = {1: 30}
        for n in range(1, 31):
            self.loose(f"第{n}話", range(1, 6))
        self.shelve()
        with mock.patch("core.verify.PAUSE", 0.05):
            self.w._verify(self.w.shelf.all())
            self.pump(lambda: len(self.w._verify_found) > 2)
            self.w._verify_stop()
            self.go()
            self.assertLess(len(self.w._verify_found), 30)
            self.w._verify(self.w.shelf.all())
            self.pump(lambda: self.w._verify_found)
            self.w.close()
            self.pump(lambda: not self.w.still_busy())

    def test_dead_site(self):
        self.site.down = True
        self.loose("第1話", range(1, 6))
        self.shelve()
        self.w._verify(self.w.shelf.all())
        self.go()
        self.assertEqual(self.w._verify_found, [])
        self.assertTrue(self.w.verify_bar.isHidden())

    def test_ai(self):
        self.site.comics = {1: 3}
        self.loose("第1話", range(1, 6))
        self.loose("第2話", (1, 2))
        rec = self.shelve()
        r = self.ok("verify_chapters", action="start", ids=[rec["url"]])
        self.assertEqual((r["status"], r["manga"]), ("done", 1))
        self.go()
        r = self.ok("verify_chapters", action="result")
        self.assertEqual((r["status"], r["confirmed_complete"], r["pages_missing"][0]["chapters"]),
                         ("finished", 1, [{"chapter": "第2話", "pages_on_disk": 2, "pages_on_site": 5}]))
        r = self.ok("verify_chapters", action="repair")
        r = self.ok("get_status", tasks=[t["task"] for t in r["tasks"]], wait=10)
        self.assertEqual((r["finished"][0]["state"], r["finished"][0]["chapters"], cs.count_saved(self.comic)), ("done", "1/1", (2, 0)))
        self.assertEqual(self.ok("verify_chapters", action="stop")["status"], "nothing_to_do")
        self.assertIn("error", self.ask("verify_chapters", action="start", ids=["沒有"]))


class ManageTest(VerifyCase):
    """AI 的後半套工具。"""

    def test_defaults(self):
        w = self.w
        self.assertEqual({p: w.desk.level(p) for p in w.level_boxes}, {
            "view": "do", "download": "do", "tasks": "do", "shelf": "do", "cbz": "do",
            "source": "ask", "delete": "ask", "settings": "ask", "sites": "ask"})
        w._settings["ai"] = {"on": True, "allow": {"view": "do", "download": "do", "tasks": "do", "shelf": "do"}}
        self.assertEqual(w.desk.level("delete"), "ask", "v31 按過「全部直接做」的，新加的還是要先問")
        w._settings["ai"] = {}

    def test_result_says_which_chapter_failed(self):
        self.site.comics = {1: 2}
        self.site.rules = {(1002, 3): 500}
        t = self.ok("download", id=self.url(1), chapters=["missing"])["task"]
        r = self.ok("get_status", tasks=[t, 999], wait=20)
        self.assertEqual((r["downloads"][0]["state"], [f["chapter"] for f in r["downloads"][0]["failed"]], r["no_such_tasks"]),
                         ("incomplete", ["第2話"], [999]))
        self.assertIn("3", r["downloads"][0]["failed"][0]["reason"])

    def second_site(self):
        port = self.site.server.server_port
        for key, n, name in (("fake", 1, "假站"), ("other", 2, "別站")):
            (self.dir / "sites" / f"{key}.yaml").write_text(
                f"name: {name}\nurl_patterns: ['127.0.0.1:{port}/m/{n}$']\nlist_item: a\ntitle_selector: h1\n"
                f"image_plugin: fakeplug\nbase_url: {self.site.url}\n", "utf-8")
        self.w.registry.load()
        self.w.dl.set_speed("other", self.w.dl.speed_of("fake"))

    def test_fill_from_another_site(self):
        self.second_site()
        self.site.rules = {(1002, 3): 500}                  # 原本的網站第 2 話缺一張，也沒有第 4 話
        self.site.comics = {1: 3, 2: 5}
        self.download(1, "第1話", "第2話")
        self.site.search = {"漫畫1": [[2, "漫畫1"]]}
        with mock.patch("engine.ai_manage.can_search", return_value=True), \
                mock.patch("engine.ai_manage.same_title", side_effect=lambda gw, cfg, t: [mock.Mock(url=self.url(2), title=t)]):
            r = self.ok("find_other_sites", id=self.url(1))
        self.assertEqual([(f["source"], f["site"], f["latest"], f["can_move_whole_manga"], f["has_chapters_not_on_disk"]["numbers"]) for f in r["found"]],
                         [(self.url(2), "別站", "第5話", True, "3-5")])
        r = self.ok("use_other_site", id=self.url(1), source=self.url(2), chapters=["2", "4"])
        self.assertEqual((r["status"], len(self.w.dl.tasks)), ("waiting_for_user", 1), "預設要先問")
        q = self.w.desk.waiting()[0]
        self.assertEqual(q.lines, ["那邊的名稱：漫畫2", "第2話 ← 第2話", "第4話 ← 第4話"], "名稱不一樣要講")
        self.w.desk.decide(q, True)
        self.finish()
        self.assertEqual(self.ok("check_request", request=q.number)["queued"], ["第2話", "第4話"])
        self.assertEqual((cs.count_saved(self.comic), len(self.w.shelf.all())), ((3, 0), 1), "放在同一部裡面，書架不會多一部")
        self.assertEqual(self.rec()["url"], self.url(1))
        self.assertEqual(cs.origin(self.comic / "第2話")["url"], f"{self.site.url}/c/2002")

        self.do("source")
        self.w._ai_save(big=0)
        self.assertEqual(self.ok("use_other_site", id=self.url(1), source=self.url(2), chapters=["2"])["status"], "nothing_to_do")
        self.site.rules = {(2005, 1): "hang"}
        self.yes("use_other_site", id=self.url(1), source=self.url(2), chapters=["5"])       # 名稱不一樣，設成不限也要問
        self.pump(lambda: (2005, 1) in self.site.hits)
        self.site.release.set()
        self.finish()
        self.w.desk.undo(self.w.desk.rows()[0])
        self.assertIn("error", self.ask("use_other_site", id=self.url(1), source="https://example.com/x", chapters=["1"]))

    def test_every_tool_reminds_when_it_shows_site_text(self):
        """
        名稱裡放記號，22 個工具全部真的跑一遍：回答裡有網站寫的字（記號或話名），就一定要附提醒。
        加新工具時會先在最後一行停下來：在這裡跑一次，才看得出它會不會帶出網站的字。
        """
        w, mark, a = self.w, "ZQ記號", self.url(1)
        self.second_site()
        self.site.comics, self.site.names = {1: 3, 2: 5}, {1: mark, 2: mark}
        self.site.search = {t: [[1, mark], [2, mark]] for t in (mark, "ZQ记号")}
        self.comic = self.dir / "Comic" / mark
        self.do(*PERMITS)
        w._set_level("delete", "ask")           # 要問的，允許之後的結果從 check_request 看
        w._ai_save(big=0)
        shown, ran, bad = set(), set(), []

        def go(tool, **args) -> dict:
            got = self.ok(tool, **args)
            if got.get("status") == "waiting_for_user":
                r = w.desk.requests[got["request"]]
                w.desk.decide(r, True)
                got = go("check_request", request=r.number)
            ran.add(tool)
            text = json.dumps(got, ensure_ascii=False)
            if mark in text or "話" in text:
                shown.add(tool)
                if REMIND_KEY not in got:
                    bad.append((tool, args, text[:200]))
            return got

        go("search_manga", text=mark)
        go("download", id=a, chapters=["1", "2"])
        self.finish()
        self.loose("第3話", (1, 2), comic=mark)
        for tool, args in (("list_shelf", {}), ("get_manga", {"id": a}), ("get_status", {}), ("verify_chapters", {"action": "start"})):
            go(tool, **args)
        self.pump(lambda: not w._verifiers)
        go("verify_chapters", action="result")
        with mock.patch("engine.ai_manage.can_search", return_value=True), \
                mock.patch("engine.ai_manage.same_title", side_effect=lambda gw, cfg, t: [mock.Mock(url=self.url(2), title=t)]):
            go("find_other_sites", id=a)
        go("use_other_site", id=a, source=self.url(2), chapters=["4"])
        self.finish()

        go("edit_shelf", action="follow", ids=[a])
        go("check_new", ids=[a])
        self.pump(lambda: w._checker is None)
        for n, tool, args in ((4, "download_new", {}), (90, "review_new", {"action": "list"})):     # 先多一話；再突然多很多話，會先擋下來
            self.site.comics[1] = n
            w._start_check([a])                 # check_new 剛查過的不會再查
            self.pump(lambda: w._checker is None)
            go(tool, **args)
            self.finish()

        go("rescan_sources", action="start")
        self.pump(lambda: not w.rescan.scanning)
        go("rescan_sources", action="result")
        self.site.rules = {(1005, 1): "hang"}
        task = go("download", id=a, chapters=["5"])["task"]
        go("manage_downloads", action="remove", tasks=[task])
        self.site.release.set()
        self.finish()
        go("change_settings", cbz_folder=str(self.dir / "cbz"))
        go("convert_cbz", action="convert", ids=[a])
        self.pump(lambda: not w.maker.left())
        for tool, args in (("get_status", {}), ("get_settings", {}), ("check_health", {}), ("show_window", {}),
                           ("manage_sites", {"action": "disable", "site": "other"}), ("delete_files", {"ids": [a]})):
            go(tool, **args)
        self.assertEqual(bad, [], "這些回答有網站的字，卻沒有提醒。加進 core/ai_tools.py 的 SITE_WORDS")
        self.assertGreater(len(shown), 14, f"記號沒有真的出現，這個測試等於沒測：{sorted(shown)}")
        self.assertEqual(NAMES - ran, set(), "這些工具沒有跑到")

    def test_undo_leaves_no_empty_folder(self):
        self.second_site()
        self.site.comics = {1: 1, 2: 3}
        self.download(1, "第1話")
        self.do("source")
        self.w._ai_save(big=0)
        self.w.dl.set_total(1)
        self.site.rules = {(1, 1): "hang"}
        with mock.patch.object(self.w.dl, "start_task"):
            self.yes("use_other_site", id=self.url(1), source=self.url(2), chapters=["missing"])
        self.assertTrue((self.comic / "第3話").is_dir())
        self.w.desk.undo(self.w.desk.rows()[0])
        self.assertEqual([p.name for p in self.comic.iterdir()], ["第1話"])

    def test_move_whole_manga(self):
        self.second_site()
        self.site.comics = {1: 3, 2: 5}
        self.download(1, "第1話", "第2話")
        self.do("source")
        self.w._ai_save(big=0)
        r = self.yes("use_other_site", id=self.url(1), source=self.url(2))
        self.assertEqual((r["now_from"], [s["url"] for s in self.w.shelf.all()]), ("別站", [self.url(2)]))
        self.pump(lambda: not self.w.still_busy())
        self.assertEqual(self.ok("get_manga", id=self.url(2))["downloaded"], 2, "已經有的不會重抓")
        self.w.desk.undo(self.w.desk.rows()[1])
        self.assertEqual([s["url"] for s in self.w.shelf.all()], [self.url(1)])

    def test_cbz(self):
        self.site.comics = {1: 3}
        self.download(1, "第1話", "第2話")
        self.assertIn("No folder", self.ask("convert_cbz", action="convert", ids=[self.url(1)])["error"])
        self.do("settings")
        self.yes("change_settings", cbz_folder=str(self.dir / "cbz"))
        self.assertEqual(self.ok("convert_cbz", action="convert", ids=[self.url(1)])["chapters"], 2)
        self.pump(lambda: self.w.maker.left() == 0 and self.w.maker.made == 2)
        self.assertEqual(self.ok("get_status")["cbz"], {"waiting": 0, "converted": 2})
        self.assertEqual(self.ok("get_manga", id=self.url(1))["cbz"], {"converted": 2})
        self.assertEqual(self.ok("convert_cbz", action="convert", ids=[self.url(1)])["status"], "nothing_to_do")
        self.assertIn("note", self.ok("convert_cbz", action="auto_on", ids=[self.url(1)]))
        self.assertTrue(self.w.cbz.auto(str(os.path.normcase(self.comic))))
        self.assertEqual(self.ok("convert_cbz", action="stop")["status"], "nothing_to_do")

    def test_delete(self):
        w = self.w
        self.site.comics = {1: 1}
        self.download(1, "第1話")
        r = self.ok("delete_files", ids=[self.url(1)])
        self.assertEqual((r["status"], self.comic.is_dir()), ("waiting_for_user", True))
        w.desk.decide(w.desk.waiting()[0], False)
        self.assertTrue(self.comic.is_dir())
        self.do("delete")
        with mock.patch("engine.base.to_trash", return_value=False):
            self.assertIn("Nothing was deleted", self.ask("delete_files", ids=[self.url(1)])["error"])
        self.assertEqual((self.comic.is_dir(), len(w.shelf.all())), (True, 1))
        self.assertEqual(self.ok("delete_files", ids=[self.url(1)], keep_on_shelf=True)["moved_to_recycle_bin"], ["漫畫1"])
        self.assertEqual((self.comic.exists(), len(w.shelf.all()), len(list(self.bin.iterdir()))), (False, 1, 1))
        self.assertEqual(self.ok("delete_files", ids=[self.url(1)])["status"], "nothing_to_do")

        for n in range(6):                                  # 一次太多部，設成直接做也要問
            self.loose("第1話", (1,), comic=f"部{n}")
            w.shelf.add({"title": f"部{n}", "url": "", "path": str(self.dir / "Comic" / f"部{n}"), "time": "2026"})
        ids = [record_id(r) for r in w.shelf.all() if r["title"].startswith("部")]
        self.assertEqual(self.ok("delete_files", ids=ids)["status"], "waiting_for_user")
        self.assertEqual(self.ok("delete_files", ids=ids[:4])["status"], "done")
        self.assertEqual(self.ok("delete_files", ids=ids[4:])["status"], "waiting_for_user", "分批也一樣")

        w.shelf.add({"title": "壞掉的紀錄", "url": "", "path": str(self.dir / "Comic"), "time": "2026"})   # 指到整個下載位置
        self.assertEqual(self.ok("delete_files", ids=["壞掉的紀錄"])["status"], "nothing_to_do")
        self.assertIn("not on the shelf", self.ask("delete_files", ids=[self.url(2)])["error"])
        self.assertTrue((self.dir / "Comic").is_dir())

    def test_delete_waits_for_downloads(self):
        self.site.comics = {1: 1}
        self.site.rules = {(1001, 2): "hang"}
        self.do("delete")
        self.ok("download", id=self.url(1), chapters=["1"])
        self.pump(lambda: (1001, 2) in self.site.hits)
        self.assertIn("downloading", self.ask("delete_files", ids=[self.url(1)])["error"])
        self.site.release.set()

    def test_settings(self):
        w = self.w
        w._go(7)
        self.assertEqual(self.ok("change_settings", theme="dark")["status"], "waiting_for_user")
        self.assertEqual(w.desk.waiting()[0].lines, ["外觀：跟隨系統 → 深色"])
        w.desk.decide(w.desk.waiting()[0], False)
        self.do("settings")
        before = self.ok("get_settings")
        r = self.yes("change_settings", theme="dark", downloads_at_once=99, download_order="newest_first", check_bookmarks_automatically=True,
                    download_folder=str(self.dir / "新的"), site_speed={"site": "fake", "images_at_once": 999, "rest_seconds": 5})
        self.assertEqual(len(r["changed"]), 6)
        now = self.ok("get_settings")
        self.assertEqual((now["settings"]["downloads_at_once"], now["sites_in_order"][0]["speed"]["images_at_once"],
                          now["sites_in_order"][0]["speed"]["rest_seconds"]), (8, 16, 5), "超過上限的收到上限")
        self.assertEqual((w.pages.currentIndex(), w.pages.count(), w.settings_root_label.toolTip() or str(self.dir / "新的")),
                         (7, 8, str(self.dir / "新的")))
        w.desk.undo(next(r for r in w.desk.rows() if r["state"] == "done"))
        after = self.ok("get_settings")
        self.assertEqual(after, before)
        self.assertIn("one of: system, light, dark", self.ask("change_settings", theme="粉紅")["error"])
        for bad in ("相對", "\\\\server\\share", "//server/share", str(self.dir / ".." / "x")):
            self.assertIn("error", self.ask("change_settings", download_folder=bad), bad)
        self.assertIn('has no "ai"', self.ask("change_settings", ai={"allow": {}})["error"], "權限不是 AI 能改的")

    def test_only_the_user_confirms_the_age(self):
        """「自動確認年齡」只有使用者在視窗裡能開。AI 和指令都沒有路。"""
        w = self.w
        self.do("settings", "sites")
        for args in ({"adult_sites": ["manhuagui"]}, {"site_speed": {"site": "fake", "_adult": True}}):
            self.assertIn("has no", self.ask("change_settings", **args)["error"])
        for field in ("_adult", "adult"):
            self.assertIn("has no", self.ask("manage_sites", action="edit", site="fake", fields={field: "true"})["error"])
        self.assertNotIn("adult", json.dumps(TOOLS))
        w._set_adult("fake", True)
        self.assertEqual((w.registry.sites["fake"]._adult, w._settings["adult_sites"]), (True, ["fake"]))
        w.registry.load()
        self.assertTrue(w.registry.sites["fake"]._adult, "重新載入網站也要記得")
        w.registry.save(w.registry.sites["fake"])
        self.assertNotIn("adult", (self.dir / "sites" / "fake.yaml").read_text("utf-8"), "網站設定檔會分享給別人，不能寫進去")
        w._set_adult("fake", False)
        self.assertEqual((w.registry.sites["fake"]._adult, w._settings["adult_sites"]), (False, []))

    def test_failed_setting_changes_nothing(self):
        self.do("settings")
        (self.dir / "檔案").write_text("x")
        got = self.yes("change_settings", theme="dark", download_folder=str(self.dir / "檔案"))
        self.assertIn("error", got)
        self.assertEqual(self.ok("get_settings")["settings"]["theme"], "system", "一項不成就全部不改")

    def later(self, name, **args):
        """先問著，還沒按。回傳那一件。"""
        return self.w.desk.requests[self.ok(name, **args)["request"]]

    def test_your_own_change_is_not_overwritten(self):
        """AI 問了之後使用者自己先改了同一項，回頭才按允許：不能蓋掉他剛改的。"""
        w = self.w
        r = self.later("change_settings", theme="dark", notify_when_all_done=False)
        w._set_theme("light")
        w.desk.decide(r, True)
        self.assertEqual((r.state, w._settings["theme"], w._settings.get("notify", True)), ("failed", "light", True), "一項不合，全部不做")
        self.assertIn("after the question was asked", r.answer()["error"])
        r = self.later("change_settings", theme="dark")
        w._set_notify(False)
        w.desk.decide(r, True)
        self.assertEqual((r.state, w._settings["theme"]), ("done", "dark"), "改的是別項，照做")

    def test_your_own_site_change_is_not_overwritten(self):
        w, file = self.w, self.dir / "sites" / "fake.yaml"
        for args in ({"action": "edit", "fields": {"name": "AI 改的"}}, {"action": "disable"}, {"action": "delete"}):
            with self.subTest(args["action"]):
                r = self.later("manage_sites", site="fake", **args)
                w.registry.save(replace(w.registry.sites["fake"], page_interval=len(args) + len(args["action"])))
                mine = file.read_text("utf-8")
                w.desk.decide(r, True)
                self.assertEqual((r.state, file.read_text("utf-8")), ("failed", mine))
        new = {"name": "新站", "url_patterns": [r"new\.example\.com/"], "base_url": "https://new.example.com", "list_item": "a"}
        r = self.later("manage_sites", action="add", site="new-1", fields=new)
        w.registry.sites["new-1"] = mine = SiteConfig.from_dict("new-1", new | {"name": "我自己加的"})
        w.registry.save(mine)
        w.desk.decide(r, True)
        self.assertEqual((r.state, w.registry.sites["new-1"].name), ("failed", "我自己加的"))

    def test_age_setting_survives_site_changes(self):
        """按「進階…」再確定、AI 改網站、復原，都不能把使用者開的「自動確認年齡」關掉，也不能替他打開。"""
        w = self.w
        self.do("sites")
        for on in (True, False):
            w._set_adult("fake", on)

            def now():
                return w.registry.sites["fake"]._adult
            cfg = SiteEditor(w.registry.sites["fake"], parent=w).result_config()
            w.registry.sites["fake"] = cfg
            w.registry.save(cfg)
            self.assertEqual(now(), on, "進階…")
            self.ok("manage_sites", action="edit", site="fake", fields={"name": f"改名{on}"})
            self.assertEqual(now(), on, "AI 改的")
            w.desk.undo(w.desk.rows()[0])
            self.assertEqual(now(), on, "復原")

    def test_sites(self):
        w = self.w
        self.do("sites", "settings")
        new = {"name": "新站", "url_patterns": [r"new\.example\.com/"], "base_url": "https://new.example.com", "list_item": "a"}
        self.assertEqual(self.ok("manage_sites", action="add", site="new-1", fields=new)["status"], "done")
        self.assertEqual(w.registry.resolve("https://new.example.com/x").key, "new-1")
        self.assertEqual(self.ok("change_settings", site_order=["new-1"])["changed"], ["網站順序：假站, 新站 → 新站, 假站"])
        for key in ("../x", "con", "A", "", "a/b", "a.b"):
            self.assertIn("error", self.ask("manage_sites", action="add", site=key, fields=new), key)
        for bad in ({"url_patterns": ["("]}, {"url_patterns": [".*"]}, {"url_patterns": ["http"]}, {"url_patterns": []}, {"image_plugin": "os"},
                    {"image_plugin": "../x"}, {"base_url": "file:///c"}, {"list_mode": "x"}, {"http": {}}, {"name": ""}, {"page_interval": -1}):
            self.assertIn("error", self.ask("manage_sites", action="add", site="new-2", fields=new | bad), bad)
        self.assertFalse((self.dir / "sites" / "new-2.yaml").exists())

        text = (self.dir / "sites" / "fake.yaml").read_text("utf-8")
        self.ok("manage_sites", action="edit", site="fake", fields={"name": "改名"})
        self.assertEqual((w.registry.sites["fake"].name, w.registry.sites["fake"].list_item), ("改名", "a"), "沒提到的要留著")
        w.desk.undo(w.desk.rows()[0])
        self.assertEqual(((self.dir / "sites" / "fake.yaml").read_text("utf-8"), w.registry.sites["fake"].name), (text, "假站"))
        self.ok("manage_sites", action="disable", site="fake")
        self.assertFalse(w.registry.sites["fake"].enabled)
        self.ok("manage_sites", action="delete", site="fake")
        self.assertFalse((self.dir / "sites" / "fake.yaml").exists())
        self.assertEqual(len(list(self.bin.iterdir())), 1)
        w.desk.undo(w.desk.rows()[0])
        self.assertFalse(w.registry.sites["fake"].enabled, "回到刪掉之前，關著的還是關著")
        self.assertEqual(self.ok("get_settings", site="fake")["site"]["list_item"], "a")


for _cls in (VerifyTest, ManageTest):
    for _name in [n for n in dir(ManageCase) if n.startswith("test_") and n not in _cls.__dict__]:
        setattr(_cls, _name, None)

if __name__ == "__main__":
    unittest.main()
