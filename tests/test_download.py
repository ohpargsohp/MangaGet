"""下載流程：用本機假網站跑真正的下載管理器。"""

import time
import unittest

from PySide6.QtCore import Qt

from tests.helper import JPG, NO_END, Case, FakeSite, qt_app
from core import chapter_store as cs
from core.download_manager import DownloadManager, SiteSpeed, TaskState
from core.http_gateway import HttpGateway, HttpPolicy
from core.parser_engine import Chapter
from core.site_registry import SiteConfig


class DownloadTest(Case):
    def setUp(self):
        super().setUp()
        qt_app()
        self.site = FakeSite()
        self.addCleanup(self.site.close)
        self.logs: list[str] = []
        self.dl = DownloadManager(HttpGateway(HttpPolicy(backoff_base=0.01), logger=self.logs.append))
        self.dl.signals.log.connect(self.logs.append, Qt.DirectConnection)
        self.dl.default_speed = SiteSpeed(images=4)
        self.cfg = SiteConfig.from_dict("fake", {"name": "假站", "url_patterns": ["127"]})

    def add(self, *chapters):
        return self.dl.add_task(self.cfg, "測試", [Chapter(f"{n}話", f"{self.site.url}/c/{n}") for n in chapters],
                                self.dir)

    def run_task(self, task):
        self.dl.start_task(task)
        self.assertTrue(self.dl.pool.waitForDone(30000), "任務沒有結束")
        return task

    def files(self, n):
        return sorted(p.name for p in (self.dir / f"{n}話").glob("*.jpg"))

    def test_normal(self):
        t = self.run_task(self.add(1, 2))
        self.assertEqual(t.state, TaskState.DONE)
        self.assertEqual(len(self.files(1)) + len(self.files(2)), 10)
        self.site.hits.clear()
        self.run_task(self.add(1, 2))
        self.assertEqual(self.site.hits, [], "已完成的章節不該再連網抓圖")

    def test_page_missing_on_site(self):
        """實際遇過：某話第 36 張網站一直回 404，任務永遠卡在「部分完成」，還被誤降速。"""
        self.site.pages = 45
        self.site.rules[(53, 36)] = 404
        t = self.run_task(self.add(53, 54))
        self.assertEqual(t.state, TaskState.DONE)
        self.assertIn("53話 第 36 張", t.message)
        self.assertEqual(self.site.hits.count((53, 36)), 2, "只再確認一次")
        self.assertFalse([m for m in self.logs if "改為逐張" in m], "404 不該讓後面的章節降速")
        self.site.hits.clear()
        t = self.run_task(self.add(53, 55))
        self.assertIn("53話 第 36 張", t.message)
        self.assertNotIn(53, {c for c, _ in self.site.hits}, "已知缺圖的章節不再重抓")

    def test_many_404_is_not_complete(self):
        """整話都 404 多半是網址過期，不能當成完成。"""
        for rules in ({(1, p): 404 for p in range(1, 6)}, {(1, p): 404 for p in (2, 3)}):
            with self.subTest(n=len(rules)):
                self.site.rules = rules
                t = self.run_task(self.add(1))
                self.assertEqual(t.state, TaskState.PARTIAL)
                self.assertFalse(cs.read_marker(self.dir / "1話"))

    def test_server_trouble_slows_down(self):
        self.site.rules[(1, 2)] = 503
        t = self.run_task(self.add(1, 2))
        self.assertEqual(t.state, TaskState.PARTIAL)
        self.assertTrue([m for m in self.logs if "之後每話同時抓 2 張" in m])
        self.site.rules.clear()
        self.assertEqual(self.run_task(t).state, TaskState.DONE)

    def test_connection_cut_is_retried(self):
        self.site.rules[(1, 3)] = ("cut", 1)
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.assertEqual((self.dir / "1話" / "003.jpg").read_bytes(), JPG)

    def test_always_cut_is_not_complete(self):
        self.site.rules[(1, 3)] = "cut"
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.PARTIAL)
        self.assertNotIn("003.jpg", self.files(1))

    def test_image_without_end_mark_on_site_is_accepted(self):
        """網站上的原檔就沒有結尾記號：抓兩次一樣就收下，不能永遠卡住。"""
        self.site.rules[(1, 3)] = "odd"
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.site.hits.clear()
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.assertEqual(self.site.hits, [])

    def test_half_image_on_disk_is_replaced(self):
        self.run_task(self.add(1))
        folder = self.dir / "1話"
        (folder / cs.MARKER).unlink()
        (folder / "002.jpg").write_bytes(NO_END[:500])
        self.site.hits.clear()
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.assertEqual(self.site.hits, [(1, 2)], "只重抓壞掉的那張")
        self.assertEqual((folder / "002.jpg").read_bytes(), JPG)

    def test_connections_are_reused(self):
        self.site.pages = 60
        self.run_task(self.add(1))
        self.assertLessEqual(len(self.site.connections), 6)

    def test_stop_interrupts_retry_wait(self):
        self.dl.gw.policy.backoff_base = 30
        self.site.rules = {(1, p): 503 for p in range(1, 6)}
        t = self.add(1)
        self.dl.start_task(t)
        while not self.site.hits:
            time.sleep(0.01)
        time.sleep(0.3)
        started = time.monotonic()
        self.dl.stop_task(t)
        self.assertTrue(self.dl.pool.waitForDone(10000))
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(t.state, TaskState.STOPPED)
        self.site.rules.clear()                     # 停止後可以再開始
        self.assertEqual(self.run_task(t).state, TaskState.DONE)


if __name__ == "__main__":
    unittest.main()
