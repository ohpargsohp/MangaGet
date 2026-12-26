"""書籤更新檢查。"""

import threading
import time
import unittest
from unittest import mock

from PySide6.QtCore import Qt

from tests.helper import Case, FakeSite, qt_app
from core import updates
from core.http_gateway import HttpPolicy
from core.parser_engine import Chapter
from core.site_registry import SiteConfig
from core.http_gateway import SiteGate
from core.lanes import Lanes
from core.updates import UpdateBook, UpdateChecker


def chapters(*numbers, base="https://a.com/c/"):
    return [Chapter(f"第{n}話", f"{base}{n}/") for n in numbers]


class BookTest(Case):
    def book(self):
        return UpdateBook(self.dir / "updates.json")

    def titles(self, found):
        return [c.title for c in found]

    def test_first_check_only_remembers(self):
        self.assertEqual(self.book().record("u", chapters(3, 2, 1)), [])

    def test_new_chapters_stay_until_opened(self):
        b = self.book()
        b.record("u", chapters(2, 1))
        self.assertEqual(self.titles(b.record("u", chapters(4, 3, 2, 1))), ["第4話", "第3話"])
        b.save()
        b = self.book()                                         # 重開程式後還在
        self.assertEqual(self.titles(b.new("u")), ["第4話", "第3話"])
        self.assertEqual(len(b.record("u", chapters(5, 4, 3, 2, 1))), 3)
        b.seen("u", chapters(5, 4, 3, 2, 1))
        self.assertEqual(b.new("u"), [])
        self.assertEqual(b.record("u", chapters(5, 4, 3, 2, 1)), [])

    def test_no_false_alarm(self):
        b = self.book()
        b.seen("u", chapters(3, 2, 1))
        moved = [Chapter("第3話", "https://a.com/c/999/")]        # 重新上傳：網址變、話名沒變
        renamed = [Chapter("第2話 修正版", "http://b.com/c/2")]    # 改名、換網域：路徑沒變
        self.assertEqual(b.record("u", moved + renamed + chapters(1)), [])

    def test_short_list_does_not_forget(self):
        b = self.book()
        b.seen("u", chapters(*range(100, 0, -1)))
        b.seen("u", chapters(100, 99))                          # 網站這次只回了兩話
        self.assertEqual(b.record("u", chapters(*range(101, 0, -1)))[0].title, "第101話")
        self.assertEqual(len(b.new("u")), 1)

    def test_failure_keeps_known_news(self):
        b = self.book()
        b.seen("u", chapters(1))
        b.record("u", chapters(2, 1))
        b.fail("u", "HTTP 503")
        self.assertEqual((len(b.new("u")), b.error("u")), (1, "HTTP 503"))
        b.record("u", chapters(2, 1))
        self.assertEqual(b.error("u"), "")

    def test_due(self):
        b = self.book()
        self.assertTrue(b.due("u"))
        b.record("u", chapters(1))
        self.assertFalse(b.due("u"))
        now = time.time()
        for shift, due in ((updates.CHECK_EVERY + 1, True), (-3600, True)):     # 時間到了；時鐘被往回調
            with mock.patch("core.updates.time.time", return_value=now + shift):
                self.assertEqual(b.due("u"), due)


