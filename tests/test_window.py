"""主視窗：任務清單的保存與還原、書籤更新的顯示。用本機假網站，不開畫面。"""

import json
import time
import unittest
from unittest import mock

from tests.helper import Case, FakeSite, qt_app
from core import task_store
from core.download_manager import TaskState
from core.parser_engine import Chapter


class WindowTest(Case):
    def setUp(self):
        super().setUp()
        self.app = qt_app()
        self.site = FakeSite()
        self.addCleanup(self.site.close)
        (self.dir / "settings.json").write_text(
            '{"language": "zh", "site_speed": {"fake": {"rest": 0}}}', encoding="utf-8")   # 不受電腦語言影響
        (self.dir / "sites").mkdir()
        self.yaml = self.dir / "sites" / "fake.yaml"
        self.yaml.write_text("name: 假站\nurl_patterns: ['127']\nlist_item: a\ntitle_selector: h1\n", encoding="utf-8")
        patch = mock.patch("core.updates.SITE_PAUSE", 0.0)
        patch.start()
        self.addCleanup(patch.stop)

    def open(self):
        from gui.main_window import MainWindow
        w = MainWindow(self.dir)
        w.gw.policy.backoff_base = 0.01
        w.show()
        return w

    def pump(self, done, seconds=15):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "等太久")
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()

    def add(self, w, *numbers, title="漫畫"):
        chapters = [Chapter(f"{n}話", f"{self.site.url}/c/{n}") for n in numbers]
        return w.dl.add_task(w.registry.sites["fake"], title, chapters, self.dir / "out", f"{self.site.url}/m/1")

    # ---------- 任務清單 ----------
    def test_interrupted_task_can_be_resumed(self):
        self.site.rules = {(2, 3): "hang"}
        w = self.open()
        self.assertTrue(w.resume_bar.isHidden())
        t = self.add(w, 1, 2, 3)
        w.dl.start_task(t)
        self.pump(lambda: (2, 3) in self.site.hits)
        w.close()
        self.site.release.set()
        w.dl.pool.waitForDone()
        self.site.rules.clear()
        self.open().close()                     # 打開看一眼、沒按繼續就關掉，下次仍要提醒

        w = self.open()
        self.assertEqual([(t.title, t.state, t.message) for t in w.dl.tasks],
                         [("漫畫", TaskState.STOPPED, task_store.INTERRUPTED)])
        self.assertFalse(w.resume_bar.isHidden())
        self.site.hits.clear()
        w._on_resume()
        self.pump(lambda: w.dl.tasks[0].state == TaskState.DONE)
        self.assertTrue(w.resume_bar.isHidden())
        self.assertNotIn(1, {c for c, _ in self.site.hits}, "已完成的話不該重抓")
        w.close()
        self.assertEqual(self.open().dl.tasks, [], "完成的任務不必留著")

    def test_crash_keeps_running_task(self):
        """沒有經過正常關閉（當機、斷電），檔案裡也要有正在跑的任務。"""
        self.site.rules = {(1, 1): "hang"}
        w = self.open()
        w.dl.start_task(self.add(w, 1))
        self.pump(lambda: self.site.hits and json.loads((self.dir / "tasks.json").read_text("utf-8"))[0]["interrupted"])
        self.site.release.set()
        w.close()

    def test_other_states_and_order_survive(self):
        w = self.open()
        self.add(w, 1, title="甲")
        b, c = self.add(w, 2, title="乙"), self.add(w, 3, title="丙")
        b.state, b.message = TaskState.PARTIAL, "1 章未確認齊全"
        w.dl.swap(c, b)
        self.app.processEvents()
        w.close()
        w = self.open()
        self.assertEqual([(t.title, t.state) for t in w.dl.tasks],
                         [("甲", TaskState.QUEUED), ("丙", TaskState.QUEUED), ("乙", TaskState.PARTIAL)])
        self.assertTrue(w.resume_bar.isHidden(), "沒有被打斷的任務就不提示")
        self.assertEqual(self.site.hits, [], "不可以自己開始下載")
        w.dl.clear_finished()
        self.app.processEvents()
        w.close()
        self.assertEqual([t.title for t in self.open().dl.tasks], ["甲", "丙"])

    def test_missing_site_config_does_not_lose_task(self):
        w = self.open()
        self.add(w, 1)
        self.app.processEvents()
        w.close()
        text = self.yaml.read_text(encoding="utf-8")
        self.yaml.unlink()
        w = self.open()
        self.assertEqual(w.dl.tasks, [])
        w.close()
        self.yaml.write_text(text, encoding="utf-8")
        self.assertEqual(len(self.open().dl.tasks), 1)

    def test_strange_records_are_skipped(self):
        good = {"site": "fake", "title": "好的", "path": "x", "chapters": [["1話", "u"]], "state": "QUEUED"}
        (self.dir / "tasks.json").write_text(json.dumps(
            ["?", {}, {**good, "state": "???"}, {**good, "chapters": 5}, good]), encoding="utf-8")
        self.assertEqual([t.title for t in self.open().dl.tasks], ["好的"])

    def test_move_skips_tasks_of_other_sections(self):
        w = self.open()
        a, b, c = (self.add(w, n, title=t) for n, t in ((1, "甲"), (2, "乙"), (3, "丙")))
        b.state = TaskState.DONE
        self.app.processEvents()
        w._on_task_move(c, -1)
        self.assertEqual([t.title for t in w.dl.tasks if t is not b], ["丙", "甲"], "中間隔著已結束的也要能上移")
        w._on_task_move(c, -1)                      # 已經在最上面
        self.assertEqual([t.title for t in w.dl.tasks if t is not b], ["丙", "甲"])
        w.close()

    def test_card_follows_the_task_between_sections(self):
        w = self.open()
        t = self.add(w, 1)
        self.pump(lambda: t.task_id in w._cards)
        self.assertEqual(w._cards[t.task_id].group, "wait")
        self.site.rules = {(1, 1): "hang"}
        w.dl.start_task(t)
        self.pump(lambda: w._cards[t.task_id].group == "run")
        self.site.rules.clear()
        self.site.release.set()
        self.pump(lambda: w._cards[t.task_id].group == "end")
        self.assertEqual([w._groups[k][0].isHidden() for k in ("run", "wait", "end")], [True, True, False])
        self.assertEqual(len(w._cards), 1)
        w.close()

    # ---------- 書架 ----------
    def shelf(self, w):
        w.history.add({"title": "漫畫1", "url": f"{self.site.url}/m/1", "chapters": 3, "path": str(self.dir),
                       "time": "2026-12-01 10:00:00"})
        w._refresh_history()
        self.app.processEvents()
        return w.recent_wall

    def click(self, wall, name):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        cover = wall.cover_rect(wall.visualItemRect(wall.item(0))).translated(0, -5)
        at = wall.action_rects(cover)[name].center() if name else cover.center()
        QTest.mouseMove(wall.viewport(), at)
        QTest.mouseClick(wall.viewport(), Qt.LeftButton, Qt.NoModifier, at)

    def test_buttons_on_the_cover(self):
        self.site.comics = {1: 3}
        w = self.open()
        wall = self.shelf(w)
        with mock.patch.object(w, "_open_folder") as folder:
            self.click(wall, "")
            self.assertEqual(w.download_stack.currentIndex(), 0, "只點封面是選取，不會打開")
            self.click(wall, "folder")
            folder.assert_called_once()
            self.assertEqual(str(folder.call_args[0][0]), str(self.dir))
        self.click(wall, "open")
        self.pump(lambda: w.download_stack.currentIndex() == 1)
        self.assertEqual(w.title_label.text(), "漫畫1")
        w._close_comic()
        self.assertEqual(w.download_stack.currentIndex(), 0)
        w.close()

    def test_progress_on_the_shelf(self):
        w = self.open()
        wall = self.shelf(w)
        rec = wall.item(0).data(256)
        self.assertIsNone(w._shelf_progress(rec))
        t = self.add(w, 1, 2, 3, 4)
        t.state, t.done_chapters, t.ok_chapters = TaskState.PARTIAL, 4, 3
        w._refresh_tasks()
        self.assertEqual((w._shelf_progress(rec), w._shelf_note(rec)), (0.75, "還差 1 話"))
        t.state = TaskState.DONE
        self.assertIsNone(w._shelf_progress(rec), "抓完就不顯示進度")
        w.close()

    def test_covers_fill_the_width(self):
        w = self.open()
        wall = self.shelf(w)
        for width in (860, 1100, 1400, 1900):
            w.resize(width, 700)
            self.app.processEvents()
            cell = wall.gridSize().width()
            columns = (wall.width() - 14) // cell
            self.assertLess(wall.width() - 14 - cell * columns, columns, "右邊不該空一塊")
            self.assertLessEqual(cell, 260)
        w.close()

    # ---------- 設定與側欄 ----------
    def test_site_switch(self):
        """關掉一個網站：檔案裡的註解要留著，網址也不再認得；重開後還是關的。"""
        self.yaml.write_text("# 我的註解\n" + self.yaml.read_text(encoding="utf-8"), encoding="utf-8")
        w = self.open()
        w._set_site_enabled("fake", False)
        self.assertIsNone(w.registry.resolve(f"{self.site.url}/m/1"))
        w.close()
        self.assertIn("# 我的註解", self.yaml.read_text(encoding="utf-8"))
        w = self.open()
        self.assertFalse(w.registry.sites["fake"].enabled)
        w._set_site_enabled("fake", True)
        self.assertIsNotNone(w.registry.resolve(f"{self.site.url}/m/1"))
        w.close()

    def test_rest_is_set_per_site_and_remembered(self):
        from PySide6.QtWidgets import QPushButton, QWidget
        (self.dir / "sites" / "other.yaml").write_text("name: 別站\nurl_patterns: ['x']\n", encoding="utf-8")
        w = self.open()
        self.assertEqual((w.dl.speed_of("fake").rest, w.dl.speed_of("other").rest), (0, 2), "沒設定過的用預設 2 秒")
        plus = w.findChild(QWidget, "speed_other").findChildren(QPushButton)[-1]
        for _ in range(3):
            plus.click()
        self.assertEqual((w.dl.speed_of("fake").rest, w.dl.speed_of("other").rest), (0, 5))
        w.close()
        w = self.open()
        self.assertEqual((w.dl.speed_of("fake").rest, w.dl.speed_of("other").rest), (0, 5))
        w.close()

    def test_v17_settings_get_default_rest(self):
        (self.dir / "settings.json").write_text(
            '{"language": "zh", "site_speed": {"fake": {"images": 8, "lookups": 6}}}', encoding="utf-8")
        w = self.open()
        sp = w.dl.speed_of("fake")
        self.assertEqual((sp.images, sp.lookups, sp.rest), (8, 6, 2))
        w.close()

    def test_language_switch_is_visible_on_every_page(self):
        w = self.open()
        w.resize(w.minimumSize())
        for page in range(w.pages.count()):
            w._go(page)
            self.app.processEvents()
            for b in w.lang_buttons:
                self.assertTrue(b.isVisible())
                bottom = b.mapTo(w, b.rect().bottomRight())
                self.assertTrue(w.rect().contains(bottom), "視窗縮到最小也要看得到")
        w.lang_buttons[1].click()
        self.assertEqual((w.nav.button(0).text().strip(), [b.isChecked() for b in w.lang_buttons]), ("Download", [False, True]))
        w.lang_buttons[0].click()
        w.close()

    # ---------- 書籤更新 ----------
    def parse(self, w, comic):
        w._open_comic({"url": f"{self.site.url}/m/{comic}"})
        self.pump(lambda: w._current_url.endswith(f"/m/{comic}") and w.parse_btn.isEnabled())

    def check(self, w):
        w._on_check_clicked()
        self.pump(lambda: w._checker is None)

    def test_bookmark_update_flow(self):
        self.site.comics = {1: 3, 2: 4}
        w = self.open()
        for n in (1, 2):
            self.parse(w, n)
            w._on_add_bookmark()
        self.check(w)
        self.assertEqual(w.nav.button(3).count, 0)
        self.site.comics[1] = 5                         # 第一部多了兩話
        self.check(w)
        self.assertEqual(w.nav.button(3).count, 1)
        wall = w.bookmarks_wall
        self.assertEqual(wall.item(0).text(), "漫畫1", "有新話的排最前面")
        self.assertIn("第5話", w._bookmark_note(w.bookmarks.items[1]))
        w.close()

        w = self.open()                                 # 重開後標示還在
        self.assertEqual(w.nav.button(3).count, 1)
        self.parse(w, 1)
        self.assertEqual([i.text() for i in w.chapter_grid.selectedItems()], ["第5話", "第4話"])
        self.assertIn("新的 2 話", w.info_label.text())
        self.assertEqual(w.nav.button(3).count, 0, "打開看過就不再提醒")
        w.close()

    def test_auto_check_respects_setting_and_interval(self):
        self.site.comics = {1: 1}
        w = self.open()
        w.bookmarks.add({"title": "漫畫1", "url": f"{self.site.url}/m/1"})
        w._set_auto_check(False)
        w._auto_check()
        self.assertIsNone(w._checker)
        w._set_auto_check(True)
        self.assertIsNotNone(w._checker)
        self.pump(lambda: w._checker is None)
        w._auto_check()
        self.assertIsNone(w._checker, "剛檢查過，不該再連網")
        w.close()

    def test_bookmark_removed_while_checking(self):
        self.site.comics = {1: 1}
        w = self.open()
        w.bookmarks.add({"title": "漫畫1", "url": f"{self.site.url}/m/1"})
        w._refresh_bookmarks()
        w._on_check_clicked()
        w.bookmarks.remove("url", f"{self.site.url}/m/1")
        self.pump(lambda: w._checker is None)
        self.assertEqual(w.updates.checked(f"{self.site.url}/m/1"), 0)
        w.close()

    def test_close_while_checking(self):
        self.site.comics = {n: 1 for n in range(5)}
        w = self.open()
        for n in range(5):
            w.bookmarks.add({"title": str(n), "url": f"{self.site.url}/m/{n}"})
        with mock.patch("core.updates.SITE_PAUSE", 60.0):
            w._on_check_clicked()
            self.pump(lambda: self.site.listed)
            started = time.monotonic()
            w.close()
        self.assertLess(time.monotonic() - started, 2)
        self.assertFalse(w.still_busy())


if __name__ == "__main__":
    unittest.main()
