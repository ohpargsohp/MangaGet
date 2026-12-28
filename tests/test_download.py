"""下載流程：用本機假網站跑真正的下載管理器。"""

import itertools
import re
import shutil
import time
import unittest
from unittest import mock

from PySide6.QtCore import Qt

from core import chapter_store as cs
from core import download_manager, net
from core.download_manager import DownloadManager, SiteSpeed, TaskState
from core.http_gateway import HttpGateway, HttpPolicy, SiteGate
from core.parser_engine import Chapter
from core.site_registry import SiteConfig
from tests.helper import JPG, NO_END, Case, FakeSite, picture, qt_app


class DownloadTest(Case):
    def setUp(self):
        super().setUp()
        qt_app()
        self.site = FakeSite()
        self.addCleanup(self.site.close)
        self.logs: list[str] = []
        self.dl = DownloadManager(HttpGateway(HttpPolicy(backoff_base=0.01), logger=self.logs.append))
        self.dl.signals.log.connect(self.logs.append, Qt.DirectConnection)
        self.dl.default_speed = SiteSpeed(images=4, rest=0)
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
        self.assertIn("53話 第 36 張", t.text())
        self.assertEqual(self.site.hits.count((53, 36)), 2, "只再確認一次")
        self.assertFalse([m for m in self.logs if "改為逐張" in m], "404 不該讓後面的章節降速")
        self.site.hits.clear()
        t = self.run_task(self.add(53, 55))
        self.assertIn("53話 第 36 張", t.text())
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

    def recovered(self):
        return [int(re.search(r"同時抓 (\d+) 張", m)[1]) for m in self.logs if "話順利" in m]

    def test_speed_comes_back_slowly(self):
        self.site.rules[(1, 2)] = 404
        self.site.rules[(2, 2)] = 500
        t = self.run_task(self.add(*range(1, 19)))          # 第 2 話之後降成 2 張，還有 16 話順利
        self.assertEqual(t.ok_chapters, 17)
        self.assertEqual(len([m for m in self.logs if "之後每話同時抓 2 張" in m]), 1)
        self.assertEqual(self.recovered(), [3, 4], "每 5 話加 1，到使用者設定的 4 張就停")

    def test_speed_stays_down_while_the_site_struggles(self):
        for chapter in (1, 5, 9):                            # 每隔 3 話又出狀況，永遠湊不到連續 5 話
            self.site.rules[(chapter, 2)] = 500
        self.site.rules[(12, 2)] = ("wait", 1, 1)            # 只是請我們等一下，也要重新數
        self.run_task(self.add(*range(1, 15)))
        self.assertEqual(self.recovered(), [])

    def test_long_task_keeps_its_connections(self):
        self.run_task(self.add(*range(1, 31)))
        self.assertLessEqual(len(self.site.connections), 4)
        self.site.connections.clear()
        with mock.patch.object(download_manager, "RESET_EVERY", 10):
            self.run_task(self.add(*range(31, 61)))
        self.assertGreater(len(self.site.connections), 4, "到了還是會換一批")

    def test_finished_chapters_are_not_opened_again(self):
        """接著抓幾百話的漫畫時，已經抓齊的只看檔名和大小；少一張、變成空檔的，照樣補。"""
        self.run_task(self.add(1, 2, 3))
        (self.dir / "2話" / "003.jpg").write_bytes(b"")
        (self.dir / "3話" / "004.jpg").unlink()
        self.site.hits.clear()
        opened = []
        with mock.patch.object(cs, "check_file", side_effect=lambda f, real=cs.check_file: opened.append(f.parent.name) or real(f)), \
                mock.patch.object(cs, "looks_like_image", side_effect=lambda _h: opened.append("?") or True):
            t = self.run_task(self.add(1, 2, 3))
        self.assertEqual((t.state, sorted(self.site.hits)), (TaskState.DONE, [(2, 3), (3, 4)]))
        self.assertEqual(set(opened), {"2話", "3話"}, "第 1 話不該打開")

    def test_connection_cut_is_retried(self):
        self.site.rules[(1, 3)] = ("cut", 1)
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.assertEqual((self.dir / "1話" / "003.jpg").read_bytes(), picture(3))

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
        self.assertEqual((folder / "002.jpg").read_bytes(), picture(2))

    def test_one_picture_for_every_page_is_not_complete(self):
        """實際遇過（2019 年別的工具抓的）：20 頁都是同一張，頁數對、圖也打得開。"""
        self.site.blank = True
        t = self.run_task(self.add(1))
        self.assertEqual((t.state, len(self.files(1))), (TaskState.PARTIAL, 5))
        self.assertIn("5 張裡有 5 張是同一張圖", " ".join(self.logs))
        with mock.patch.object(download_manager, "to_trash", side_effect=lambda f: shutil.rmtree(f) or True) as bin_:
            self.run_task(self.add(1))                      # 網站還沒好：留著原本的，旁邊那份不留
            self.assertEqual((bin_.call_count, [p.name for p in self.dir.iterdir()]), (0, ["1話"]))
            self.site.blank = False
            self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
            self.assertEqual(bin_.call_count, 1, "舊的丟資源回收筒，不是直接蓋掉")
        self.assertEqual((self.dir / "1話" / "003.jpg").read_bytes(), picture(3))
        self.assertTrue(cs.is_complete(self.dir / "1話"))

    def test_old_folder_full_of_one_picture_is_not_marked_complete(self):
        folder = self.dir / "1話"
        folder.mkdir()
        for p in range(1, 6):
            (folder / f"{p:03}.jpg").write_bytes(JPG)
        self.site.blank = True
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.PARTIAL)
        self.assertIsNone(cs.read_marker(folder))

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

    # ---------- 對網站溫和（v18） ----------
    def test_only_missing_page_is_fetched(self):
        """缺一張：章節頁只讀一次（v17 會讀兩次），圖只抓那一張。"""
        self.run_task(self.add(1))
        folder = self.dir / "1話"
        (folder / cs.MARKER).unlink()
        (folder / "004.jpg").unlink()
        self.site.requests = 0
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.assertEqual(self.site.requests, 2)

    def test_whole_old_folder_costs_one_request(self):
        self.run_task(self.add(1))
        (self.dir / "1話" / cs.MARKER).unlink()
        self.site.requests = 0
        self.assertEqual(self.run_task(self.add(1)).state, TaskState.DONE)
        self.assertEqual(self.site.requests, 1)
        self.assertTrue(cs.read_marker(self.dir / "1話"))

    def test_rest_between_chapters(self):
        self.dl.site_speed["fake"] = SiteSpeed(images=4, rest=1)
        self.run_task(self.add(1, 2, 3))
        pages = [t for t, path in self.site.times if path.startswith("/c/")]
        for a, b in itertools.pairwise(pages):
            self.assertGreaterEqual(b - a, 1.0)
        started = time.monotonic()
        self.run_task(self.add(1, 2, 3))
        self.assertLess(time.monotonic() - started, 0.9, "已下載的話直接跳過，不必休息")

    def test_stop_while_resting(self):
        self.dl.site_speed["fake"] = SiteSpeed(images=4, rest=60)
        t = self.add(1, 2)
        self.dl.start_task(t)
        while not t.message:
            time.sleep(0.01)
        self.assertIn("休息 60 秒", t.text())
        started = time.monotonic()
        self.dl.stop_task(t)
        self.assertTrue(self.dl.pool.waitForDone(5000))
        self.assertLess(time.monotonic() - started, 1)

    def test_site_down_stops_after_three_chapters(self):
        self.site.down = True
        t = self.run_task(self.add(*range(1, 11)))
        self.assertEqual((t.state, t.done_chapters), (TaskState.PARTIAL, 2))
        self.assertIn("連續 3 話失敗", t.text())
        self.assertEqual(self.site.requests, 9, "3 話 × 重試 3 次")
        self.site.down = False
        self.assertEqual(self.run_task(t).state, TaskState.DONE, "網站好了再按開始就能繼續")

    def test_images_down_gives_up_early(self):
        """章節頁正常、圖片全壞：v17 這樣 130 張會送出六百多次請求。"""
        self.site.pages = 130
        self.site.rules = {(1, p): 500 for p in range(1, 131)}
        t = self.run_task(self.add(1))
        self.assertEqual(t.state, TaskState.PARTIAL)
        self.assertLess(self.site.requests, 40)
        self.assertTrue([m for m in self.logs if "這話先放棄" in m])

    def test_missing_chapters_do_not_stop_the_task(self):
        """網站沒放的話（不是網站有狀況）連續好幾話，後面的還是要下載。"""
        for n in range(1, 6):
            self.site.rules.update({(n, p): 404 for p in range(1, 6)})
        t = self.run_task(self.add(*range(1, 8)))
        self.assertEqual((t.state, t.done_chapters, t.ok_chapters), (TaskState.PARTIAL, 7, 2))
        self.assertEqual(len(self.files(7)), 5)

    def test_retry_after_pauses_the_whole_site(self):
        self.site.pages = 12
        self.site.rules[(1, 2)] = ("wait", 2, 1)
        t = self.run_task(self.add(1))
        self.assertEqual(t.state, TaskState.DONE)
        first = next(at for at, path in self.site.times if path == "/i/1/2.jpg")
        # 被擋的當下可能還有幾張已經送出，之後兩秒內不能再有新的
        quiet = [path for at, path in self.site.times if first + 0.3 < at < first + 1.9]
        self.assertEqual(quiet, [])
        self.assertTrue([m for m in self.logs if "請我們等 2 秒" in m])

    def test_very_long_retry_after_stops_the_task(self):
        self.site.rules[(1, 1)] = ("wait", 3600, 99)
        t = self.run_task(self.add(1, 2, 3))
        self.assertEqual((t.state, t.done_chapters), (TaskState.PARTIAL, 0))
        self.assertIn("網站要求等 60 分鐘", t.text())
        before = self.site.requests
        self.assertIn("網站要求等", self.run_task(t).text())
        self.assertEqual(self.site.requests, before, "時間沒到，重按開始也不該再敲門")

    def ended(self, *tasks) -> list[str]:
        """這幾個任務結束時，日誌各寫了哪一行。"""
        with self.assertLogs("mangaget.fallback", "INFO") as got:
            for t in tasks:
                self.dl.start_task(t)
            self.assertTrue(self.dl.pool.waitForDone(30000), "任務沒有結束")
        return [m for t in tasks for m in got.output if f"任務結束: 《{t.title}》" in m]

    def test_the_last_line_says_what_happened(self):
        self.run_task(self.add(1, 2))
        t = self.add(1, 2, 3)
        line, = self.ended(t)
        self.assertIn("抓 1 話、本來就有 2 話、共 ", line)
        self.assertNotIn("重試", line)
        self.assertNotIn("暫停", line)
        self.assertEqual((t.timed, t.fetched, t.had), (1, 1, 2), "跳過的不能算進平均")
        self.site.rules[(4, 2)] = ("wait", 2, 1)
        line, = self.ended(self.add(4))
        self.assertIn("重試 1 次、整站暫停 2 秒", line)
        line, = self.ended(self.add(1))
        self.assertIn("抓 0 話、本來就有 1 話", line)
        self.assertNotIn("平均", line)

    def test_retries_belong_to_their_own_task(self):
        """同一個網站的任務共用一個閘門，重試次數不能混在一起。"""
        self.dl.default_speed = SiteSpeed(comics=2, images=4, rest=0)
        self.site.rules = {(1, 1): ("cut", 1), (1, 2): ("cut", 1)}
        bad, good = self.add(1), self.add(2)
        bad.title, good.title = "會斷", "正常"
        first, second = self.ended(bad, good)
        self.assertIn("重試 2 次", first)
        self.assertNotIn("重試", second)

    def test_cancelled_pause_is_not_counted(self):
        gate = SiteGate(lambda _kind: 4)
        gate.hold(100)
        gate.fresh_start()
        self.assertAlmostEqual(gate.paused(), 0, delta=0.1)
        gate.hold(100, told=True)
        gate.hold(50)
        self.assertAlmostEqual(gate.paused(), 0, delta=0.1)     # 還沒等的不算

    def test_time_left(self):
        t, dl = self.add(1, 2, 3, 4), self.dl
        self.assertIsNone(dl.seconds_left(t), "還沒開始")
        t.state, t.todo = TaskState.RUNNING, 4
        self.assertIsNone(dl.seconds_left(t), "沒抓過這個網站，不要亂猜")
        dl.pace.learn("fake", 5, 10)
        dl.default_speed = SiteSpeed(rest=2)
        self.assertAlmostEqual(dl.seconds_left(t), 4 * (dl.pace.of("fake") + 2))
        t.timed, t.spent, t.cur_done, t.cur_total = 3, 30.0, 5, 10
        self.assertAlmostEqual(dl.seconds_left(t), 3.5 * 12, msg="這一部自己量到的比較準")
        dl.page_interval = lambda _key: 60.0
        self.assertAlmostEqual(dl.seconds_left(t), 3.5 * 60)
        dl.gate_of("fake").hold(30)
        self.assertIsNone(dl.seconds_left(t), "網站要我們等")
        dl.gate_of("fake").fresh_start()
        with mock.patch.object(net.down, "is_set", lambda: True):
            self.assertIsNone(dl.seconds_left(t), "斷網")

    def test_downloaded_chapters_are_not_in_the_time_left(self):
        self.run_task(self.add(1, 2, 3))
        t, seen = self.add(1, 2, 3, 4, 5), []
        self.dl.signals.task_updated.connect(lambda _id: seen.append(t.todo), Qt.DirectConnection)
        self.run_task(t)
        self.assertEqual((max(seen), seen[-1]), (2, 0))

    def test_queue_order_can_be_changed(self):
        """排隊中上移，要真的先下載它。"""
        self.site.rules[(1, 1)] = "hang"
        tasks = [self.dl.add_task(self.cfg, f"T{n}", [Chapter(f"{n}話", f"{self.site.url}/c/{n}")], self.dir)
                 for n in range(1, 5)]
        self.dl.start_all()
        while (1, 1) not in self.site.hits:
            time.sleep(0.01)
        self.dl.swap(tasks[1], tasks[3])            # 1 2 3 4 → 1 4 3 2
        self.dl.remove(tasks[2])                    # 排隊中移除的不該下載
        self.site.rules.clear()
        self.site.release.set()
        self.assertTrue(self.dl.pool.waitForDone(30000))
        self.assertEqual(list(dict.fromkeys(c for c, _ in self.site.hits)), [1, 4, 2])

    def test_total_limit_across_tasks(self):
        self.site.pages = 30
        self.dl.default_speed = SiteSpeed(comics=4, images=3, rest=0)
        tasks = [self.dl.add_task(self.cfg, f"T{n}", [Chapter(f"{n}話", f"{self.site.url}/c/{n}")], self.dir)
                 for n in range(1, 5)]
        self.dl.start_all()
        self.assertTrue(self.dl.pool.waitForDone(30000))
        self.assertEqual({t.state for t in tasks}, {TaskState.DONE})
        self.assertLessEqual(self.site.busiest, 3)


class RetryAfterTest(unittest.TestCase):
    def test_values(self):
        from datetime import datetime, timedelta, timezone
        from email.utils import format_datetime
        from types import SimpleNamespace

        from core.http_gateway import retry_after

        def ask(value):
            return retry_after(SimpleNamespace(headers={"Retry-After": value} if value is not None else {}))
        self.assertEqual((ask("30"), ask(None), ask(""), ask("soon")), (30, None, None, None))
        self.assertAlmostEqual(ask(format_datetime(datetime.now(timezone.utc) + timedelta(seconds=90))), 90, delta=2)
        self.assertEqual(ask("Wed, 21 Oct 2015 07:28:00 GMT"), 0)


if __name__ == "__main__":
    unittest.main()
