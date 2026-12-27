"""
speedtest.py — 測速：一條路快不快、穩不穩、哪些網站連得到

只在使用者按的時候測。只連線、握手，不讀網站的任何一頁，所以不算進網站規定的間隔。
不測下載速度：那要多抓網站的圖。平常抓圖時本來就會記（planner.Pace）。
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from statistics import median

from PySide6.QtCore import QThread, Signal

from .proxy import NEUTRAL, ProxyTrouble, Route

TRIES = 5


@dataclass
class Result:
    seconds: float | None = None                                    # 平常多久有人應；一次都沒通是 None
    good: int = 0                                                   # TRIES 次裡通了幾次
    auth: bool = False                                              # 代理說帳密不對
    sites: dict[str, bool] = field(default_factory=dict)            # 網站名稱 → 連不連得到


def measure(route: Route, sites: list[tuple[str, str, int]], cancel: threading.Event | None = None) -> Result:
    """sites 是 [(名稱, 主機, 埠號)]。"""
    cancel, out, took = cancel or threading.Event(), Result(), []
    where = 0                               # 第一個主機連不到就換下一個：有的地方擋掉其中幾個，不能算代理不穩
    for n in range(TRIES):
        if cancel.is_set() or n == 2 and not took:          # 開頭兩次都不通，就不用再等了
            return out
        while where < len(NEUTRAL):
            try:
                took.append(route.dial(*NEUTRAL[where]))
                break
            except ProxyTrouble as exc:
                if exc.auth:
                    out.auth = True
                    return out
                break                       # 代理沒反應，這次算不通
            except (OSError, ValueError):
                if took:
                    break
                where += 1
    out.good, out.seconds = len(took), median(took) if took else None
    if took and not cancel.is_set():
        def ask(site) -> bool:
            try:
                route.dial(site[1], site[2], tls=site[2] == 443)
                return True
            except (OSError, ValueError, ProxyTrouble):
                return False
        with ThreadPoolExecutor(4) as pool:
            out.sites = dict(zip([s[0] for s in sites], pool.map(ask, sites)))
    return out


class SpeedTest(QThread):
    """在背景一個一個測。done 是（哪一個, Result）。"""
    done = Signal(str, object)

    def __init__(self, routes: list[tuple[str, Route]], sites: list[tuple[str, str, int]]):
        super().__init__()
        self.routes, self.sites, self.cancel = routes, sites, threading.Event()

    def run(self) -> None:
        for name, route in self.routes:
            if self.cancel.is_set():
                return
            self.done.emit(name, measure(route, self.sites, self.cancel))
