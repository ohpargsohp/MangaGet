"""v25：網站順序、各網站同時抓、自動選網站、重掃來源換掉排隊中的下載、改名後接手舊資料。"""

import json
import time
import unittest
from unittest import mock

from PySide6.QtWidgets import QDialog, QMessageBox

from tests import test_manage
from tests.helper import JPG, Case, FakeSite, qt_app
from core import chapter_store as cs
from core import moving
from core.download_manager import SiteSpeed, TaskState
from core.parser_engine import Chapter
from core.shelf import record_id
from core.site_registry import SiteRegistry
from core.sources import Offer, choose
from gui import upgrade
from gui.rescan_dialog import RescanDialog
from gui.shelf import NEW_ROLE


def offer(key, latest, pairs=0, have=0):
    return Offer(key, key, [Chapter(f"第{n}話", f"{key}{n}") for n in range(latest, 0, -1)], [None] * pairs, have)


class ChooseTest(unittest.TestCase):
    def pick(self, *offers):
        best, passed = choose(list(offers))
        return best and best.cfg, passed and passed.cfg

    def test_latest_first_then_order(self):
        for offers, want in (
                ([offer("dm5", 90), offer("8comic", 87)], ("dm5", None)),
                ([offer("dm5", 176), offer("8comic", 261)], ("8comic", "dm5")),
                ([offer("dm5", 99), offer("8comic", 100)], ("dm5", None)),               # 差一話不算落後
                ([offer("dm5", 98), offer("8comic", 100)], ("8comic", "dm5")),
                ([offer("dm5", 50, 3, 40), offer("8comic", 40, 40, 40)], ("8comic", None)),    # 對不齊的不算
                ([offer("dm5", 50, 3, 40)], (None, None)),
                ([], (None, None))):
            self.assertEqual(self.pick(*offers), want, [(o.cfg, o.latest) for o in offers])

    def test_split_chapters_do_not_count_as_newer(self):
        split = Offer("b", "b", [Chapter(f"第{n}.{p}話", f"{n}{p}") for n in range(102, 0, -1) for p in (1, 2, 3)])
        self.assertEqual(split.latest, 102)
        self.assertEqual(self.pick(offer("a", 102), split), ("a", None), "拆成三段的話數多，但不是比較新")


class OrderTest(Case):
    def test_order_and_move(self):
        for key in ("8comic", "copymanga", "dm5", "goda", "mangabz", "manhua1234", "manhuagui", "mine"):
            (self.dir / f"{key}.yaml").write_text(f"name: {key}\n", encoding="utf-8")
        r = SiteRegistry(self.dir)
        r.load()
        keys = lambda: [c.key for c in r.all_sites()]      # noqa: E731
        self.assertEqual(keys(), ["dm5", "8comic", "mangabz", "copymanga", "manhuagui", "manhua1234", "goda", "mine"], "自己加的網站排最後")
        r.move("mine", -1)
        r.move("dm5", -1)
        self.assertEqual(keys(), ["dm5", "8comic", "mangabz", "copymanga", "manhuagui", "manhua1234", "mine", "goda"])
        r.load()
        self.assertEqual(keys()[6], "mine", "重新載入設定檔不會忘記順序")
        r.order = ["mangabz", "dm5"]               # 以前排過，那時還沒有後來的網站
        self.assertEqual(keys(), ["mangabz", "dm5", "8comic", "copymanga", "manhuagui", "manhua1234", "goda", "mine"], "新網站接在後面，照預設的先後")

    def test_dm5_and_mangabz_pages_are_different(self):
        self.assertFalse(cs._same_page("https://www.dm5.com/m194959/", "https://mangabz.com/m194959/"))
        self.assertTrue(cs._same_page("https://www.2025copy.com/comic/a/chapter/b", "http://www.2026copy.com/comic/a/chapter/b"))


