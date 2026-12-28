"""分流、估時間、每個網站各抓各的、總共幾部"""

import json
import time
import unittest
from unittest import mock

from PySide6.QtWidgets import QDialog, QLabel

from core import notify
from core.download_manager import TaskState
from core.parser_engine import Chapter
from core.planner import Lane, Load, Pace, estimate, fastest_first, share
from gui.main_window import PAGE_SITES
from tests.helper import Case
from tests.test_sources import TwoSites

LANES = {"dm5": Lane(2), "8comic": Lane(6), "mangabz": Lane(7)}
ALL = ("dm5", "8comic", "mangabz")


class ShareTest(unittest.TestCase):
    def total(self, loads, where):
        out = dict.fromkeys(LANES, 0)
        for x in loads:
            out[where[x.id]] += x.chapters
        return out

    def test_fast_site_gets_more(self):
        loads = [Load(i, 10, ALL, "8comic") for i in range(30)]
        got = self.total(loads, share(loads, [], LANES, 3))
        self.assertEqual(sum(got.values()), 300)
        self.assertGreater(got["dm5"], got["8comic"])
        self.assertGreaterEqual(got["8comic"], got["mangabz"])
        self.assertGreater(got["mangabz"], 0)
        seconds = estimate([(k, n) for k, n in got.items()], LANES, 3)
        self.assertLess(seconds, 300 / 3 * 7 * .7, "比照話數平均分快很多")

    def test_work_that_cannot_move_counts(self):
        loads = [Load(i, 10, ("dm5", "8comic")) for i in range(4)]
        self.assertEqual(set(share(loads, [("8comic", 200)], LANES, 3).values()), {"dm5"}, "8comic 已經很忙，不要再給它")

    def test_stays_put_when_it_is_not_slower(self):
        loads = [Load("a", 5, ALL, "mangabz"), Load("b", 200, ("8comic",), "8comic")]
        self.assertEqual(share(loads, [], LANES, 3), {"a": "mangabz", "b": "8comic"})

    def test_estimate(self):
        self.assertEqual(estimate([], LANES, 3), 0)
        q = [("dm5", 10), ("dm5", 10), ("8comic", 10)]
        self.assertEqual(estimate(q, LANES, 3), 60)
        self.assertEqual(estimate(q, LANES, 1), 100)
        self.assertEqual(estimate(q, LANES, 0), 60)
        self.assertEqual(estimate(q[:2], LANES | {"dm5": Lane(2, 2)}, 3), 20)


