"""
site_check.py — 真的去網站試一次：搜尋、章節清單、圖片網址、抓一張圖，看哪一步壞了

smoke_test.py（發布前自己跑）和「每週檢查網站」（engine/site_watch.py）用的是同一套。
每站只送幾個請求，也照網站規定的間隔等。圖片放在暫存資料夾，看完就刪。
"""

from __future__ import annotations

import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import QThread, Signal

from .http_gateway import HttpGateway, HttpPolicy, SiteBusy, SiteGate, SiteSays
from .image_check import check_file
from .parser_engine import can_search, needs_postprocess, parse_chapter_list, postprocess_image, resolve_images_with_meta
from .search import ask_site

# 每站一部很有名、不會下架、不用確認年齡的。加了新網站，這裡也要補（tests/test_sites.py 會檢查）
COMICS = {
    "8comic": "https://www.8comic.com/html/653.html",
    "copymanga": "https://www.2026copy.com/comic/kenan",
    "dm5": "https://www.dm5.com/manhua-mingzhentankenan/",
    "goda": "https://godamh.com/manga/mingzhentankenan-qingshangangchang",
    "mangabz": "https://mangabz.com/249bz/",
    "manhua1234": "https://m.wmh1234.com/comic/8920.html",
    "manhuagui": "https://www.manhuagui.com/comic/2027/",
}
WORD = "名偵探柯南"
ONLY_FIRST = frozenset(range(2, 2000))      # 假裝第 2 頁以後都有了：一頁一頁問網址的網站，就只會問第 1 頁
STEPS = ("搜尋", "章節清單", "圖片網址", "抓一張圖")
CHANGED, BLOCKED, SAYS = "可能改版了", "連不上或被擋", "網站說"
AGAIN = 60.0                    # 沒過的，隔幾秒再試一次：剛好斷了一下的不算壞


class Step(NamedTuple):
    kind: str = "-"             # "" 是正常，"-" 是沒試到
    detail: str = ""            # 原本的錯誤，可能有網址，只給開發的人看

    @property
    def bad(self) -> bool:
        return self.kind not in ("", "-")


def why(exc: Exception) -> Step:
    """連不上、被擋，跟網站改版要分開：前者晚點或換個網路再試，後者才要改外掛。"""
    kind = SAYS if isinstance(exc, SiteSays) else BLOCKED if isinstance(exc, (OSError, SiteBusy)) else CHANGED
    return Step(kind, " ".join(str(exc).split())[:120] or type(exc).__name__)


def try_site(cfg, url: str, search: bool, gate: SiteGate | None = None, cancel: threading.Event | None = None) -> list[Step]:
    """照順序試，回傳每一步的結果。搜尋壞了不影響後面。gate：跟正在下載的共用同一個閘門，加起來才不會太多。"""
    out = [Step()] * len(STEPS)
    gate = gate or SiteGate(lambda _kind: 1, lambda: cfg.page_interval or 0)
    gw = HttpGateway(HttpPolicy(timeout=20.0, max_retry=2), gate=gate, cancel=cancel)

    def step(n: int, how):
        try:
            got = how()
        except Exception as exc:  # noqa: BLE001  什麼錯都要列出來，不能一站壞了就停
            out[n] = why(exc)
            return None
        out[n] = Step("") if got else Step(CHANGED, "empty")
        return got

    def listed() -> list:
        got = parse_chapter_list(gw, cfg, url)
        if not got.chapters and (code := got.debug.get("status", 200)) != 200:
            raise OSError(f"HTTP {code}")
        return got.chapters

    def picture() -> bool:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            image, meta = images[0]
            dest = Path(tmp) / "1.jpg"
            if needs_postprocess(cfg):
                dest.write_bytes(postprocess_image(cfg, meta, gw.get(image, overrides=cfg.http, referer=chapter.url, kind="image").content))
            elif (code := gw.download_to_file(image, dest, overrides=cfg.http, referer=chapter.url, description="")) != 200:
                raise OSError(f"HTTP {code}")
            return check_file(dest) == "ok"
    try:
        if search and can_search(cfg):
            step(0, lambda: ask_site(gw, cfg, WORD))
        chapters = step(1, listed)
        if chapters:
            chapter = chapters[len(chapters) // 2]
            images = step(2, lambda: [i for i in resolve_images_with_meta(gw, cfg, chapter.url, ONLY_FIRST) if i[0]])
            if images:
                step(3, picture)
    finally:
        gw.close()
    return out



class SiteChecker(QThread):
    """jobs 是 [(SiteConfig, SiteGate)]。各站同時試、互不等待。"""
    result = Signal(object)         # {網站代號: 壞在哪（"" 是正常）}；試不出來的不在裡面：是自己的網路或代理斷了

    def __init__(self, jobs: list):
        super().__init__()
        self.jobs, self.cancel = jobs, threading.Event()

    def run(self) -> None:
        with ThreadPoolExecutor(max(1, len(self.jobs)), thread_name_prefix="site-check") as pool:
            got = dict(zip([cfg.key for cfg, _g in self.jobs], pool.map(self._one, self.jobs), strict=True))
        if not self.cancel.is_set():
            self.result.emit({k: v for k, v in got.items() if v is not None})

    def _one(self, job) -> str | None:
        cfg, gate = job
        for last in (False, True):
            wrong = next((s for s in try_site(cfg, COMICS[cfg.key], True, gate, self.cancel) if s.bad), None)
            if wrong is None or self.cancel.is_set():
                break
            if not gate.route().online() or gate.hold_left():       # 不是網站壞了：我們斷線，或它正在喊忙
                return None
            if not last and self.cancel.wait(AGAIN):
                break
        return wrong.kind if wrong else ""