class TwoSites(test_manage.ManageCase):
    """fake 有 /m/1、/m/2；big 是另一個網站，有 /m/11、/m/12，排在前面。"""

    def setUp(self):
        self.big = FakeSite()
        self.addCleanup(self.big.close)
        self.big.comics = {11: 5, 12: 2}
        super().setUp()

    def open(self):
        (self.dir / "sites" / "big.yaml").write_text(
            f"name: 大站\nurl_patterns: ['127.0.0.1:{self.big.server.server_port}/m/']\nlist_item: a\n"
            f"title_selector: h1\nimage_plugin: fakeplug\nbase_url: {self.big.url}\n", encoding="utf-8")
        (self.dir / "settings.json").write_text(json.dumps({
            "language": "zh", "auto_check": False, "site_order": ["big", "fake"],
            "site_speed": {"fake": {"rest": 0}, "big": {"rest": 0}}}), encoding="utf-8")
        p = mock.patch("core.by_name.PAUSE", 0.0)
        p.start()
        self.addCleanup(p.stop)
        w = super().open()
        w.download_root = self.dir / "Comic"
        return w

    def far(self, comic):
        return f"{self.big.url}/m/{comic}"

    def shelve(self, title, url, *on_disk, **more):
        folder = self.dir / "Comic" / title
        for c in on_disk:
            (folder / c).mkdir(parents=True)
            (folder / c / "001.jpg").write_bytes(JPG)
        cfg = self.w.registry.resolve(url) if url else None
        rec = {"title": title, "url": url, "site": cfg.name if cfg else "", "site_key": cfg.key if cfg else "",
               "path": str(folder), "time": "2026-12-01"} | more
        self.w.shelf.add(rec)
        return rec

    def rescan(self, recs=None, wait=True):
        d = RescanDialog(self.w, recs or self.w.shelf.all())
        d.show()
        self.addCleanup(d.close)
        if wait:
            self.pump(lambda: not d._scanners)
        return d

    def accept(self, d):
        d.accept()
        self.pump(lambda: d.result() == QDialog.Accepted, 30)
        self.w._apply_sources(d.picked, d.plans, d.follow.isChecked(), d.looked)

    def task(self, key, title, *numbers, comic=1, folder=None):
        w, site = self.w, {"fake": self.site, "big": self.big}[key]
        return w.dl.add_task(w.registry.sites[key], title, [Chapter(f"第{n}話", f"{site.url}/c/{comic * 1000 + n}") for n in numbers],
                             folder or self.dir / "Comic" / title, source_url=f"{site.url}/m/{comic}")


class ScheduleTest(TwoSites):
    def test_sites_run_together_and_each_has_its_own_seats(self):
        w = self.w
        for s in (self.site, self.big):
            s.rules = {(n, 1): "hang" for n in (1001, 2001, 3001, 11001)}
        a, b, c = (self.task("fake", t, 1, comic=n) for n, t in ((1, "甲"), (2, "乙"), (3, "丙")))
        d = self.task("big", "丁", 1, comic=11)
        w.dl.start_all()
        self.pump(lambda: a.state == d.state == TaskState.RUNNING)
        self.assertEqual((b.state, c.state), (TaskState.QUEUED,) * 2, "同一個網站一次一部，不同網站同時跑")
        self.assertIn("假站", w._cards[b.task_id].detail.full())
        w._set_speed("fake", comics=2)
        self.pump(lambda: b.state == TaskState.RUNNING)
        self.assertEqual(c.state, TaskState.QUEUED)
        w.dl.stop_task(c)
        self.assertEqual((c.state, c._submitted), (TaskState.STOPPED, False), "還沒輪到的，按停止馬上停")
        for s in (self.site, self.big):
            s.rules = {}
            s.release.set()
        self.finish()

    def test_two_tasks_never_write_the_same_chapter(self):
        folder = self.dir / "Comic" / "甲"
        self.site.rules = {(1001, 1): "hang"}
        a, b = self.task("fake", "甲", 1, folder=folder), self.task("big", "甲", 1, comic=11, folder=folder)
        self.w.dl.start_all()
        self.pump(lambda: a.state == TaskState.RUNNING)
        end = time.monotonic() + .3
        self.pump(lambda: time.monotonic() > end)
        self.assertEqual(b.state, TaskState.QUEUED)
        self.site.rules = {}
        self.site.release.set()
        self.finish()
        self.assertEqual((a.state, b.state), (TaskState.DONE,) * 2)

    def test_old_settings_get_the_default_seats(self):
        w = self.w
        self.assertEqual((w.dl.speed_of("fake").comics, w.dl.speed_of("dm5").comics), (1, 1))
        self.assertEqual(SiteSpeed(comics=99).clamped().comics, 4)


