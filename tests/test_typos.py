"""網站把號碼打錯的話（第 329 話後面接「第12319話」）：不自動選、不算新的、不卡在下載清單上。"""

import threading
import unittest

from tests.test_sources import TwoSites
from core.chapters import looks_huge, typos
from core.download_manager import TaskState
from core.parser_engine import Chapter
from core.sources import SourceBook
from gui.widgets import STATUS_ROLE

TYPO = "第12319話"


class TypoRuleTest(unittest.TestCase):
    def odd(self, *titles):
        return [titles[i] for i in sorted(typos(list(titles)))]

    def test_only_absurd_jumps(self):
        self.assertEqual(self.odd(TYPO, "第329話", "第328話", "番外12319"), [TYPO])
        self.assertEqual(self.odd("第1131話", "第1130話", "第1話"), [])          # 真的很長的漫畫
        self.assertEqual(self.odd("第1200話", "第900話"), [])                     # 網站中間少放一段
        self.assertEqual(self.odd("第300話", "第3話"), [])
        self.assertEqual(self.odd(TYPO), [])                                      # 只有一話，沒得比
        self.assertEqual(self.odd("第13卷", "第12卷", "虫男上", "D坂杀人事件下篇"), [])    # 整部都沒有第幾話
        self.assertEqual(self.odd(), [])
        self.assertTrue(looks_huge(TYPO))
        self.assertFalse(looks_huge("第329話") or looks_huge("番外"))


class TypoTest(TwoSites):
    def setUp(self):
        super().setUp()
        self.site.typos = {1: TYPO}

    def bad(self):
        return Chapter(TYPO, f"{self.site.url}/c/1999")

    def alone(self, chapter, **more):
        w = self.w
        t = w.dl.add_task(w.registry.sites["fake"], "漫畫1", [chapter], self.comic, source_url=self.url(1), **more)
        w.dl.start_task(t)
        self.finish()
        return t

    def test_grid_marks_it_and_select_new_skips_it(self):
        self.parse(1)
        w = self.w
        first = w._chapter_items()[0]
        self.assertEqual((first.text(), first.data(STATUS_ROLE)), (TYPO, "typo"))
        self.assertIn("打錯", first.toolTip())
        w._select_new()
        self.assertEqual([i.text() for i in w._chapter_items() if i.isSelected()], ["第3話", "第2話", "第1話"])
        w._on_download()
        self.finish()
        w._mark_downloaded()
        self.assertIn("全部 3 話都抓好了", w.hero.progress.text() + w.hero.progress.toolTip())

    def test_stuck_task_becomes_done(self):
        t = self.alone(self.bad())
        self.assertEqual(t.state, TaskState.DONE)
        self.assertIn(TYPO, t.text())

    def test_other_empty_chapters_still_count_as_missing(self):
        self.assertEqual(self.alone(Chapter("第329話", f"{self.site.url}/c/1999")).state, TaskState.PARTIAL)

    def test_not_skipped_when_the_list_does_not_agree(self):
        self.site.comics[1] = 500                   # 清單讀不到：不確定，不要亂跳過
        self.assertEqual(self.alone(self.bad()).state, TaskState.PARTIAL)

    def test_downloads_it_when_the_site_really_has_it(self):
        t = self.alone(Chapter(TYPO, f"{self.site.url}/c/1003"))
        self.assertEqual(t.state, TaskState.DONE)
        self.assertTrue((self.comic / TYPO / "001.jpg").exists())

    def test_not_a_new_chapter(self):
        book, url = self.w.updates, self.url(1)
        old = [Chapter("第2話", "/c/1002"), Chapter("第1話", "/c/1001")]
        book.record(url, old)
        self.assertEqual([c.title for c in book.record(url, [self.bad(), Chapter("第3話", "/c/1003")] + old)], ["第3話"])

    def test_moving_to_another_site_leaves_it_behind(self):
        w = self.w
        self.site.search = {"漫畫1": [(1, "漫畫1")]}
        self.big.search = {"漫畫1": [(11, "漫畫1")]}
        self.shelve("漫畫1", self.url(1), "第1話")
        w.dl.add_task(w.registry.sites["fake"], "漫畫1", [self.bad(), Chapter("第3話", f"{self.site.url}/c/1003")],
                      self.comic, source_url=self.url(1))
        d = self.rescan()
        self.assertEqual(d.rows[0].pick, "big")
        self.accept(d)
        self.assertEqual([(c.title, t.cfg.key) for t in w.dl.tasks for c in t.chapters], [("第3話", "big")])


class LockTest(TwoSites):
    def test_queue_survives_edits_while_workers_look_at_it(self):
        """一邊加、換、刪、清，一邊有執行緒在挑下一部。"""
        dl, errors, stop = self.w.dl, [], threading.Event()

        def look():
            while not stop.is_set():
                try:
                    dl._dispatch()
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)
        threads = [threading.Thread(target=look) for _ in range(2)]
        for t in threads:
            t.start()
        for n in range(40):
            a, b = self.task("fake", f"a{n}", 1), self.task("big", f"b{n}", 1)
            c = self.task("big", f"c{n}", 1)
            dl.swap(a, b)
            dl.swap_in(a, [c], False)
            dl.swap_back(a, [c], False)
            dl.remove(b)
        a.state = TaskState.DONE
        dl.clear_finished()
        stop.set()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertNotIn(a, dl.tasks)

    def test_source_book_written_from_many_threads(self):
        book = SourceBook(self.dir / "sources.json")
        errors = []

        def write(k):
            try:
                for i in range(200):
                    book.put(self.dir / f"{k}-{i}", "fake", "u", [])
                    if i % 40 == 0:
                        book.save()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=write, args=(k,)) for k in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((errors, len(book._all)), ([], 800))


if __name__ == "__main__":
    unittest.main()
