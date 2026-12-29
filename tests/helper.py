"""測試共用工具：本機假網站、假圖片、不開畫面的 Qt。不會連到任何真的網站。"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import core.i18n  # noqa: E402
import core.version  # noqa: E402

core.i18n.WINDOWS = True            # 在哪種系統上跑，畫面的字都一樣，測試才比得出來；別的系統的說法在 test_i18n

NEXT = "{}.{}.{}".format(*core.version.key(core.version.VERSION)[:2], core.version.key(core.version.VERSION)[2] + 1)      # 下一版
core.version.LATEST_API = "http://127.0.0.1:9/"        # 測試時不要真的去問 GitHub
import gui.shelf_page  # noqa: E402

gui.shelf_page.INTRO_DELAY = 10 ** 8                   # 不要自己去找說明，要測的時候再叫它
import engine.base  # noqa: E402

engine.base.CHECK_SECOND = 0.0                         # 檢查新話、重掃來源時不休息；要測的時候再改
import core.net  # noqa: E402

core.net.look = lambda: True                           # 測試時不要真的去看有沒有網路
import core.notify  # noqa: E402

REAL_NOTIFY = core.notify.show
core.notify.show = lambda *_a: False                   # 測試時不要真的跳通知
logging.getLogger("mangaget.fallback").addHandler(logging.NullHandler())      # 測試時不印日誌

JPG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + bytes(range(1, 200)) * 40 + b"\xff\xd9"
NO_END = JPG[:-2]                       # 少了結尾記號的 JPEG


def picture(page: int) -> bytes:
    """每一頁不一樣的圖。整話都同一張的話，MangaGet 會說沒抓齊。"""
    return JPG[:-2] + page.to_bytes(2, "big") + JPG[-2:]


class FakeSite:
    """
    http://127.0.0.1:<port>/c/<話> 列出該話的 <img>，/i/<話>/<頁>.jpg 是圖片。
    /m/<漫畫> 是漫畫主頁；comics[漫畫] 是話數（新的在前），或小於 1000 的錯誤碼（400 以上）。
    rules[(話, 頁)] 可指定這張圖的行為：
      數字     一直回這個狀態碼
      "cut"    不說檔案多大，只送一半就斷線；("cut", n) 只有前 n 次這樣
      "odd"    不說檔案多大，內容完整但本來就沒有結尾記號
      "hang"   一直不回應
      ("wait", 秒, n)  前 n 次回 429，並說請等幾秒（Retry-After）
    /s/<寫法> 是搜尋頁；search[寫法] 是 [(漫畫, 名稱)]，沒列的寫法回空清單，填錯誤碼就回那個錯誤。
    down=True 時全部回 503。requests 是所有請求的總數，busiest 是同時處理中的圖片最多幾張。
    """

    def __init__(self, pages: int = 5):
        self.pages, self.rules = pages, {}
        self.comics: dict[int, int] = {}
        self.names: dict[int, str] = {}     # 漫畫 → 主頁上寫的名稱，沒寫的是「漫畫<編號>」
        self.typos: dict[int, str] = {}     # 漫畫 → 清單最前面多一話的話名，編號是 999；那一話沒有圖
        self.listed: list[int] = []
        self.search: dict = {}
        self.searched: list[str] = []
        self.hits: list[tuple[int, int]] = []
        self.connections: set = set()
        self.down = False
        self.blank = False                  # True：圖抓不到，每一頁都給同一張（正常的圖檔）
        self.requests = self.active = self.busiest = 0
        self.times: list[tuple[float, str]] = []
        self.release = threading.Event()
        self._lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_GET(self):
                site._answer(self)

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_):     # 測試會故意斷線，不必印出來
                pass
        self.server = Server(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()

    def _answer(self, h) -> None:
        with self._lock:
            self.requests += 1
            self.times.append((time.monotonic(), h.path))
        if self.down:
            return self._send(h, 503, b"")
        parts = h.path.strip("/").split("/")
        if parts[0] == "m":
            comic = int(parts[1])
            self.listed.append(comic)
            n = self.comics.get(comic, 404)
            if n >= 400:
                return self._send(h, n, b"")
            name = self.names.get(comic, f"漫畫{comic}")
            links = f'<a href="/c/{comic * 1000 + 999}">{self.typos[comic]}</a>' if comic in self.typos else ""
            links += "".join(f'<a href="/c/{comic * 1000 + i}">第{i}話</a>' for i in range(n, 0, -1))
            return self._send(h, 200, f'<meta charset="utf-8"><h1>{name}</h1>{links}'.encode(), "text/html; charset=utf-8")
        if parts[0] == "s":
            text = unquote(parts[1])
            self.searched.append(text)
            found = self.search.get(text, [])
            if isinstance(found, int):
                return self._send(h, found, b"")
            return self._send(h, 200, json.dumps(found).encode())
        if parts[0] == "c" and int(parts[1]) // 1000 in self.typos and parts[1].endswith("999"):
            return self._send(h, 200, b"<p>404</p>")
        if parts[0] == "c":
            body = "".join(f'<img src="/i/{parts[1]}/{p}.jpg">' for p in range(1, self.pages + 1)).encode()
            return self._send(h, 200, body)
        key = (int(parts[1]), int(parts[2].split(".")[0]))
        with self._lock:
            self.hits.append(key)
            self.connections.add(h.client_address)
            seen = self.hits.count(key)
            self.active += 1
            self.busiest = max(self.busiest, self.active)
        time.sleep(0.02)
        with self._lock:
            self.active -= 1
        rule = self.rules.get(key)
        if isinstance(rule, tuple) and rule[0] == "wait":
            if seen <= rule[2]:
                return self._send(h, 429, b"", retry_after=rule[1])
            rule = None
        elif isinstance(rule, tuple):
            rule = rule[0] if seen <= rule[1] else None
        if rule == "hang":
            self.release.wait(60)
            h.close_connection = True
        elif rule in ("cut", "odd"):
            h.send_response(200)
            h.send_header("Connection", "close")
            h.end_headers()
            h.wfile.write(JPG[:len(JPG) // 2 + seen] if rule == "cut" else NO_END)
            h.close_connection = True
        elif isinstance(rule, int):
            self._send(h, rule, b"")
        elif self.blank:
            self._send(h, 200, JPG)
        else:
            self._send(h, 200, picture(key[1]))

    @staticmethod
    def _send(h, code: int, body: bytes, kind: str = "", retry_after=None) -> None:
        h.send_response(code)
        if retry_after is not None:
            h.send_header("Retry-After", str(retry_after))
        if kind:
            h.send_header("Content-Type", kind)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)


class Case(unittest.TestCase):
    """每個測試一個暫存資料夾。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


def qt_app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