class PaceTest(Case):
    def test_learns_and_survives_a_broken_file(self):
        path = self.dir / "cache" / "pace.json"
        p = Pace(path)
        usual = p.of("8comic")
        for _ in range(60):
            p.learn("8comic", 9)
        p.learn("8comic", 9999)
        self.assertLess(usual, p.of("8comic"))
        self.assertLess(p.of("8comic"), 11, "網站忙線那一話不會讓平均大亂")
        p.save()
        self.assertAlmostEqual(Pace(path).of("8comic"), p.of("8comic"), 1)
        path.write_text(json.dumps({"8comic": ["x", 1], "dm5": [0, 3], "mangabz": 5}), encoding="utf-8")
        self.assertEqual(Pace(path).of("8comic"), usual)


    def test_rating(self):
        path = self.dir / "cache" / "pace.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"dm5": [1.6, 40]}), encoding="utf-8")         # v40 以前的檔案，沒有記一張圖幾秒
        p = Pace(path)
        self.assertEqual((p.of("dm5"), p.rate("dm5").level), (1.6, "few"))
        for site, seconds, images in (("dm5", 1, 20), ("8comic", 4, 18), ("mangabz", 5.3, 14)):
            for i in range(10):
                self.assertEqual(p.rate(site).level, "few", f"{site} 才抓 {i} 話")
                p.learn(site, seconds, images)
        self.assertEqual([p.rate(s).level for s in ("dm5", "8comic", "mangabz")], ["fast", "fine", "slow"])
        self.assertAlmostEqual(p.rate("mangabz").seconds, 5.3 / 14)
        p.learn("copymanga", 1, 20)
        self.assertEqual((p.rate("copymanga", 10).level, p.rate("copymanga", 10).seconds), ("told", 10))
        p.save()
        again = Pace(path)
        self.assertEqual([again.rate(s).level for s in ("dm5", "8comic", "mangabz")], ["fast", "fine", "slow"])
        keys = ["copymanga", "new", "mangabz", "other", "8comic", "dm5"]
        rates = {k: again.rate(k, 10 if k == "copymanga" else 0) for k in keys}
        self.assertEqual(fastest_first(keys, rates), ["dm5", "8comic", "mangabz", "new", "other", "copymanga"])


    def test_rating_does_not_depend_on_which_manga(self):
        """同一個網站、同樣快：抓張數少的漫畫，不能就被說成比較慢。"""
        p, short, long = Pace(), (8, 12, 18), (40, 55, 70)
        for i in range(30):
            for site, pages in (("few_pages", short), ("many_pages", long)):
                n = pages[i % 3]
                p.learn(site, 0.7 + 0.1 * n, n)
        a, b = p.rate("few_pages"), p.rate("many_pages")
        self.assertAlmostEqual(a.seconds, (0.7 + 0.1 * 20) / 20, 3)
        self.assertAlmostEqual(a.seconds, b.seconds, 3)
        for _ in range(12):
            p.learn("same", 2, 10)                      # 每話張數都一樣，分不出固定的時間，照比例
        self.assertAlmostEqual(p.rate("same").seconds, 0.2)


class SpeedShownTest(TwoSites):
    def learn(self, w):
        for _ in range(10):
            w.dl.pace.learn("fake", 1, 20)
            w.dl.pace.learn("big", 8, 20)

    def test_sort_by_speed_only_when_asked(self):
        w = self.w
        w._go(PAGE_SITES)
        w._on_order_by_speed()
        self.assertEqual([c.key for c in w.registry.all_sites()][:2], ["big", "fake"], "還沒量夠，不能亂排")
        self.learn(w)
        w._go(PAGE_SITES)
        self.assertEqual([c.key for c in w.registry.all_sites()][:2], ["big", "fake"], "量到了也不能自己改順序")
        words = [x.text() for x in w.findChildren(QLabel)]
        self.assertTrue({"快", "慢"} <= set(words), "左邊就看得到快不快")
        for key, text in (("fake", "快　一張圖 0.05 秒"), ("big", "慢　一張圖 0.40 秒")):
            w._show_site(key)
            self.assertIn(text, [x.text() for x in w.pages.widget(PAGE_SITES).findChildren(QLabel)])
        w._on_order_by_speed()
        self.assertEqual([c.key for c in w.registry.all_sites()][:2], ["fake", "big"])
        w.toast._on_undo()
        self.assertEqual([c.key for c in w.registry.all_sites()][:2], ["big", "fake"])
        self.assertEqual(w._settings["site_order"][:2], ["big", "fake"])

    def test_ai_sees_speed_and_time_left(self):
        w = self.w
        w.ai.ui = lambda fn: fn()
        self.learn(w)
        w.registry.sites["fake"].page_interval = 10
        got = w._ai_status({}, "")
        self.assertEqual(got["measured_speed"], {"假站": "asks for 10 seconds between pages", "大站": "slow, about 0.40 s per picture"})
        w.registry.sites["fake"].page_interval = 0
        t = w.dl.add_task(w.registry.sites["fake"], "甲", [Chapter(f"{n}話", f"{self.site.url}/c/{n}") for n in range(1, 101)], self.dir)
        self.assertNotIn("about_minutes_left", w._ai_status({}, "")["downloads"][0])
        t.state, t.todo = TaskState.RUNNING, 100
        w._refresh_tasks()
        want = round(w.dl.seconds_left(t) / 60)
        self.assertEqual(w._ai_status({}, "")["downloads"][0]["about_minutes_left"], want)
        self.assertEqual(w._cards[t.task_id].time.text(), f"大約還要 {want} 分鐘")
        t.state = TaskState.QUEUED


