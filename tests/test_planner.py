"""分流、總共幾部、放慢快的網站（v26）"""

import json
import unittest
from unittest import mock

from PySide6.QtWidgets import QDialog

from core.download_manager import SLOW_REST, SiteSpeed, TaskState
from core.planner import Lane, Load, Pace, estimate, share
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
        w.dl.level = False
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
        w._set_total(1)
        self.assertIn("可能要等", w.total_hint.text())
        w._set_total(3)
        self.assertIn("不同的網站", w.total_hint.text())
        w._set_level(False)
        self.assertFalse(json.loads((self.dir / "settings.json").read_text("utf-8"))["level_sites"])


class LevelTest(TwoSites):
    def setUp(self):
        super().setUp()
        dl = self.w.dl
        dl.site_speed = {"fake": SiteSpeed(rest=1), "big": SiteSpeed(comics=2, rest=1)}
        dl.pace._seen = {"fake": (5.0, 9), "big": (1.0, 9)}

    def queue(self, slow, *fast):
        w = self.w
        out = [self.task("fake", "慢", *range(1, slow + 1))] + [
            self.task("big", f"快{i}", *range(1, n + 1), comic=11 + i) for i, n in enumerate(fast)]
        for t in out:
            t._submitted = True
        self.addCleanup(w.dl.tasks.clear)
        return out

    def test_fast_site_rests_longer_but_not_past_the_slow_one(self):
        dl = self.w.dl
        self.queue(100, 100)                    # 慢的要 600 秒，快的只要 200 秒
        rest = dl._slow_rest("big")
        self.assertGreater(rest, 1)
        self.assertLessEqual(100 * (1 + rest), 600)
        self.assertEqual(dl._slow_rest("fake"), 0, "最慢的不用再放慢")
        self.assertEqual(dl._seats("big", dl._ends()), 1, "一次一部也來得及，就一次一部")
        dl.level = False
        self.assertEqual((dl._slow_rest("big"), dl._seats("big", dl._ends())), (0, 2))

    def test_limits(self):
        dl = self.w.dl
        self.queue(1000, 3)
        self.assertEqual(dl._slow_rest("big"), SLOW_REST, "剩幾話而已，不要等到天荒地老")
        dl._crowded = True
        self.assertEqual(dl._slow_rest("big"), 0, "有人在等位子，就快點抓完讓出來")

    def test_alone_or_already_slowest(self):
        dl = self.w.dl
        self.queue(1, 400)
        self.assertEqual((dl._slow_rest("big"), dl._seats("big", dl._ends())), (0, 2))
        dl.tasks.pop(0)
        self.assertEqual(dl._slow_rest("big"), 0)

    def test_card_says_why(self):
        w = self.w
        w.dl.site_speed["big"] = SiteSpeed(rest=0)
        t = self.task("big", "快", 1, 2, comic=11)
        with mock.patch.object(w.dl, "_slow_rest", return_value=1):
            w.dl.start_all()
            self.pump(lambda: "配合比較慢的網站" in t.text())
            self.finish()
        self.assertEqual(t.state, TaskState.DONE)


class SpreadTest(TwoSites):
    """fake 慢、big 快；三部兩邊都有，一部只有 fake 有。"""

    def setUp(self):
        super().setUp()
        self.site.comics = {n: 9 for n in (1, 2, 3, 4)}
        self.big.comics = {n: 9 for n in (11, 12, 13)}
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