class RescanTest(TwoSites):
    def setUp(self):
        super().setUp()
        self.site.comics = {1: 5, 2: 9, 3: 3}
        self.site.search = {"漫甲": [(1, "漫甲")], "漫乙": [(2, "漫乙")], "漫丙": [(3, "漫丙")]}
        self.big.search = {"漫甲": [(11, "漫甲")], "漫乙": [(12, "漫乙")]}
        self.a = self.shelve("漫甲", self.url(1), "第1話", "第2話")
        self.b = self.shelve("漫乙", self.url(2), "第1話")
        self.c = self.shelve("漫丙", self.url(3), "第1話")

    def cells(self, d):
        return {r.title: [d._cell(i, c)[:2] for c in (1, 2)] for i, r in enumerate(d.rows)}

    def picks(self, d):
        return {r.title: r.pick for r in d.rows}

    def urls(self):
        return {r["title"]: r["url"] for r in self.w.shelf.all()}

    def test_suggestions(self):
        d = self.rescan()
        self.assertEqual(self.cells(d), {
            "漫甲": [("第 5 話", "建議"), ("第 5 話", "")],
            "漫乙": [("第 2 話", "少 7 話"), ("第 9 話", "建議")],
            "漫丙": [("沒有", ""), ("第 3 話", "建議")]})
        self.assertEqual(self.picks(d), {"漫甲": "big", "漫乙": "fake", "漫丙": "fake"})
        self.assertIn("1 部", d.ok_btn.text())
        d._bulk("")
        self.assertFalse(d.ok_btn.isEnabled())
        d._bulk("big")
        self.assertEqual(self.picks(d), {"漫甲": "big", "漫乙": "fake", "漫丙": "fake"}, "整批選時，比較舊的不跟著換")
        i = next(i for i, r in enumerate(d.rows) if r.title == "漫乙")
        d._choose(i, 1)
        self.assertEqual(self.picks(d)["漫乙"], "big", "自己點的就算比較舊也可以")
        d._set_show("diff")
        self.assertEqual([r.title for i, r in enumerate(d.rows) if not d.table.isRowHidden(i)], ["漫乙", "漫甲"])

    def test_choice_is_remembered(self):
        self.w.bookmarks.add({k: self.b[k] for k in ("title", "url", "site", "site_key", "time")})
        d = self.rescan()
        d._choose(next(i for i, r in enumerate(d.rows) if r.title == "漫乙"), 1)
        self.accept(d)
        self.assertEqual(self.urls(), {"漫甲": self.far(11), "漫乙": self.far(12), "漫丙": self.url(3)})
        self.assertEqual({r["title"]: r.get("pin") for r in self.w.shelf.all()}, {"漫甲": False, "漫乙": True, "漫丙": None})
        self.assertEqual([b["url"] for b in self.w.bookmarks.all()], [self.far(12)])
        d = self.rescan()
        self.assertEqual((self.picks(d)["漫乙"], d.rows[[r.title for r in d.rows].index("漫乙")].best), ("big", "fake"), "指定過的不自己換回去")
        d.reject()
        self.w.toast._on_undo()
        self.assertEqual(self.urls(), {"漫甲": self.url(1), "漫乙": self.url(2), "漫丙": self.url(3)})
        self.assertEqual([b["url"] for b in self.w.bookmarks.all()], [self.url(2)])

    def test_silent_site_does_not_push_a_change(self):
        self.site.down = True
        d = self.rescan()
        self.assertEqual(self.picks(d)["漫甲"], "fake", "不知道現在的網站是不是比較新，不要建議換掉")

    def test_one_page_is_not_given_to_two(self):
        self.shelve("同一部", self.far(11))
        d = self.rescan()
        self.assertEqual(self.cells(d)["漫甲"][0], ("書架上已有", ""))
        self.assertEqual(self.picks(d)["漫甲"], "fake")

    def test_slow_site_only_for_what_nobody_has(self):
        self.w.registry.sites["big"].page_interval = 0.01
        self.big.search["漫丙"] = [(11, "漫丙")]
        self.w.shelf.remove({self.url(3)})
        self.c = self.shelve("孤單的", "", "第1話")
        self.big.search["孤單的"] = [(12, "孤單的")]
        d = self.rescan()
        self.assertEqual({r.title for r in d.rows if "big" in r.offers}, {"孤單的"})
        self.assertIn("大站", d.slow.text())
        d.slow.setChecked(True)
        self.pump(lambda: not d._scanners)
        self.assertTrue(all("big" in r.offers for r in d.rows))

    def test_queued_and_running_downloads_follow(self):
        w = self.w
        self.site.rules = {(1004, 3): "hang"}
        run = self.task("fake", "漫甲", 4, 3, 5)                                   # 第4話抓到一半
        wait = self.task("fake", "漫乙", 2, 3, 4, comic=2)
        w.dl.start_all()
        self.pump(lambda: (1004, 3) in self.site.hits and (self.dir / "Comic/漫甲/第4話/001.jpg").exists())
        d = self.rescan()
        d._choose(next(i for i, r in enumerate(d.rows) if r.title == "漫乙"), 1)      # big 只到第 2 話
        self.assertIn("其中 2 部", d.hint.full())
        self.site.rules = {}
        d.accept()
        self.site.release.set()
        self.pump(lambda: d.result() == QDialog.Accepted, 30)
        w._apply_sources(d.picked, d.plans, False, d.looked)
        self.assertNotIn(run, w.dl.tasks)
        self.assertNotIn(wait, w.dl.tasks)
        self.assertEqual([(t.title, t.cfg.key, [c.title for c in t.chapters]) for t in w.dl.tasks],
                         [("漫乙", "big", ["第2話"]), ("漫乙", "fake", ["第3話", "第4話"]), ("漫甲", "big", ["第4話", "第3話", "第5話"])]
                         if w.dl.tasks[0].title == "漫乙" else
                         [("漫甲", "big", ["第4話", "第3話", "第5話"]), ("漫乙", "big", ["第2話"]), ("漫乙", "fake", ["第3話", "第4話"])])
        self.finish()
        self.assertEqual({t.state for t in w.dl.tasks}, {TaskState.DONE})
        folders = sorted(f.name for f in (self.dir / "Comic" / "漫甲").iterdir())
        self.assertEqual(folders, [f"第{n}話" for n in range(1, 6)], "抓到一半的接在同一個資料夾，不會多出一份")
        self.assertTrue(cs.from_same_page(self.dir / "Comic/漫甲/第4話", f"{self.big.url}/c/11004"), "不同網站的圖沒有混在一起")
        self.assertEqual({h[0] for h in self.big.hits if h[0] >= 1000}, {11003, 11004, 11005, 12002})

    def test_undo_puts_the_queue_back(self):
        w = self.w
        old = self.task("fake", "漫甲", 3, 4)
        d = self.rescan()
        self.accept(d)
        self.assertEqual([t.cfg.key for t in w.dl.tasks], ["big"])
        self.assertEqual(w.dl.tasks[0].state, TaskState.QUEUED, "本來沒有在抓的，換了也不要自己開始")
        w.toast._on_undo()
        self.assertEqual(w.dl.tasks, [old])
        self.assertEqual(self.urls()["漫甲"], self.url(1))

    def test_buttons_and_close_while_scanning(self):
        w = self.w
        with mock.patch.object(RescanDialog, "exec", lambda d: (d.reject(), 0)[1]):
            w.rescan_btn.click()
        self.pump(lambda: all(t.isFinished() for t in w._leftovers))
        d = self.rescan()
        before = self.site.requests
        d._again()
        self.pump(lambda: not d._scanners)
        self.assertGreater(self.site.requests, before, "全部重問，不用記住的結果")
        self.assertEqual({record_id(r.rec) for r in d.rows}, set(self.urls().values()))


