"""書架上的話數、下載順序、新版提醒、忙線時不連網（v20）。"""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from tests.helper import JPG, NEXT, Case
from tests.test_window import WindowTest as _Window
from core import VERSION, chapter_store, version
from core.version import key
from core.chapter_store import safe_name
from core.parser_engine import Chapter, reading_order


class NameTest(unittest.TestCase):
    def test_names_windows_refuses(self):
        for bad, good in (("CON", "CON_"), ("con", "con_"), ("nul.txt", "nul_.txt"), ("COM1", "COM1_"),
                          ("a\tb\n", "a_b"), ("第1话.", "第1话"), ("..", "untitled"), (" . ", "untitled"), ("", "untitled")):
            self.assertEqual(safe_name(bad), good, repr(bad))
        self.assertEqual(len(safe_name("話" * 400)), 240)

    def test_ordinary_names_stay(self):
        """改到平常的名字，舊資料夾就會認不得、整話重抓。"""
        for name in ("第1话", "第58.5話", "第1话…", "CONAN", "Console", "com10", "外传：第3话  莲华与吡", "A.B (2)"):
            self.assertEqual(safe_name(name), name)
        self.assertEqual(safe_name('a/b\\c:d*e?f"g<h>i|j'), "a_b_c_d_e_f_g_h_i_j")

    def test_names_really_work_on_this_computer(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("CON", "aux.jpg", "a\tb", "第1话."):
                folder = Path(tmp) / safe_name(name)
                folder.mkdir()
                (folder / "001.jpg").write_bytes(JPG)
                self.assertTrue((folder / "001.jpg").exists())


class OrderTest(unittest.TestCase):
    def order(self, *titles):
        return [c.title for c in reading_order([Chapter(t, t) for t in titles])]

    def test_new_first_is_reversed(self):
        self.assertEqual(self.order("第3话", "番外1", "第2话", "第1话", "第2卷", "第1卷"),
                         ["第1卷", "第2卷", "第1话", "第2话", "番外1", "第3话"])

    def test_old_first_is_kept(self):
        self.assertEqual(self.order("第1話", "第2話", "番外1", "第3話"), ["第1話", "第2話", "番外1", "第3話"])

    def test_no_numbers(self):
        self.assertEqual(self.order("下", "上"), ["上", "下"])
        self.assertEqual(self.order(), [])


class CountTest(Case):
    def test_count(self):
        for n in (1, 2, 3):
            f = self.dir / f"{n}話"
            f.mkdir()
            (f / "001.jpg").write_bytes(JPG)
            if n < 3:
                chapter_store.mark_complete(f, 1, "u")
        (self.dir / "note.txt").write_text("x")
        self.assertEqual(chapter_store.count_saved(self.dir), (2, 1))
        self.assertEqual(chapter_store.count_saved(self.dir / "沒有"), (0, 0))


class ShelfTest(_Window):
    """借用 WindowTest 的準備工作；它自己的測試不要再跑一次。"""

    def note(self, w):
        return w._shelf_note(w.shelf.all()[0])

    def parse(self, w, comic):
        w._open_comic({"url": f"{self.site.url}/m/{comic}"})
        self.pump(lambda: w._current_url.endswith(f"/m/{comic}") and w.parse_btn.isEnabled())

    def get(self, w, *titles):
        for it in w._chapter_items():
            it.setSelected(it.text() in titles)
        w._on_download()
        self.pump(lambda: all(t.state.name == "DONE" for t in w.dl.tasks) and not w.dl.tasks[-1]._submitted)

    def start_order(self):
        seen = []
        for _t, path in self.site.times:
            if path.startswith("/c/") and path not in seen:
                seen.append(path)
        return [int(p.rsplit("/", 1)[1]) - 1000 for p in seen]

    def test_shelf_shows_what_is_on_disk(self):
        """v19：第二次只補 1 話，書架就變成只寫「1 話」。"""
        import shutil
        self.site.comics = {1: 4}
        w = self.open()
        w.download_root = self.dir / "Comic"
        self.parse(w, 1)
        self.get(w, "第1話", "第2話", "第3話")
        self.parse(w, 1)
        self.get(w, "第4話")
        self.pump(lambda: self.note(w).endswith("4 話"))
        old = self.dir / "Comic" / "漫畫1" / "舊的"            # 別的工具抓的，沒有標記
        old.mkdir()
        w._go(0)
        self.pump(lambda: self.note(w) == "4 話，1 話待核對")
        old.rmdir()
        w._go(0)
        self.pump(lambda: self.note(w).endswith("　4 話"))
        w.dl.clear_finished()
        self.assertTrue(self.note(w).endswith("4 話"), "清掉任務，話數也要在")
        self.assertEqual(self.start_order(), [1, 2, 3, 4], "從第 1 話開始抓")
        w.close()

        shutil.rmtree(self.dir / "Comic" / "漫畫1" / "第4話")       # 自己在檔案總管刪掉
        w = self.open()
        self.pump(lambda: self.note(w).endswith("3 話"))
        shutil.rmtree(self.dir / "Comic")
        w._go(0)
        self.pump(lambda: self.note(w) == "還沒下載")
        w.close()

    def test_newest_first_can_be_chosen(self):
        self.site.comics = {1: 3}
        w = self.open()
        w.download_root = self.dir / "Comic"
        w._set_oldest_first(False)
        self.parse(w, 1)
        self.get(w, "第1話", "第3話")
        self.assertEqual(self.start_order(), [3, 1])
        self.assertFalse(json.loads((self.dir / "settings.json").read_text(encoding="utf-8"))["oldest_first"])
        w.close()

    # ---------- 網站要求暫停 ----------
    def test_nothing_touches_a_site_that_asked_us_to_wait(self):
        self.site.comics = {1: 3}
        w = self.open()
        w.bookmarks.add({"title": "漫畫1", "url": f"{self.site.url}/m/1"})
        w.dl.gate_of("fake").hold(60, told=True)
        with mock.patch("gui.main_window.QMessageBox.warning") as box:
            w.url_input.setText(f"{self.site.url}/m/1")
            w._on_parse()
            self.pump(lambda: box.called)
        self.assertRegex(box.call_args[0][2], r"約 (59|60) 秒")
        w._want_cover(f"{self.site.url}/m/1", "漫畫1")
        w._on_check_clicked()
        end = time.monotonic() + 0.8
        self.pump(lambda: time.monotonic() > end)
        self.assertEqual(self.site.requests, 0)
        w.close()
        w.covers.pool.waitForDone(3000)
        self.assertFalse(w.still_busy(), "等待中也要能馬上關掉")

    # ---------- 新版提醒 ----------
    def github(self, tag, code=200):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                body = json.dumps({"tag_name": tag}).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        s = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return mock.patch.object(version, "LATEST_API", f"http://127.0.0.1:{s.server_port}/")

    def ask(self, w):
        w._auto_check_version()
        self.assertIsNotNone(w._version_checker)
        self.pump(lambda: w._version_checker is None)

    def test_new_version_is_shown_and_remembered(self):
        w = self.open()
        self.assertTrue(w.new_version_btn.isHidden())
        with self.github(f"v{NEXT}"):
            self.ask(w)
        self.assertFalse(w.new_version_btn.isHidden())
        self.assertIn(f"v{NEXT}", w.new_version_btn.text())
        w._auto_check_version()
        self.assertIsNone(w._version_checker, "一天只問一次")
        with mock.patch("gui.main_window.QDesktopServices.openUrl") as url:
            w.new_version_btn.click()
        self.assertEqual(url.call_args[0][0].toString(), version.DOWNLOAD_PAGE)
        w.close()
        w = self.open()
        self.assertFalse(w.new_version_btn.isHidden())
        w._set_language("en")
        self.assertIn("Update", w.new_version_btn.text())
        w.close()

    def test_order_of_versions(self):
        """1.0.0 以前只有一個數字（v73），一定比 1.0.0 舊；看不懂的標籤不能當成新版。"""
        line = ["72", "73", "1.0.0", "1.0.1", "1.0.10", "1.2.0", "1.10.0", "2.0.0"]
        self.assertEqual(sorted(reversed(line), key=key), line)
        self.assertEqual([version.version_number(f"v{n}") for n in line], line)
        for tag in ("1.0.1", "v1.0", "v1.0.1-beta", "v01.0.1", "v1.0.1.1", "v１.0.1", "v1.0.99999", "v1.0.1\n", "v0.0.0", "v", "", None, 101):
            self.assertEqual(version.version_number(tag), "", repr(tag))
        self.assertTrue(version.newer(NEXT))
        self.assertFalse(version.newer(VERSION) or version.newer("9999") or version.newer(""))

    def test_settings_from_before_three_part_versions(self):
        """v73 存的是整數。讀得懂，也不要改掉它：退回舊版時還用得到。"""
        w = self.open()
        w._settings["latest_version"] = 99
        w._refresh_version()
        self.assertTrue(w.new_version_btn.isHidden())
        with self.github(f"v{NEXT}"):
            self.ask(w)
        self.assertEqual((w._settings["latest_version"], w._settings["newest"]), (99, NEXT))
        w.close()

    def test_same_version_failure_and_switch(self):
        w = self.open()
        with self.github(f"v{VERSION}"):
            self.ask(w)
        self.assertTrue(w.new_version_btn.isHidden())
        self.assertIn("已經是最新版", w.version_hint.text())
        for tag, code in ((f"v{NEXT}", 403), ("nightly", 200), (None, 200)):
            w._settings["version_checked"] = 0
            with self.github(tag, code):
                self.ask(w)
            self.assertIn("問不到", w.version_hint.text())
            self.assertTrue(w.new_version_btn.isHidden())
        w._set_version_check(False)
        w._settings["version_checked"] = 0
        w._auto_check_version()
        self.assertIsNone(w._version_checker)
        w.close()


for _name in dir(_Window):                      # 只留上面新寫的
    if _name.startswith("test_") and _name not in ShelfTest.__dict__:
        setattr(ShelfTest, _name, None)
del _Window


if __name__ == "__main__":
    unittest.main()
