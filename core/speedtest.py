"""
speedtest.py — 測速：每個代理穩不穩、連每個漫畫網站要多久

使用者按了才測；自動的每天一次，要自己打開（engine/proxy_watch.py）。只連線、握手，不讀網站的任何一頁，所以不算進網站規定的間隔。
分兩段：先連中立的主機，看代理本身好不好；好的再去連每個漫畫網站。只看中立的主機不夠：
有的代理連哪裡都順，就是連不上某一個漫畫網站。
代理一起測，不然壞的一個要等十幾秒，五十個就要十幾分鐘；但是同一個網站一次只有一個代理去連，而且隔 GAP 秒才換下一個。
不測下載速度：那要多抓網站的圖。
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from statistics import median

from PySide6.QtCore import QThread, Signal

from .proxy import NEUTRAL, ProxyTrouble, Route

TRIES = 5
GAP = 1.5               # 同一個網站，隔幾秒才換下一個代理去連


@dataclass
class Result:
    seconds: float | None = None                                    # 平常多久有人應；一次都沒通是 None
    good: int = 0                                                   # TRIES 次裡通了幾次
    auth: bool = False                                              # 代理說帳密不對
    long: bool = False                                              # 帳密太長，送不出去


def measure(route: Route, cancel: threading.Event | None = None) -> Result:
    """代理本身好不好。"""
    cancel, out, took = cancel or threading.Event(), Result(), []
    where = 0                               # 第一個主機連不到就換下一個：有的地方擋掉其中幾個，不能算代理不穩
    for n in range(TRIES):
        if cancel.is_set() or (n == 2 and not took):          # 開頭兩次都不通，就不用再等了
            return out
        while where < len(NEUTRAL):
            try:
                took.append(route.dial(*NEUTRAL[where]))
                break
            except ProxyTrouble as exc:
                if exc.auth:
                    out.auth, out.long = True, exc.long
                    return out
                break                       # 代理沒反應，這次算不通
            except (OSError, ValueError):
                if took:
                    break
                where += 1
    out.good, out.seconds = len(took), median(took) if took else None
    return out


def reach(route: Route, host: str, port: int) -> float | None:
    """連到這個網站要幾秒；連不上是 None。連兩次取快的那次：剛好卡一下的不算。"""
    best = None
    for _ in range(2):
        try:
            took = route.dial(host, port, tls=port == 443)
            best = took if best is None else min(best, took)
        except (OSError, ValueError, ProxyTrouble):
            pass
    return best


def rank(line: list[str], took: dict[str, float | None]) -> list[str]:
    """照連這個網站的時間排：連得上的在前，快的先；連不上、沒測到的排最後。都連不上多半是網站掛了，不動。"""
    if not any(took.get(p) is not None for p in line):
        return list(line)
    return sorted(line, key=lambda p: (took.get(p) is None, took.get(p) or 0.0))        # 一樣的照原本的順序


class SpeedTest(QThread):
    """routes 是 [(代號, Route)]，sites 是 [(網站代號, 主機, 埠號)]。gap：同一個網站隔幾秒才換下一個代理，不給就是 GAP。"""
    done = Signal(str, object)              # 代號, Result
    reached = Signal(str, str, object)      # 代號, 網站代號, 幾秒或 None

    def __init__(self, routes: list[tuple[str, Route]], sites: list[tuple[str, str, int]], gap: float | None = None):
        super().__init__()
        self.routes, self.sites, self.gap, self.cancel = routes, sites, gap, threading.Event()

    def run(self) -> None:
        def look(one) -> tuple[str, Route, Result]:
            got = measure(one[1], self.cancel)
            if not self.cancel.is_set():
                self.done.emit(one[0], got)
            return *one, got
        with ThreadPoolExecutor(10) as pool:
            fit = [(name, route) for name, route, got in pool.map(look, self.routes) if got.good]

        def visit(site) -> None:
            key, host, port = site
            for n, (name, route) in enumerate(fit):
                if self.cancel.is_set() or (n and self.cancel.wait(GAP if self.gap is None else self.gap)):
                    return
                self.reached.emit(name, key, reach(route, host, port))
        if self.sites and fit and not self.cancel.is_set():
            with ThreadPoolExecutor(len(self.sites)) as pool:
                list(pool.map(visit, self.sites))
