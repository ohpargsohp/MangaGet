"""一鍵更新：下載、核對、換檔案、退回舊版。用本機假 GitHub 和假程式，不會連到真的網站。"""

import hashlib
import io
import json
import os
import sys
import tarfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from core import VERSION, updater, version
from tests.helper import NEXT, Case, qt_app
from tests.test_manage import ManageCase


def package(text="new", evil=""):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in ("MangaGet.exe", "_internal/lib.dll", "LICENSE.txt"):
            z.writestr(f"MangaGet/{name}", f"{text} {name}" * 30000)
        if evil:
            z.writestr(evil, "x")
    return out.getvalue()


def linux_package(text="new", evil=None):
    """evil 是 (名稱, 指到哪裡)，壓縮檔裡放一個連結。"""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name in ("MangaGet", "_internal/lib.so.1", "LICENSE.txt"):
            data = f"{text} {name}".encode() * 30000
            info = tarfile.TarInfo(f"MangaGet/{name}")
            info.size, info.mode = len(data), 0o755 if name == "MangaGet" else 0o644
            t.addfile(info, io.BytesIO(data))
        for name, to in [("MangaGet/_internal/lib.so", "lib.so.1"), *([evil] if evil else [])]:
            info = tarfile.TarInfo(name)
            info.type, info.linkname = tarfile.SYMTYPE, to
            t.addfile(info)
    return out.getvalue()


class WindowsWay:
    """不管在哪種系統上跑測試，都照 Windows 的檔名走一遍；Linux 的另外有一組。"""
    WAY = "win32"

    def setUp(self):
        super().setUp()
        p = mock.patch.multiple(updater, **updater.WAYS[self.WAY])
        p.start()
        self.addCleanup(p.stop)


