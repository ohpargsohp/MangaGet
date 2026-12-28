"""舊版實際產生的資料夾，用現在的程式打開：書架、書籤、設定、抓到一半的都要還在。資料怎麼來的，看 tests/old/make.py。"""

import json
import re
import shutil
import time
import unittest

from core import ai_desk
from core.chapter_store import count_saved
from core.download_manager import TaskState
from core.version import key
from tests.helper import JPG, ROOT, Case, FakeSite, qt_app

OLD = ROOT / "tests" / "old"
VERSIONS = sorted((p for p in OLD.iterdir() if p.is_dir() and p.name.startswith("v")), key=lambda p: key(p.name[1:]))


class OldDataTest(Case):
    def setUp(self):
        super().setUp()
        self.app, self.site = qt_app(), FakeSite(pages=2)
        self.addCleanup(self.site.close)
        self.site.comics = {1: 3, 2: 4, 3: 2}

    def put(self, old, base):
        """把存起來的資料夾還原成使用者電腦上的樣子。"""
        def real(v):
            if isinstance(v, str):
                v = v.replace("{SITE}", self.site.url)
                return str(base.joinpath(*v.split("/")[1:])) if v.startswith("{BASE}") else v
            if isinstance(v, dict):
                return {real(k): real(x) for k, x in v.items()}
            return [real(x) for x in v] if isinstance(v, list) else v
        shutil.copytree(old, base)
        for f in [p for p in base.rglob("*") if p.is_file()]:
            if f.suffix == ".jpg":
                f.write_bytes(JPG)
            elif f.suffix == ".yaml":
                f.write_text(f.read_text(encoding="utf-8").replace("{SITE}", self.site.url), encoding="utf-8")
            else:
                f.write_text(json.dumps(real(json.loads(f.read_text(encoding="utf-8"))), ensure_ascii=False), encoding="utf-8")

    def open(self, base):
        from gui.main_window import MainWindow
        w = MainWindow(base)
        w.gw.policy.backoff_base = 0.01
        w.show()
        self.addCleanup(w.close)
        return w

    def pump(self, done, seconds=20):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "等太久")
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()

    def test_everything_is_still_there(self):
        self.assertGreaterEqual(len(VERSIONS), 7)
        for old in VERSIONS:
            with self.subTest(old.name):
                n, base, url = int(old.name[1:]), self.dir / old.name, f"{self.site.url}/m/{{}}".format
                self.put(old, base)
                w = self.open(base)
                self.assertEqual({r["title"]: r["url"] for r in w.shelf.all()}, {f"漫畫{i}": url(i) for i in (1, 2, 3)}, "加了書籤的也在書架上")
                self.assertEqual({b["url"] for b in w.bookmarks.all()}, {url(1), url(3)})
                self.assertEqual([sum(count_saved(w._folder_of(r))) for r in sorted(w.shelf.all(), key=lambda r: r["title"])], [3, 2, 0])
                self.assertEqual((w._settings["theme"], w.download_root), ("dark", base / "Comic"))
                self.assertEqual(w._settings["site_speed"]["fake"]["rest"], 0)
                self.assertEqual([(t.title, t.state, len(t.chapters)) for t in w.dl.tasks], [("漫畫2", TaskState.STOPPED, 4)])
                if n >= 31:
                    allow = ai_desk.rules(w._settings["ai"])["allow"]
                    self.assertEqual((allow["tasks"], allow["delete" if n >= 32 else "shelf"], w._ai_on()), ("ask", "off", True), "權限不能變寬")
                if n >= 47:
                    p, = w.proxies.list
                    self.assertEqual((p.name, p.host, p.port, w.proxies.line("github"), w.proxies.line()), ("範例代理", "proxy.example", 1080, [p.id], []))
                self.site.hits.clear()
                w._on_resume()
                self.pump(lambda w=w: w.dl.tasks[0].state == TaskState.DONE)
                self.assertEqual({c for c, _p in self.site.hits}, {2002, 2003, 2004}, "抓好的不能重抓，沒抓完的接著抓")
                w.close()
                bad = [p.name for p in base.rglob("*") if re.search(r"\.(bad|broken|corrupt)", p.name)]
                self.assertEqual(bad, [], "有檔案讀不懂，被移到旁邊")

    def test_nothing_private(self):
        """這個資料夾是公開的：只能有假網站和假的漫畫，不能有哪一台電腦的路徑。"""
        for f in OLD.rglob("*"):
            if f.is_dir() or f.suffix in (".py", ".pyc"):
                continue
            self.assertRegex(str(f.relative_to(OLD).as_posix()), r"^v\d+/(Comic/漫畫[12]/第\d話/|cache/|sites/fake\.yaml|[\w.]+$)")
            text = f.read_text(encoding="utf-8")
            if f.suffix == ".jpg":
                self.assertEqual(text, "", "圖片只留檔名")
            self.assertNotRegex(text, r"(?i)[a-z]:\\|/home/|/Users/|/tmp/|\\Users\\|https?://", f)


if __name__ == "__main__":
    unittest.main()
