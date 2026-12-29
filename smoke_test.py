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
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core.parser_engine import set_plugin_dir  # noqa: E402
from core.site_check import COMICS, STEPS, try_site  # noqa: E402
from core.site_registry import SiteRegistry  # noqa: E402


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
        wrong = [f"{name}  {s.kind}：{s.detail}" for name, s in zip(STEPS, steps, strict=True) if s.bad]
        bad += bool(wrong)
        print(f"[{'!!' if wrong else 'ok'}] {cfg.name}  {url}")
        for line in wrong:
            print(f"       {line}")
    print(f"{len(jobs) - bad} 站正常，{bad} 站不正常，花了 {time.monotonic() - started:.0f} 秒")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