class SearchPickTest(TwoSites):
    """搜尋結果：好幾個網站都有的合成一張封面，打開時自動挑網站。"""

    def setUp(self):
        super().setUp()
        self.site.comics = {1: 9, 2: 4}
        self.site.search = {"甲": [(1, "甲"), (2, "甲外傳")]}
        self.big.search = {"甲": [(11, "甲")]}

    def search(self, text):
        w = self.w
        w._search(text)
        self.pump(lambda: not w.searcher.waiting)
        return [w.result_wall.item(i).data(256) for i in range(w.result_wall.count())]

    def open_it(self, rec):
        w = self.w
        w._current_url = ""
        w._open_hit(rec)
        self.pump(lambda: w._current_url and w.parse_btn.isEnabled())

    def test_one_cover_and_the_newest_site_wins(self):
        w = self.w
        one, other = self.search("甲")
        self.assertEqual((one["title"], one["url"], one["site"]), ("甲", self.far(11), "大站 等 2 站"))
        self.assertEqual((other["title"], other["site"]), ("甲外傳", "假站"))
        self.open_it(one)
        self.assertEqual(w._current_url, self.url(1))
        self.assertIn("大站 只到第 5 話", w.info_label.text())
        self.big.comics[11] = 9
        self.open_it(one)
        self.assertEqual(w._current_url, self.far(11), "一樣新，用排前面的")
        self.assertIn("照你排的順序", w.info_label.text())
        self.assertEqual([t for t, _f in w._hit_menu(one)], ["用 大站 打開", "用 假站 打開"])

    def test_one_site_down_uses_the_other(self):
        one = self.search("甲")[0]
        self.big.down = True
        self.open_it(one)
        self.assertEqual(self.w._current_url, self.url(1))

    def test_shelf_keeps_its_own_site(self):
        self.shelve("甲", self.url(1))
        one = self.search("甲")[0]
        self.assertEqual(self.w.result_wall.item(0).data(NEW_ROLE), "已在書架")
        self.site.comics[1] = 2                     # 就算比較舊，也不要換掉
        self.open_it(one)
        self.assertEqual(self.w._current_url, self.url(1))

    def test_different_work_with_the_same_name(self):
        """名稱一樣、話完全對不起來的，不能因為話數多就換過去。"""
        one = self.search("甲")[0]
        with mock.patch("gui.parse_thread.match", return_value={}):
            self.open_it(one)
        self.assertEqual(self.w._current_url, self.far(11))


