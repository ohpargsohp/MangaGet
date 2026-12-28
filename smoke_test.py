"""
smoke_test.py — 真的去每個網站試一次，看哪裡抓不到。不開視窗，不碰書架

    python smoke_test.py                 每個網站各試一部：搜尋、章節清單、圖片網址、抓一張圖
    python smoke_test.py dm5 goda        只試這幾個網站
    python smoke_test.py <漫畫網址>      試這一部（不搜尋）

發布前在自己的電腦跑一次就好，不要放到 GitHub 上：那邊的機器在國外，網站可能會擋，結果不準。
每站只送幾個請求，也照網站規定的間隔等，所以有的站要等半分鐘左右。
網站壞了只寫在表裡，不算程式失敗；結束代碼：0 都正常、1 有網站不正常。
"""

from __future__ import annotations

import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core.http_gateway import HttpGateway, HttpPolicy, SiteBusy, SiteGate, SiteSays  # noqa: E402
from core.image_check import check_file  # noqa: E402
from core.parser_engine import (  # noqa: E402
    can_search,
    needs_postprocess,
    parse_chapter_list,
    postprocess_image,
    resolve_images_with_meta,
    set_plugin_dir,
)
from core.search import ask_site  # noqa: E402
from core.site_registry import SiteRegistry  # noqa: E402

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


def why(exc: Exception) -> str:
    """連不上、被擋，跟網站改版要分開：前者晚點或換個網路再試，後者才要改外掛。"""
    text = " ".join(str(exc).split())[:120] or type(exc).__name__
    kind = "網站說" if isinstance(exc, SiteSays) else "連不上或被擋" if isinstance(exc, (OSError, SiteBusy)) else "可能改版了"
    return f"{kind}：{text}"


def try_site(cfg, url: str, search: bool) -> list[str]:
    """照順序試，回傳每一步的結果："" 是正常，"-" 是沒試到。搜尋壞了不影響後面。"""
    out = ["-"] * len(STEPS)
    gate = SiteGate(lambda _kind: 1, lambda: cfg.page_interval or 0)
    gw = HttpGateway(HttpPolicy(timeout=20.0, max_retry=2), gate=gate)

    def step(n: int, how):
        try:
            got = how()
        except Exception as exc:  # noqa: BLE001  什麼錯都要列出來，不能一站壞了就停
            out[n] = why(exc)
            return None
        out[n] = "" if got else "可能改版了：讀到了，但是空的"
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


def main(args: list[str]) -> int:
    set_plugin_dir(ROOT / "plugins")
    registry = SiteRegistry(ROOT / "sites", logger=print)
    registry.load()
    jobs = []
    for what in [a for a in args if not a.startswith("-")] or COMICS:       # 以前的 --images 不用加了，圖片一定會試
        cfg = registry.sites.get(what) or registry.resolve(what)
        if cfg is None:
            print(f"不認得：{what}")
            return 1
        jobs.append((cfg, COMICS.get(what, what), what in COMICS))
    started = time.monotonic()
    with ThreadPoolExecutor(len(jobs)) as pool:             # 每站各跑各的，誰也不等誰
        results = list(pool.map(lambda j: try_site(*j), jobs))
    bad = 0
    for (cfg, url, _s), steps in zip(jobs, results, strict=True):
        wrong = [f"{name}  {r}" for name, r in zip(STEPS, steps, strict=True) if r not in ("", "-")]
        bad += bool(wrong)
        print(f"[{'!!' if wrong else 'ok'}] {cfg.name}  {url}")
        for line in wrong:
            print(f"       {line}")
    print(f"{len(jobs) - bad} 站正常，{bad} 站不正常，花了 {time.monotonic() - started:.0f} 秒")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
