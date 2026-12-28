"""啟動時放置內建檔案，以及關閉視窗。"""

import json
import os
import shutil
import struct
import subprocess
import sys
import textwrap
import time
import unittest
from unittest import mock

from PySide6.QtGui import QImage

import main
from core.site_registry import SiteRegistry
from gui import theme
from tests.helper import ROOT, Case, FakeSite, qt_app

BUILTIN = {p.stem for p in (ROOT / "sites").glob("[!_]*.yaml")}


class SeedCase(Case):
    def setUp(self):
        super().setUp()
        self.res, self.base = self.dir / "res", self.dir / "app"
        self.base.mkdir()
        for sub in ("sites", "plugins"):
            shutil.copytree(ROOT / sub, self.res / sub, ignore=shutil.ignore_patterns("__pycache__"))

    def sites(self):
        main.seed_portable_data(self.base, self.res)
        r = SiteRegistry(self.base / "sites")
        r.load()
        return r


class SeedTest(SeedCase):
    def test_deleted_site_stays_deleted(self):
        self.sites().delete("8comic")
        self.assertNotIn("8comic", self.sites().sites)
        (self.base / "sites" / "dm5.yaml").unlink()     # 在檔案總管直接刪也一樣
        self.assertEqual(set(self.sites().sites), BUILTIN - {"8comic", "dm5"})

    def test_new_builtin_is_added_later(self):
        self.sites().delete("8comic")
        (self.res / "sites" / "new.yaml").write_text("name: 新站\nurl_patterns: ['x']\n", encoding="utf-8")
        self.assertEqual(set(self.sites().sites), BUILTIN - {"8comic"} | {"new"})

    def test_edited_file_is_kept_and_v14_folder_upgrades(self):
        (self.base / "sites").mkdir()
        (self.base / "sites" / "dm5.yaml").write_text("name: 我改的\nurl_patterns: ['x']\n", encoding="utf-8")
        r = self.sites()
        self.assertEqual(r.sites["dm5"].name, "我改的")
        self.assertIn("8comic", r.sites)

    def test_restore_by_removing_record(self):
        self.sites().delete("8comic")
        (self.base / "sites" / "_installed.json").unlink()
        self.assertIn("8comic", self.sites().sites)


class UpgradeTest(SeedCase):
    """把新版蓋到舊資料夾：沒改過的內建檔案換新，使用者的東西不能動。"""

    def new_version(self, text="# 新版\n"):
        for sub, name in (("plugins", "dm5.py"), ("sites", "dm5.yaml"), ("sites", "8comic.yaml")):
            f = self.res / sub / name
            f.write_bytes(f.read_bytes() + text.encode())

    def same(self, sub, name):
        return (self.base / sub / name).read_bytes() == (self.res / sub / name).read_bytes()

    def test_untouched_files_follow_every_version(self):
        self.sites()
        for text in ("# 二\n", "# 三\n"):
            self.new_version(text)
            self.sites()
            self.assertTrue(self.same("plugins", "dm5.py") and self.same("sites", "dm5.yaml"))

    def test_skipping_a_version_works_too(self):
        self.sites()
        self.new_version("# 沒裝過的那一版\n")
        self.new_version("# 再下一版\n")
        self.sites()
        self.assertTrue(self.same("plugins", "dm5.py"))

    def test_edited_is_kept_and_deleted_stays_deleted(self):
        self.sites().set_enabled("dm5", False)
        (self.base / "sites" / "8comic.yaml").unlink()
        mine = (self.base / "sites" / "dm5.yaml").read_bytes()
        for text in ("# 二\n", "# 三\n"):
            self.new_version(text)
            r = self.sites()
            self.assertEqual((self.base / "sites" / "dm5.yaml").read_bytes(), mine)
            self.assertNotIn("8comic", r.sites)
            self.assertTrue(self.same("plugins", "dm5.py"))

    def test_from_v27_which_only_kept_names(self):
        self.sites()
        for sub in ("sites", "plugins"):
            rec = self.base / sub / "_installed.json"
            rec.write_text(json.dumps(sorted(json.loads(rec.read_text()))), encoding="utf-8")
        (self.base / "sites" / "dm5.yaml").write_text("name: 我改的\nurl_patterns: ['x']\n", encoding="utf-8")
        (self.base / "sites" / "8comic.yaml").unlink()
        self.new_version()                      # 從 v27 直接跳到以後改過 plugin 的版本
        old = main._fingerprint(self.base / "plugins" / "dm5.py")        # 那時候的 dm5.py，指紋在表裡
        with mock.patch.dict(main._OLD_BUILTIN, {"dm5.py": {old}}):
            r = self.sites()
        self.assertEqual(r.sites["dm5"].name, "我改的")
        self.assertNotIn("8comic", r.sites)
        self.assertTrue(self.same("plugins", "dm5.py"))
        self.new_version("# 再一版\n")
        self.assertEqual(self.sites().sites["dm5"].name, "我改的")
        self.assertTrue(self.same("plugins", "dm5.py"))

    def test_busy_file_waits_for_next_start(self):
        self.sites()
        self.new_version()
        with mock.patch("main.shutil.copy2", side_effect=PermissionError):
            self.sites()
        self.assertFalse(self.same("plugins", "dm5.py"))
        self.sites()
        self.assertTrue(self.same("plugins", "dm5.py"))


