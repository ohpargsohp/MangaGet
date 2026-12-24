"""啟動時放置內建檔案，以及關閉視窗。"""

import os
import shutil
import subprocess
import sys
import textwrap
import time
import unittest

from tests.helper import ROOT, Case, FakeSite
import main
from core.site_registry import SiteRegistry


BUILTIN = {p.stem for p in (ROOT / "sites").glob("[!_]*.yaml")}


class SeedTest(Case):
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


if __name__ == "__main__":
    unittest.main()