class FakeGitHub:
    def __init__(self, test, data, number=NEXT, digest=None, cut=0, size=None):
        self.data, self.cut, self.ranges = data, cut, []
        fake = self
        name = f"MangaGet-v{number}-{updater.PACKAGE}"

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.path.endswith(updater.PACKAGE):
                    return fake.send(self)
                body = json.dumps({"tag_name": f"v{number}", "assets": [{
                    "name": name, "size": len(data) if size is None else size, "browser_download_url": f"{fake.url}dl/{name}",
                    "digest": f"sha256:{digest or hashlib.sha256(data).hexdigest()}"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        s = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{s.server_port}/"
        threading.Thread(target=s.serve_forever, daemon=True).start()
        test.addCleanup(s.server_close)
        test.addCleanup(s.shutdown)
        for target, value in ((version, "LATEST_API"), (updater, "SOURCE")):
            p = mock.patch.object(target, value, self.url)
            p.start()
            test.addCleanup(p.stop)

    def send(self, h):
        start = int((h.headers.get("Range") or "bytes=0-")[6:-1])
        self.ranges.append(start)
        h.send_response(206 if start else 200)
        h.send_header("Content-Length", str(len(self.data) - start))
        h.end_headers()
        if self.cut:                # 送到一半斷線
            self.cut -= 1
            h.wfile.write(self.data[start:start + (len(self.data) - start) // 2])
            h.close_connection = True
        else:
            h.wfile.write(self.data[start:])


class PrepareTest(WindowsWay, Case):
    def setUp(self):
        super().setUp()
        self.app = qt_app()
        (self.dir / "shelf.json").write_text("mine")

    def run_it(self):
        u, got = updater.Updater(self.dir), {}
        u.failed.connect(lambda why: got.update(failed=why))
        u.ready.connect(lambda: got.update(ready=True))
        u.run()
        return got

    def test_ready_and_resumes_after_a_drop(self):
        gh = FakeGitHub(self, package(), cut=2)
        with mock.patch.object(updater.threading.Event, "wait", lambda *_: False):
            self.assertEqual(self.run_it(), {"ready": True})
        self.assertEqual(len(gh.ranges), 3)
        self.assertGreater(gh.ranges[1], 0, "接著上次的地方抓")
        for name in ("new", "helper"):
            self.assertTrue((self.dir / "_update" / name / "MangaGet" / "MangaGet.exe").is_file())
        self.assertEqual(sorted(p.name for p in (self.dir / "_update").iterdir()), ["helper", "new"], "壓縮檔用完要清掉")

    def test_nothing_is_left_when_it_fails(self):
        for what, kw in (("不一樣", {"digest": "0" * 64}), ("最新版", {"number": VERSION}), ("內容不對", {"size": 10}),
                         ("空間", {})):
            with self.subTest(what), mock.patch("core.updater.shutil.disk_usage") as disk:
                disk.return_value.free = 0 if what == "空間" else 10 ** 12
                FakeGitHub(self, package(), **kw)
                self.assertIn(what, self.run_it()["failed"])
                self.assertEqual([p.name for p in self.dir.iterdir()], ["shelf.json"])

    def test_zip_cannot_write_elsewhere(self):
        for evil in ("../evil.txt", "MangaGet/../../evil.txt", "other/x.txt", "MangaGet/C:/x"):
            with self.subTest(evil):
                FakeGitHub(self, package(evil=evil))
                self.assertIn("內容不對", self.run_it()["failed"])

    def test_only_our_own_release_files(self):
        good = {"name": "MangaGet-v3.0.1-windows-x64.zip", "size": 5, "digest": "sha256:" + "a" * 64,
                "browser_download_url": updater.SOURCE + "v3.0.1/MangaGet-v3.0.1-windows-x64.zip"}
        self.assertEqual(updater.read_release({"tag_name": "v3.0.1", "assets": [good]}).number, "3.0.1")
        for bad in ({"digest": None}, {"digest": "md5:1"}, {"browser_download_url": "https://example.com/a.zip"}, {"name": "x.zip"}):
            with self.assertRaises(updater.UpdateError):
                updater.read_release({"tag_name": "v3.0.1", "assets": [good | bad]})

    def test_next_update_works_while_ai_apps_stay_open(self):
        """更新時 AI 接著：舊檔案還在用、刪不掉。v68 以前，下一次更新會一直失敗。"""
        busy, real = self.dir / "_update" / "old" / "MangaGet.exe", updater.shutil.rmtree
        busy.parent.mkdir(parents=True)
        busy.write_text("in use")
        with mock.patch("core.updater.shutil.rmtree"):              # 一樣都刪不掉
            FakeGitHub(self, package())
            self.assertEqual(self.run_it(), {"ready": True})
        aside = [p for p in self.dir.glob("_update-*") if (p / "old" / "MangaGet.exe").exists()]
        self.assertEqual(len(aside), 1, "搬到旁邊，還在用的那一份不能不見")
        self.assertTrue((self.dir / "_update" / "new" / "MangaGet" / "MangaGet.exe").is_file())
        real(self.dir / "_update")
        self.assertTrue(updater.leftovers(self.dir), "AI 關掉之後，下次打開要清掉")
        updater.clean_up(self.dir)
        self.assertEqual((updater.leftovers(self.dir), (self.dir / "shelf.json").read_text()), (False, "mine"))
        (self.dir / "_update").mkdir()
        with mock.patch("core.updater.shutil.rmtree"), mock.patch("core.updater.os.rename", side_effect=PermissionError):
            self.assertIn("AI 程式完全關掉", self.run_it()["failed"], "連搬都搬不動，才請使用者處理")


class FakeApp:
    """假裝打開程式。ok：會不會說「我開好了」。"""

    def __init__(self, base, ok=True, code=None):
        self.code, self.killed = code, False
        if ok:
            updater.say_ok(base)

    def poll(self):
        return self.code

    def kill(self):
        self.killed, self.code = True, 1

    def wait(self, _=None):
        return self.code


class SwapTest(WindowsWay, Case):
    def setUp(self):
        super().setUp()
        self.base = self.dir / "app"
        for root, text in ((self.base, "old"), (self.base / "_update" / "new" / "MangaGet", "new")):
            (root / "_internal").mkdir(parents=True)
            (root / "_internal" / "lib.dll").write_text(text)
            (root / updater.EXE).write_text(text)
        (self.base / "shelf.json").write_text("mine")
        (self.base / "sites").mkdir()
        self.opened = []

    def finish(self, **app):
        def spawn(exe, *args):
            self.opened.append((exe.read_text(), args))
            return FakeApp(self.base, **(app if args else {"ok": False}))
        return updater.finish(self.base, 0, spawn=spawn, start_wait=1)

    def now(self):
        self.assertEqual((self.base / "shelf.json").read_text(), "mine")
        self.assertTrue((self.base / "sites").is_dir())
        return {(self.base / n).read_text() for n in (updater.EXE, "_internal/lib.dll")}

    def test_success(self):
        self.assertEqual(self.finish(), 0)
        self.assertEqual(self.now(), {"new"})
        self.assertFalse((self.base / updater.FINISH_CMD).exists())
        self.assertTrue(updater.clean(self.base))
        self.assertEqual(updater.why_failed(self.base), "")

    def test_new_version_that_does_not_open_is_undone(self):
        for app in ({"ok": False, "code": 1}, {"ok": False}):       # 自己關掉；一直沒消息
            with self.subTest(app):
                self.setUp()
                self.assertEqual(self.finish(**app), 1)
                self.assertEqual(self.now(), {"old"})
                self.assertEqual([t for t, _ in self.opened], ["new", "old"])
                self.assertIn("新版打不開", updater.why_failed(self.base))

    def test_locked_file_is_undone(self):
        real = updater.os.rename

        def rename(a, b):
            if str(a).endswith("/" + updater.EXE if os.sep == "/" else "\\" + updater.EXE) and "_update" not in str(a):
                raise PermissionError("locked")
            real(a, b)
        with mock.patch("core.updater.os.rename", rename), mock.patch("core.updater.time.monotonic", side_effect=iter(range(0, 10 ** 6, 30))):
            self.assertEqual(self.finish(), 1)
        self.assertEqual(self.now(), {"old"})
        self.assertIn("佔住", updater.why_failed(self.base))

    def test_interrupted_anywhere_can_be_finished(self):
        """換到一半停電：在每一步都斷一次，再點「完成更新」都要能接著做完。"""
        class PowerCut(BaseException):
            pass
        for step in range(1, 5):
            with self.subTest(step):
                self.setUp()
                real, left = updater.os.rename, [step]

                def rename(a, b, real=real, left=left):
                    left[0] -= 1
                    if not left[0]:
                        raise PowerCut
                    real(a, b)
                with mock.patch("core.updater.os.rename", rename), self.assertRaises(PowerCut):
                    self.finish()
                self.assertTrue((self.base / updater.FINISH_CMD).exists())
                self.assertEqual(self.finish(), 0)
                self.assertEqual(self.now(), {"new"})
                self.assertFalse((self.base / updater.FINISH_CMD).exists())

    def test_undo_interrupted_goes_on_undoing(self):
        """新版打不開，退回時檔案又被佔住：之後要接著退，不能再去開那個打不開的新版，也不能留下新舊混在一起的。"""
        real, broken = updater.os.rename, []

        def rename(a, b):
            if broken and str(a) == str(self.base / "_internal"):
                raise PermissionError("locked")
            real(a, b)

        def spawn(exe, *args):
            broken.append(1)
            return FakeApp(self.base, ok=False, code=1)
        with mock.patch("core.updater.os.rename", rename), mock.patch("core.updater.time.sleep"), \
                mock.patch("core.updater.time.monotonic", side_effect=iter(range(0, 10 ** 6, 15))):
            self.assertEqual(updater.finish(self.base, 0, spawn=spawn, start_wait=1), 1)
        self.assertTrue((self.base / updater.FINISH_CMD).exists())
        self.assertEqual(self.finish(), 1)
        self.assertEqual(self.opened, [("old", ())], "只打開舊版")
        self.assertEqual(self.now(), {"old"})
        self.assertFalse((self.base / updater.FINISH_CMD).exists())
        self.assertIn("新版打不開", updater.why_failed(self.base))

    def test_opening_the_app_halfway_hands_over(self):
        helper = self.base / "_update" / "helper" / "MangaGet" / updater.EXE
        cmd = self.base / updater.FINISH_CMD
        with mock.patch("core.updater.hand_over") as go:
            self.assertFalse(updater.unfinished(self.base, ["x"]), "平常沒有這回事")
            cmd.write_text("x")
            helper.parent.mkdir(parents=True)
            helper.write_text("new")
            self.assertFalse(updater.unfinished(self.base, ["x", updater.ARG_AFTER, "30"]), "helper 自己打開的")
            self.assertTrue(updater.unfinished(self.base, ["x"]))
            self.assertEqual(go.call_count, 1)
            updater.clean_up(self.base)
            self.assertTrue(helper.exists(), "還沒做完，暫存檔不能清")
            lock = updater._helper_lock(self.base)
            self.assertTrue(lock.tryLock(0))
            self.assertTrue(updater.unfinished(self.base, ["x"]))
            self.assertEqual(go.call_count, 1, "helper 還在做，不要再開一個")
            self.assertEqual(self.finish(), 1, "第二個 helper 什麼都不做")
            self.assertEqual(self.now(), {"old"})
            lock.unlock()
            helper.unlink()
            self.assertFalse(updater.unfinished(self.base, ["x"]))
            self.assertFalse(cmd.exists())

    def test_waits_for_the_old_one_to_close(self):
        import subprocess
        import sys
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.2)"])
        threading.Thread(target=p.wait, daemon=True).start()
        start = time.monotonic()
        self.assertTrue(updater._wait_gone(p.pid, 10))
        self.assertGreater(time.monotonic() - start, 0.8)


@unittest.skipIf(sys.platform == "win32", "Linux 的檔案權限和連結，在 Windows 上做不出來")
class LinuxPrepareTest(WindowsWay, Case):
    WAY = "linux"
    run_it = PrepareTest.run_it

    def setUp(self):
        super().setUp()
        self.app = qt_app()

    def test_ready(self):
        FakeGitHub(self, linux_package())
        self.assertEqual(self.run_it(), {"ready": True})
        for name in ("new", "helper"):
            here = self.dir / "_update" / name / "MangaGet"
            self.assertTrue(os.access(here / "MangaGet", os.X_OK), "要能執行")
            self.assertEqual(os.readlink(here / "_internal/lib.so"), "lib.so.1")

    def test_nothing_can_be_written_elsewhere(self):
        for evil in (("MangaGet/x", "/etc/passwd"), ("MangaGet/x", "../../../x"), ("other/x", "y"), ("MangaGet/../../x", "y")):
            with self.subTest(evil):
                FakeGitHub(self, linux_package(evil=evil))
                self.assertIn("內容不對", self.run_it()["failed"])
                self.assertEqual(list(self.dir.iterdir()), [])

    def test_a_broken_file_is_not_installed(self):
        FakeGitHub(self, linux_package()[:-5000])
        self.assertIn("failed", self.run_it())
        self.assertEqual(list(self.dir.iterdir()), [])


@unittest.skipIf(sys.platform == "win32", "Windows 不能執行沒有副檔名的檔案")
class LinuxSwapTest(SwapTest):
    WAY = "linux"

    def test_the_note_starts_the_helper(self):
        """停電後，點那個檔案就接著做完。資料夾名稱有空白、中文也要可以。"""
        import subprocess
        base = self.dir / "我的 漫畫"
        helper = base / "_update/helper/MangaGet/MangaGet"
        helper.parent.mkdir(parents=True)
        helper.write_text('#!/bin/sh\nprintf "%s|" "$@"')
        helper.chmod(0o755)
        updater._leave_note(base / updater.FINISH_CMD)
        got = subprocess.run([str(base / updater.FINISH_CMD)], cwd="/", capture_output=True, text=True, check=True).stdout
        self.assertEqual(got, f"{updater.ARG_FINISH}|{base.resolve()}|0|")

    def test_an_ended_program_nobody_collected_counts_as_gone(self):
        import subprocess
        p = subprocess.Popen(["true"])
        self.addCleanup(p.wait)
        self.assertTrue(updater._wait_gone(p.pid, 5))


class WindowTest(WindowsWay, ManageCase):
    def press(self, **github):
        FakeGitHub(self, package(), **github)
        w = self.w
        w._settings["newest"] = NEXT
        w._refresh_version()
        self.assertIn(f"v{NEXT}", w.new_version_btn.text())
        with mock.patch.object(w, "_can_update", return_value=True):
            w.new_version_btn.click()

    def test_only_promises_what_this_copy_can_do(self):
        """Linux 版和原始碼版不會自己換新，不能說「按一下就好」。"""
        w = self.w
        w._settings["newest"] = NEXT
        for can, want in ((True, "自己下載"), (False, "下載頁面")):
            with mock.patch.object(w, "_self_updating", return_value=can):
                w._refresh_version()
            self.assertIn(want, w.version_hint.text())
        with mock.patch.object(w, "_open_download_page") as page:
            w.new_version_btn.click()
            self.assertTrue(page.called)

    def test_one_click_closes_and_remembers_downloads(self):
        w = self.w
        self.site.rules = {(1001, 1): "hang"}
        self.parse(1)
        self.select("第1話")
        w._on_download()
        self.pump(lambda: self.site.hits)
        app = FakeApp(self.dir, ok=False)
        with mock.patch("gui.update_dialog.updater.hand_over", return_value=app), \
                mock.patch("gui.update_dialog.updater.helper_is_up", return_value=True):
            self.press()
        self.assertFalse(w.isVisible())
        self.site.rules = {}
        w = self.w = self.open()
        w.after_start(True)
        self.assertIn(f"v{VERSION}", w.toast.words.text())
        self.finish()
        self.assertTrue((self.comic / "第1話" / ".done").exists(), "更新前正在抓的要接著抓")
        self.assertNotIn("resume", w._settings)

    def test_says_whether_ai_apps_have_to_be_reopened(self):
        w = self.w

        def after(**settings) -> str:
            w._settings.update(settings)
            w.after_start(True)
            return w.toast.words.text()
        self.assertEqual(after(), f"已經更新到 v{VERSION}", "沒有在用 AI 的，不用講")
        self.assertIn("不用重開", after(ai={"on": True}))
        self.assertIn("完全關掉再打開", after(ai_face="older"))
        self.assertIn("不用重開", after(), "記住這一版的樣子了")
        del w._settings["ai_face"]
        self.assertIn("完全關掉再打開", after(), "從 v68 以前更新上來")

    def test_failure_keeps_everything_open(self):
        with mock.patch("gui.main_window.QMessageBox.exec") as box, \
                mock.patch("gui.update_dialog.updater.hand_over") as go:
            self.press(digest="0" * 64)
        self.assertTrue(box.called and self.w.isVisible() and not go.called)
        self.assertFalse((self.dir / "_update").exists())

    def test_blocked_helper_does_not_close_the_app(self):
        with mock.patch("gui.main_window.QMessageBox.exec") as box, \
                mock.patch("gui.update_dialog.updater.hand_over", return_value=FakeApp(self.dir, ok=False, code=1)):
            self.press()
        self.assertTrue(box.called and self.w.isVisible())

    def test_undone_update_is_explained(self):
        (self.dir / "_update").mkdir()
        (self.dir / "_update" / "failed").write_text("start")
        self.w.after_start(False)
        self.assertIn("已經換回", self.w.toast.words.text())

    def test_source_copy_opens_the_page(self):
        self.w._settings["newest"] = NEXT
        with mock.patch("gui.main_window.QDesktopServices.openUrl") as url:
            self.w._on_version_clicked()
        self.assertEqual(url.call_args[0][0].toString(), version.DOWNLOAD_PAGE)


if __name__ == "__main__":
    unittest.main()