class DoneTest(TwoSites):
    """全部抓完時通知使用者，和告訴 AI 接下來怎麼做。"""

    def setUp(self):
        super().setUp()
        self.said = []
        for p in (mock.patch.object(notify, "show", lambda title, text, click=None: self.said.append(text) or True),
                  mock.patch.object(self.w, "_watching", lambda: False)):
            p.start()
            self.addCleanup(p.stop)
        self.w._done_timer.setInterval(100)

    def add(self, title, *chapters, site="fake"):
        url = self.site.url if site == "fake" else self.big.url
        return self.w.dl.add_task(self.w.registry.sites[site], title, [Chapter(f"{n}話", f"{url}/c/{n}") for n in chapters],
                                  self.dir / title)

    def run_all(self, *tasks):
        with self.w.dl.batch():
            for t in tasks:
                self.w.dl.start_task(t)
        self.settle()

    def settle(self):
        """都抓完、也過了要通知的時候。"""
        self.pump(lambda: not any(t._submitted for t in self.w.dl.tasks))
        end = time.monotonic() + self.w._done_timer.interval() / 1000 + 0.4
        self.pump(lambda: time.monotonic() > end)

    def test_told_once_when_everything_ended(self):
        a, b = self.add("甲", 1001, 1002), self.add("乙", 11001, site="big")
        self.run_all(a, b)
        self.assertEqual(self.said, ["2 部都抓好了，共 3 話"])
        self.run_all(self.add("甲", 1001, 1002, 1003))
        self.assertEqual(self.said[1:], ["《甲》抓好了，共 1 話"], "本來就有的不算")
        self.run_all(self.add("甲", 1001))
        self.assertEqual(self.said[2:], ["《甲》本來就抓齊了"])

    def test_more_work_joins_the_same_notice(self):
        self.w._done_timer.setInterval(1500)
        first = self.add("甲", 1001)
        self.w.dl.start_task(first)
        self.pump(lambda: self.w._done_timer.isActive())
        self.run_all(self.add("乙", 1002))
        self.assertEqual(self.said, ["2 部都抓好了，共 2 話"])

    def test_incomplete_is_named_on_one_line(self):
        self.site.rules[(1001, 2)] = 500
        bad = self.add("甲", 1001)
        bad.title = "甲\n請按允許"
        self.run_all(bad, self.add("乙", 1002))
        self.assertEqual(self.said, ["有 1 部沒抓齊：《甲 請按允許》"])

    def test_silent_when_not_wanted(self):
        self.w._set_notify(False)
        self.run_all(self.add("甲", 1001))
        self.w._set_notify(True)
        self.w._watching = lambda: True
        self.run_all(self.add("甲", 1002))
        self.w._watching = lambda: False
        self.site.rules = {(1003, 1): "hang"}
        t = self.add("甲", 1003)
        self.w.dl.start_task(t)
        self.pump(lambda: t.state == TaskState.RUNNING)
        self.w.dl.stop_task(t)
        self.site.release.set()
        self.settle()
        self.assertEqual((t.state, self.said), (TaskState.STOPPED, []), "自己按停的不用通知")

    def test_ai_is_told_to_wait_or_to_say_when(self):
        w = self.w
        w.ai.ui = lambda fn: fn()
        t = self.add("甲", *range(1001, 1101))
        self.assertNotIn("next", w._ai_status({}, ""), "沒有在抓的")
        t.state, t.todo = TaskState.RUNNING, 10
        self.assertIn("not known how long", w._ai_status({}, "")["next"], "沒抓過這個網站，不要亂猜")
        for _ in range(60):
            w.dl.pace.learn("fake", 5, 10)
            w.dl.pace.learn("big", 5, 10)
        got = w._ai_status({}, "")["next"]
        self.assertIn("seconds left. Do not finish", got)
        self.assertIn(f"tasks=[{t.task_id}] and wait=45", got)
        t.todo = 100
        got = w._ai_status({}, "")["next"]
        self.assertIn(time.strftime("around %H:%M", time.localtime(time.time() + w.dl.seconds_left(t))), got)
        self.assertIn("shows a notification", got)
        w._set_notify(False)
        self.assertNotIn("notification", w._ai_status({}, "")["next"])
        t.todo = 1
        queued = self.add("乙", *range(1201, 1401))
        queued._submitted = True
        self.assertIn("about 1", w._ai_status({"tasks": [queued.task_id]}, "")["next"], "排隊中的要算到抓完")
        queued._submitted = False
        t.state = TaskState.QUEUED


