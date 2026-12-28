"""
failover.py — 一串排好順序的代理：前面的壞了換下一個，好了換回來

  Node     一個代理的健康狀況。用到它的網站共用一份：一站發現它壞了，別站馬上知道，也不會重複查
  Chain    一個網站的順序。now() 是現在該走哪一條：從前面數來，第一個沒壞的

只有代理自己壞了才換。網站說忙線、擋下來，換一條路也不該再敲門，所以跟這裡無關（那些記在 SiteGate）。
怎樣算壞：連續 TIMES 次都不通，每次隔 GAP 秒，而且後面有一個是好的。別的好、原本的又通了，那是整個網路斷了一下，不換。
怎樣算好：標成壞的至少 STAY 秒之後，連續 TIMES 次都通，每次隔 LOOK 秒。太急著換回來，時好時壞的代理會一直換來換去。
全部都壞就留在原地等，不會改成直接連。

平常什麼都不做，沒有一直在跑的執行緒：出問題時才查；有壞掉的時候，有請求要送才順便看它好了沒。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

TIMES, GAP = 3, 2.0
FINE = 10.0             # 剛查過是好的，幾秒內不再查（好幾條執行緒會同時來說連不上）
JUST = 0.5              # 好幾個網站同時來查同一個代理時，這麼短時間內的共用一個答案
STAY, LOOK, LATER = 600.0, 60.0, 300.0          # LATER：看了還沒好，多久後再看

NEXT, BACK, ALL = "next", "back", "all"         # 告訴外面：這個壞了換下一個、這個好了換回來、全部都壞


class Node:
    def __init__(self):
        self.down = False
        self.fine = self.look = 0.0             # 什麼時候之前不用再查、壞了的什麼時候該看它好了沒
        self.good = 0
        self._lock, self._at, self._state = threading.Lock(), None, "ok"

    def check(self, route, fresh: float | None = None) -> str:
        """真的去查；幾秒內（預設 JUST）有人查過就用他的答案。"""
        with self._lock:
            if self._at is None or time.monotonic() - self._at >= (JUST if fresh is None else fresh):
                self._state = route.check()
                self._at = time.monotonic()
            return self._state

    def ok(self) -> None:
        self.fine = time.monotonic() + FINE

    def up(self) -> None:
        self.down, self.good, self.fine = False, 0, 0.0

    def sink(self) -> bool:
        """標成壞的。回傳是不是剛剛才壞。"""
        new, self.down = not self.down, True
        self.good, self.look = 0, time.monotonic() + STAY
        return new


class Chain:
    """routes 照順序，第一個是主要的。tell(self, 發生什麼, 哪一條) 會從背景執行緒呼叫。stop 設定了就不再查。"""

    def __init__(self, routes: list, tell: Callable, stop: threading.Event):
        self.routes, self._tell, self._stop = routes, tell, stop
        for r in routes:
            r.chain = self
        self.all_down = False
        self._lock, self._idle = threading.Lock(), threading.Event()
        self._idle.set()

    def _current(self):
        return next((r for r in self.routes if not r.node.down), self.routes[0])

    # ---------- 給送請求的人 ----------
    def now(self):
        here = self._current()
        for r in self.routes:                   # 排在前面、壞掉的，看看好了沒
            if r.node.down and time.monotonic() >= r.node.look:
                r.node.look = time.monotonic() + LOOK           # 先往後推，別站才不會同時去看
                self._start(self._look_back, r)
                break
            if r is here:
                break
        return here

    def settle(self, route, cancel: threading.Event) -> bool:
        """走 route 出了問題：查清楚再回來。True 是已經換到另一條，可以馬上再試。只有一個代理的沒得換，馬上回 False。"""
        if len(self.routes) < 2:
            return False
        self.trouble(route)
        while not self._idle.wait(0.05):
            if cancel.is_set() or self._stop.is_set():
                return False
        return route is not self._current()

    def trouble(self, route) -> None:
        """走 route 出了問題。在背景查，不用等。"""
        if len(self.routes) > 1 and route is self._current() and time.monotonic() >= route.node.fine:
            self._start(self._confirm, route)

    # ---------- 背景 ----------
    def _start(self, what: Callable, route) -> None:
        with self._lock:
            if not self._idle.is_set() or self._stop.is_set():
                return
            self._idle.clear()

        def run() -> None:
            try:
                what(route)
            finally:
                self._idle.set()
        threading.Thread(target=run, name="代理", daemon=True).start()

    def _confirm(self, here) -> None:
        for n in range(TIMES):
            if n and self._stop.wait(GAP):
                return
            if here.node.check(here) == "ok":
                here.node.ok()
                self.all_down = False
                return
        others = [r for r in self.routes if r is not here]
        with ThreadPoolExecutor(min(8, len(others))) as pool:
            states = list(pool.map(lambda r: r.node.check(r), others))
        if self._stop.is_set():
            return
        if "ok" not in states:
            if not self.all_down:
                self.all_down = True
                self._tell(self, ALL, here)
            return
        self.all_down = False
        if here.node.check(here) == "ok":       # 整個網路斷了一下，不是代理的事
            here.node.ok()
            return
        at = states.index("ok")
        others[at].node.up()                    # 之前標成壞的，現在好了就直接用
        for r in others[:at]:
            r.node.sink()
        if here.node.sink():
            self._tell(self, NEXT, here)

    def _look_back(self, route) -> None:
        node = route.node
        if node.check(route) != "ok":
            node.good, node.look = 0, time.monotonic() + LATER
            return
        node.good += 1
        if node.good >= TIMES and node.down and not self._stop.is_set():
            node.up()
            self._tell(self, BACK, route)