class OrderPageTest(TwoSites):
    def test_move_in_settings(self):
        w = self.w
        w._move_site("fake", -1)
        self.app.processEvents()
        self.assertEqual([c.key for c in w.registry.all_sites()][:2], ["fake", "big"])
        self.assertEqual(json.loads((self.dir / "settings.json").read_text("utf-8"))["site_order"][0], "fake")
        rows = [w.order_rows.itemAt(i).widget().objectName() for i in range(w.order_rows.count())]
        self.assertEqual(rows[:2], ["order_fake", "order_big"])


class MovingTest(Case):
    def setUp(self):
        super().setUp()
        self.app = qt_app()
        self.old, self.new = self.dir / "MangaKit_final", self.dir / "MangaGet"
        for d in (self.old / "sites", self.old / "cache" / "covers", self.new):
            d.mkdir(parents=True)
        for name, text in (("MangaKit.exe", "x"), ("settings.json", '{"language": "zh"}'), ("shelf.json", "[1]"),
                           ("sites/mine.yaml", "name: 我的"), ("cache/covers/a.png", "p")):
            (self.old / name).write_text(text, encoding="utf-8")

    def test_new_version_over_the_old_folder(self):
        (self.old / "MangaGet.exe").write_text("y")
        for n in ("mangakit.log", "mangakit.log.1", "mangakit_crash.log"):
            (self.old / n).write_text(n)
        self.assertIsNone(moving.find_old(self.old), "資料本來就在這裡")
        moving.rename_logs(self.old)
        self.assertTrue(moving.drop_old_exe(self.old))
        self.assertEqual({p.name for p in self.old.iterdir() if p.is_file()},
                         {"MangaGet.exe", "settings.json", "shelf.json", "mangaget.log", "mangaget.log.1", "mangaget_crash.log"})
        self.assertFalse(moving.drop_old_exe(self.old))

    def test_new_folder_next_to_the_old_one(self):
        self.assertEqual(moving.find_old(self.new), self.old)
        before = sorted(p for p in self.old.rglob("*"))
        with mock.patch("gui.upgrade.QMessageBox.question", return_value=QMessageBox.No):
            upgrade.offer_old_data(self.new, mock.Mock())
        self.assertEqual(list(self.new.iterdir()), [], "說不要就什麼都不做")
        with mock.patch("gui.upgrade.QMessageBox.question", return_value=QMessageBox.Yes) as asked:
            upgrade.offer_old_data(self.new, mock.Mock())
        self.assertIn("MangaKit_final", asked.call_args[0][2])
        self.assertEqual(json.loads((self.new / "settings.json").read_text("utf-8"))["download_root"], str(self.old / "Comic"),
                         "漫畫留在原本的地方")
        self.assertTrue((self.new / "sites" / "mine.yaml").exists() and (self.new / "cache" / "covers" / "a.png").exists())
        self.assertEqual(sorted(p for p in self.old.rglob("*") if p.name != ".lock"), before, "舊資料夾不能動")
        self.assertIsNone(moving.find_old(self.new), "有資料了，不再問")

    def test_unzipped_inside_the_old_folder(self):
        inside = self.old / "MangaGet"
        inside.mkdir()
        self.assertEqual(moving.find_old(inside), self.old)


if __name__ == "__main__":
    unittest.main()