class RunnerTest(Case):
    def test_missing_package_shows_the_real_reason(self):
        from tests.__main__ import groups, run
        bad = ROOT / "tests" / "test_zz_broken.py"
        bad.write_text("import no_such_package_zz\n", encoding="utf-8")
        self.addCleanup(bad.unlink)
        name, = groups(["test_zz_broken"])
        self.assertIn("no_such_package_zz", run(name)[2])


class CloseTest(Case):
    def test_process_ends_even_if_site_hangs(self):
        """v14：網站卡住時關掉視窗，程式還會在背景跑 96 秒。"""
        site = FakeSite()
        self.addCleanup(site.close)
        site.rules = {(1, p): "hang" for p in range(1, 6)}
        (self.dir / "sites").mkdir()
        (self.dir / "sites" / "fake.yaml").write_text("name: 假站\nurl_patterns: ['127']\n", encoding="utf-8")
        code = textwrap.dedent(f"""
            import sys, time
            from pathlib import Path
            sys.path.insert(0, {str(ROOT)!r})
            import main
            main.get_base_dir = main.get_resource_dir = lambda: Path({str(self.dir)!r})
            from PySide6.QtCore import QTimer
            from core.parser_engine import Chapter
            from gui import main_window as mw
            real = mw.MainWindow.show
            def show(w):
                real(w)
                t = w.dl.add_task(w.registry.sites["fake"], "t", [Chapter("1話", "{site.url}/c/1")], w.download_root)
                w.dl.start_task(t)
                QTimer.singleShot(1500, lambda: (print("CLOSE", time.time(), flush=True), w.close()))
            mw.MainWindow.show = show
            sys.exit(main.main())
        """)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                             cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        ended = time.time()
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        self.assertTrue(site.hits, "下載應該已經開始")
        closed = float(out.stdout.split("CLOSE")[1].split()[0])
        self.assertLess(ended - closed, 8)


class IconTest(unittest.TestCase):
    def test_icon_file_matches_the_drawing(self):
        """改了 theme._logo() 卻忘了跑 tools/icon.py，視窗和執行檔的圖示就會不一樣。"""
        qt_app()
        raw = (ROOT / "assets" / "icon.ico").read_bytes()
        count = struct.unpack("<HHH", raw[:6])[2]
        self.assertEqual(count, len(theme._LOGO_SIZES))
        for i, size in enumerate(theme._LOGO_SIZES):
            _w, _h, _c, _r, _p, _bits, length, at = struct.unpack("<BBBBHHII", raw[6 + 16 * i:22 + 16 * i])
            old, new = QImage.fromData(raw[at:at + length]).convertToFormat(QImage.Format_ARGB32), theme.logo(size).toImage().convertToFormat(QImage.Format_ARGB32)
            self.assertEqual((old.width(), old.height()), (size, size))
            step = max(1, size // 16)
            for x in range(0, size, step):
                for y in range(0, size, step):
                    a, b = old.pixelColor(x, y).getRgb(), new.pixelColor(x, y).getRgb()
                    self.assertLess(max(abs(p - q) for p, q in zip(a, b, strict=False)), 24, (size, x, y))     # 不同電腦的反鋸齒會差一點點


if __name__ == "__main__":
    unittest.main()