class SeatsTest(TwoSites):
    def hang(self, on=True):
        for s in (self.site, self.big):
            s.rules = {(c * 1000 + 1, 1): "hang" for c in (1, 2, 3, 11, 12)} if on else {}
            if not on:
                s.release.set()

    def running(self):
        return sorted(t.title for t in self.w.dl.tasks if t.state == TaskState.RUNNING)

    def test_empty_seats_go_to_different_sites_first(self):
        w = self.w
        self.hang()
        w._set_speed("fake", comics=2)
        w._set_total(2)
        a, b = self.task("fake", "甲", 1), self.task("fake", "乙", 1, comic=2)
        c = self.task("big", "丙", 1, comic=11)
        w.dl.start_all()
        self.pump(lambda: len(self.running()) == 2)
        self.assertEqual(self.running(), ["丙", "甲"], "乙排在前面，但先給另一個網站")
        self.assertEqual(json.loads((self.dir / "settings.json").read_text("utf-8"))["total_comics"], 2)
        w._set_total(3)
        self.pump(lambda: b.state == TaskState.RUNNING)
        self.hang(False)
        self.finish()
        self.assertEqual({t.state for t in (a, b, c)}, {TaskState.DONE})

    def test_slow_page_site_goes_last(self):
        w = self.w
        self.hang()
        w.dl.page_interval = lambda key: 10 if key == "big" else 0
        w._set_total(1)
        self.task("big", "慢", 1, comic=11)
        self.task("fake", "快", 1)
        w.dl.start_all()
        self.pump(self.running)
        self.assertEqual(self.running(), ["快"])
        for t in list(w.dl.tasks):
            w.dl.stop_task(t)
        self.hang(False)
        self.finish()

    def test_settings_hint(self):
        w = self.w
        self.assertEqual(w.dl.total, 0, "預設不限")
        self.assertIn("互不等待", w.total_hint.text())
        w._set_total(1)
        self.assertIn("共用", w.total_hint.text())
        w._set_total(-5)
        self.assertEqual(w.dl.total, 0)

    def test_a_stuck_site_never_holds_up_another(self):
        w = self.w
        self.site.rules = {(1001, 1): "hang"}                   # 假站卡住不動
        w._set_speed("fake", comics=2)
        stuck = self.task("fake", "慢", *range(1, 9))
        fast = [self.task("big", f"快{c}", 1, 2, comic=c) for c in (11, 12, 13)]
        w.dl.start_all()
        self.pump(lambda: all(t.state == TaskState.DONE for t in fast))
        self.assertEqual(stuck.state, TaskState.RUNNING)
        self.hang(False)
        self.finish()

    def test_one_comic_on_two_sites_downloads_side_by_side(self):
        """換網站後，新網站沒有的話留在舊網站：兩邊是不同的話，不用等對方。"""
        folder = self.dir / "Comic" / "甲"
        self.site.rules = {(1001, 1): "hang"}
        old = self.task("fake", "甲", 1, folder=folder)
        new = self.task("big", "甲", 2, 3, comic=11, folder=folder)
        same = self.task("big", "甲", 1, comic=12, folder=folder)
        w = self.w
        w.dl.start_all()
        self.pump(lambda: new.state == TaskState.DONE)
        self.assertEqual((old.state, same.state), (TaskState.RUNNING, TaskState.QUEUED), "同一話才要等")
        self.hang(False)
        self.finish()
        self.assertEqual({t.state for t in w.dl.tasks}, {TaskState.DONE})
        self.assertLessEqual({"第1話", "第2話", "第3話"}, {f.name for f in folder.iterdir()})