class CheckerTest(Case):
    def setUp(self):
        super().setUp()
        qt_app()
        self.site = FakeSite()
        self.addCleanup(self.site.close)
        self.got = []

    def cfg(self, key="fake"):
        return SiteConfig.from_dict(key, {"name": key, "list_item": "a"})

    def check(self, books, pause=0.0, count=1, gate_of=None):
        c = UpdateChecker(books, HttpPolicy(backoff_base=0.01), pace=lambda _cfg: (count, pause), gate_of=gate_of)
        c.result.connect(lambda *a: self.got.append(a), Qt.DirectConnection)
        c.start()
        self.addCleanup(c.wait)
        return c

    def test_reads_every_bookmark(self):
        self.site.comics = {1: 3, 2: 5}
        c = self.check([(f"{self.site.url}/m/1", self.cfg()), (f"{self.site.url}/m/2", self.cfg()), ("x", None)])
        self.assertTrue(c.wait(10000))
        self.assertEqual([len(r[1] or []) for r in self.got], [3, 5, 0])
        self.assertTrue(self.got[2][2])

    def test_dead_site_is_not_hammered_and_others_continue(self):
        self.site.comics = {n: 503 for n in range(1, 9)} | {9: 2}
        dead, good = self.cfg("dead"), self.cfg("good")
        c = self.check([(f"{self.site.url}/m/{n}", dead) for n in range(1, 9)] + [(f"{self.site.url}/m/9", good)])
        self.assertTrue(c.wait(10000))
        self.assertEqual(len(self.got), updates.SITE_GIVE_UP + 1)
        self.assertEqual([len(r[1]) for r in self.got if r[1]], [2])

    def test_sites_do_not_wait_for_each_other(self):
        """各站各跑各的：一站每部要隔很久，別站照樣馬上問完。"""
        self.site.comics = {n: 1 for n in range(1, 9)}
        slow, fast = self.cfg("slow"), self.cfg("fast")
        c = UpdateChecker([(f"{self.site.url}/m/{n}", slow if n < 5 else fast) for n in range(1, 9)], HttpPolicy(),
                          pace=lambda cfg: (1, 60.0 if cfg.key == "slow" else 0.0))
        c.result.connect(lambda *a: self.got.append(a), Qt.DirectConnection)
        c.start()
        end = time.monotonic() + 10
        while len(self.got) < 5 and time.monotonic() < end:
            time.sleep(0.01)
        c.cancel.set()
        self.assertTrue(c.wait(3000))
        self.assertEqual(sum(int(r[0][-1]) >= 5 for r in self.got), 4)

    def test_several_at_once_on_one_site(self):
        self.site.comics = {n: 1 for n in range(1, 10)}
        steps = []
        started = time.monotonic()
        c = self.check([(f"{self.site.url}/m/{n}", self.cfg()) for n in range(1, 10)], pause=0.3, count=3)
        c.progress.connect(lambda i, n: steps.append((i, n)), Qt.DirectConnection)
        c.wait(10000)
        took = time.monotonic() - started
        self.assertEqual(sorted(int(r[0][-1]) for r in self.got), list(range(1, 10)), "每部剛好問一次")
        self.assertTrue(0.55 < took < 2.0, f"3 個櫃台各 3 部，中間休息 2 次：{took}")

    def test_busy_site_goes_back_to_one_at_a_time(self):
        """其他櫃台辦完手上這一部才收，所以忙線之後最多各再開一部。手上那部特別慢也一樣，不能看「同時有幾部」。"""
        for slow in (None, 7, 8):
            gate = SiteGate(lambda _k: 5)
            lock, started, now, most = threading.Lock(), [], [0], [0]

            def do(n, gate=gate, slow=slow, lock=lock, started=started, now=now, most=most):
                with lock:
                    now[0] += 1
                    most[0] = max(most[0], now[0])
                    started.append((n, threading.get_ident(), gate.troubles > 0))
                time.sleep(0.2 if n == slow else 0.02)
                with lock:
                    if n == 6:
                        gate.trouble()
                    now[0] -= 1
                return True
            Lanes(range(30), 3, 0, threading.Event(), gate).run(do)
            self.assertEqual(sorted(n for n, _who, _late in started), list(range(30)), "一部都不能漏")
            self.assertEqual(most[0], 3)
            late = [who for _n, who, late in started if late and who != threading.get_ident()]
            self.assertEqual(len(late), len(set(late)), "忙線之後，其他櫃台不能一直開下去")

    def test_same_site_is_paced(self):
        self.site.comics = {1: 1, 2: 1, 3: 1}
        started = time.monotonic()
        self.check([(f"{self.site.url}/m/{n}", self.cfg()) for n in (1, 2, 3)], pause=0.4).wait(10000)
        self.assertGreater(time.monotonic() - started, 0.75)

    def test_cancel_during_pause(self):
        self.site.comics = {1: 1, 2: 1}
        c = self.check([(f"{self.site.url}/m/{n}", self.cfg()) for n in (1, 2)], pause=60)
        while not self.got:
            time.sleep(0.01)
        c.cancel.set()
        self.assertTrue(c.wait(3000))
        self.assertEqual(len(self.got), 1)


if __name__ == "__main__":
    unittest.main()
