"""
tests/old/make.py — 用某一個舊版的程式，實際產生一份「使用者的資料夾」，給 tests/test_old_data.py 測升級

    git worktree add --detach /tmp/v40 v40
    python tests/old/make.py /tmp/v40              # 寫到 tests/old/v40/

跟使用者一樣操作：貼網址、解析、選話、按下載、加書籤、改設定，然後在下載到一半時關掉。
漫畫是假網站的「漫畫1、漫畫2」。資料夾寫成 {BASE}，假網站寫成 {SITE}，不會有這台電腦的路徑；圖片只留檔名（空檔案），測試時再填。
**不要拿真的書架來放**：這個資料夾是公開的。test_old_data.py 會檢查有沒有混進別的路徑或網址。
"""

import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OLD, HERE = Path(sys.argv[1]).resolve(), Path(__file__).resolve().parent
sys.path[0] = str(OLD)
os.chdir(OLD)
NUMBER = 10 ** 6                 # 下面用。1.0.0 以前的版本是一個數字
KEEP_OUT = {"covers", "plugins", "__pycache__", ".lock", ".ai.json"}         # 快取、內建的檔案、每次打開都換的

from PySide6.QtWidgets import QApplication  # noqa: E402

from core import VERSION  # noqa: E402
from core.download_manager import TaskState  # noqa: E402
from tests.helper import FakeSite  # noqa: E402

if isinstance(VERSION, int):
    NUMBER = VERSION


def make(base: Path) -> str:
    from gui.main_window import MainWindow
    app, site = QApplication.instance() or QApplication([]), FakeSite(pages=2)
    site.comics = {1: 3, 2: 4, 3: 2}
    site.rules = {(2002, 2): "hang"}                    # 漫畫2 抓到第 2 話就停在那裡
    (base / "settings.json").write_text(
        '{"language": "zh", "auto_check": false, "version_check": false, "site_speed": {"fake": {"rest": 0}}}', encoding="utf-8")
    (base / "sites").mkdir()
    (base / "sites" / "fake.yaml").write_text(f"name: 假站\nurl_patterns: ['{site.url}/m/']\nlist_item: a\ntitle_selector: h1\n", encoding="utf-8")
    w = MainWindow(base)
    w.show()

    def pump(done, what):
        end = time.monotonic() + 30
        while not done():
            assert time.monotonic() < end, what
            app.processEvents()
            time.sleep(0.005)
        app.processEvents()

    def look(n):
        w.url_input.setText(f"{site.url}/m/{n}")
        w._on_parse()
        pump(lambda: getattr(w, "_current_title", "") == f"漫畫{n}", f"解析 {n}")

    look(1)
    w.chapter_grid.selectAll()
    w._on_download()
    pump(lambda: w.dl.tasks and w.dl.tasks[0].state == TaskState.DONE, "漫畫1")
    look(1)
    w._on_add_bookmark()
    look(3)
    w._on_add_bookmark()
    look(2)
    w.chapter_grid.selectAll()
    w._on_download()
    pump(lambda: (2002, 2) in site.hits, "漫畫2")
    w._settings["theme"] = "dark"
    w._save_settings()
    if hasattr(w, "_set_level"):                        # v31 起有 AI 權限
        w._set_ai(True)
        w._set_level("tasks", "ask")
        w._set_level("delete" if NUMBER >= 32 else "shelf", "off")
    if hasattr(w, "_pick_proxy"):                       # v47 起有代理；只讓檢查新版走它，假網站照舊直接連
        pid = w.proxies.put("範例代理", "socks5", "proxy.example", 1080).id
        w._pick_proxy("github", [pid] if NUMBER >= 51 else pid)
    pump(lambda: True, "")
    time.sleep(1.2)                                     # 有的檔案晚一秒才存
    app.processEvents()
    w.close()
    site.release.set()
    w.dl.pool.waitForDone(5000)
    site.close()
    return site.url


def keep(base: Path, url: str, to: Path) -> None:
    shutil.rmtree(to, ignore_errors=True)
    for f in sorted(p for p in base.rglob("*") if p.is_file()):
        rel = f.relative_to(base)
        if KEEP_OUT & set(rel.parts) or ".log" in f.name or f.name.endswith(".bak"):
            continue
        (to / rel).parent.mkdir(parents=True, exist_ok=True)
        if f.suffix == ".jpg":
            (to / rel).write_bytes(b"")
            continue
        text = f.read_text(encoding="utf-8")
        for a, b in ((str(base).replace("\\", "\\\\"), "{BASE}"), (str(base), "{BASE}"), (url, "{SITE}")):
            text = text.replace(a, b)
        (to / rel).write_text(text, encoding="utf-8", newline="\n")


try:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        keep(Path(d), make(Path(d).resolve()), HERE / f"v{VERSION}")
except BaseException:       # noqa: BLE001  什麼錯都要結束，不然會停在這裡
    traceback.print_exc()
    os._exit(1)                                         # 還有下載停在那裡，正常結束會一直等它
print(f"v{VERSION}", *sorted(str(p.relative_to(HERE)) for p in (HERE / f"v{VERSION}").rglob("*") if p.is_file()), sep="\n  ")
os._exit(0)