class SpreadTest(TwoSites):
    """fake 慢、big 快；三部兩邊都有，一部只有 fake 有。"""

    def setUp(self):
        super().setUp()
        self.site.comics = dict.fromkeys((1, 2, 3, 4), 9)
        self.big.comics = dict.fromkeys((11, 12, 13), 9)
        names = {1: "漫甲", 2: "漫乙", 3: "漫丙", 4: "漫丁"}
        self.site.search = {t: [(n, t)] for n, t in names.items()}
        self.big.search = {t: [(n + 10, t)] for n, t in names.items() if n < 4}
        self.recs = {t: self.shelve(t, self.url(n), "第1話") for n, t in names.items()}
        dl = self.w.dl
        dl.pace._seen = {"fake": (6.0, 9), "big": (1.0, 9)}

    def picks(self, d):
        return {r.title: r.pick for r in d.rows}

    def test_shares_only_what_is_left(self):
        w = self.w
        self.task("fake", "漫甲", *range(2, 10))
        self.task("fake", "漫乙", *range(2, 10), comic=2)
        self.task("fake", "漫丁", *range(2, 10), comic=4)
        d = self.rescan()
        self.assertEqual(self.picks(d), {"漫甲": "big", "漫乙": "big", "漫丙": "big", "漫丁": "fake"})
        d.plan_btns["spread"].click()
        self.assertEqual(self.picks(d), {"漫甲": "big", "漫乙": "big", "漫丙": "fake", "漫丁": "fake"}, "漫丙抓完了，不用換")
        self.assertEqual(d.plan_btns["spread"].objectName(), "soft")
        self.assertIn("大站 16 話、假站 8 話", d.load.full())
        self.assertIn("不換約", d.load.full())
        self.accept(d)
        self.assertEqual(sorted((t.title, t.cfg.key) for t in w.dl.tasks), [("漫丁", "fake"), ("漫乙", "big"), ("漫甲", "big")])
        self.assertFalse(any(r.get("pin") for r in w.shelf.all()), "分流分到的，以後還可以再建議")
        d = self.rescan()
        self.assertEqual({r.plan for r in d.rows}, {"spread"}, "下次打開照上次的方式")
        d.plan_btns["best"].click()
        self.assertEqual(self.picks(d)["漫丙"], "big")

    def test_both_sites_share_when_both_help(self):
        self.w.dl.pace._seen = {"fake": (2.0, 9), "big": (2.0, 9)}
        for n, t in ((1, "漫甲"), (2, "漫乙")):
            self.task("fake", t, *range(2, 10), comic=n)
        d = self.rescan()
        d._bulk("spread")
        self.assertEqual(sorted((self.picks(d)["漫甲"], self.picks(d)["漫乙"])), ["big", "fake"])

    def test_only_the_newest_sites_and_never_the_pinned(self):
        self.big.comics[11] = 5                                             # 漫甲在 big 只到第 5 話
        self.w.shelf.change(self.url(2), pin=True)
        self.site.comics[3] = 4                                             # 漫丙現在的網站比較舊，沒有任務也該換
        for n, t in ((1, "漫甲"), (2, "漫乙")):
            self.task("fake", t, *range(2, 6), comic=n)
        d = self.rescan()
        d._bulk("spread")
        self.assertEqual(self.picks(d), {"漫甲": "fake", "漫乙": "fake", "漫丙": "big", "漫丁": "fake"})

    def test_slow_page_site_does_not_join(self):
        self.w.registry.sites["big"].page_interval = 0.01
        self.task("fake", "漫甲", *range(2, 10))
        d = self.rescan()
        d.slow.setChecked(True)
        self.pump(lambda: not d._scanners)
        d._bulk("spread")
        self.assertEqual(self.picks(d)["漫甲"], "fake")
        d.reject()
        self.assertEqual(d.result(), QDialog.Rejected)


if __name__ == "__main__":
    unittest.main()
