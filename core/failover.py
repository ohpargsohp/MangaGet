"""
failover.py — 代理和它的備用：壞了換過去，好了換回來

只有代理自己壞了才換。網站說忙線、擋下來，換一條路也不該再敲門，所以跟這裡無關（那些記在 SiteGate）。
怎樣算壞：連續 TIMES 次都不通，每次隔 GAP 秒，而且備用的是好的。只有備用的好、原本的又通了，那是整個網路斷了一下，不換。
怎樣算好：換過去至少 STAY 秒之後，連續 TIMES 次都通，每次隔 LOOK 秒。太急著換回來，時好時壞的代理會一直換來換去。
兩個都壞就留在原地等，不會改成直接連。

平常什麼都不做，沒有一直在跑的執行緒：出問題時才查；用備用的時候，有請求要送才順便看原本的好了沒。
"""

from __future__ import annotations

import threading
import time
from typing import Callable

TIMES, GAP = 3, 2.0
FINE = 10.0             # 剛查過是好的，幾秒內不再查（好幾條執行緒會同時來說連不上）
STAY, LOOK, LATER = 600.0, 60.0, 300.0          # LATER：看了還沒好，多久後再看

SPARE, MAIN, BOTH = "spare", "main", "both"     # 告訴外面：換到備用、換回來、兩個都壞


class Failover:
    """main、spare 是兩條 Route。tell(self, 發生什麼) 會從背景執行緒呼叫。stop 設定了就不再查。"""

    def __init__(self, main, spare, tell: Callable[[Failover, str], None], stop: threading.Event):
        self.main, self.spare, self._tell, self._stop = main, spare, tell, stop
        main.pair = spare.pair = self
        self.on_spare = False
        self.both = False                       # 兩個都壞（查過、也說過了）
        self._lock, self._idle = threading.Lock(), threading.Event()
        self._idle.set()
        self._fine = self._look = 0.0           # 什麼時候之前不用再查、什麼時候該看原本的好了沒
        self._good = 0

    # ---------- 給送請求的人 ----------
    def now(self):
        """現在該走哪一條。"""
        if self.on_spare and time.monotonic() >= self._look:
            self._start(self._look_back)
        return self.spare if self.on_spare else self.main

    def settle(self, route, cancel: threading.Event) -> bool:
        """走 route 出了問題：查清楚再回來。True 是已經換到另一條，可以馬上再試。"""
        self.trouble(route)
        while not self._idle.wait(0.05):
            if cancel.is_set() or self._stop.is_set():
                return False
        return route is not (self.spare if self.on_spare else self.main)

    def trouble(self, route) -> None:
        """走 route 出了問題。在背景查，不用等。"""
        if route is (self.spare if self.on_spare else self.main) and time.monotonic() >= self._fine:
            self._start(self._confirm)

    def back(self) -> None:
        """使用者要現在就換回來。真的還是壞的話，下一個請求又會換過去。"""
        with self._lock:
            self.on_spare, self._good, self._fine = False, 0, 0.0

    # ---------- 背景 ----------
    def _start(self, what: Callable[[], None]) -> None:
        with self._lock:
            if not self._idle.is_set() or self._stop.is_set():
                return
            self._idle.clear()

        def run() -> None:
            try:
                what()
            finally:
                self._idle.set()
        threading.Thread(target=run, name="代理", daemon=True).start()

    def _confirm(self) -> None:
        was = self.on_spare
        here, other = (self.spare, self.main) if was else (self.main, self.spare)
        for n in range(TIMES):
            if n and self._stop.wait(GAP):
                return
            if here.check() == "ok":
                self._fine, self.both = time.monotonic() + FINE, False
                return
        if other.check() != "ok":
            if not self.both and not self._stop.is_set():
                self.both = True
                self._tell(self, BOTH)
            return
        if here.check() == "ok":                # 整個網路斷了一下，不是代理的事
            self._fine, self.both = time.monotonic() + FINE, False
            return
        self._move(was, not was)

    def _look_back(self) -> None:
        if self.main.check() != "ok":
            self._good, self._look = 0, time.monotonic() + LATER
            return
        self._good, self._look = self._good + 1, time.monotonic() + LOOK
        if self._good >= TIMES:
            self._move(True, False)

    def _move(self, was: bool, to_spare: bool) -> None:
        with self._lock:
            if self.on_spare != was or self._stop.is_set():         # 查的時候使用者自己換了
                return
            self.on_spare, self._good, self.both = to_spare, 0, False
            self._fine, self._look = 0.0, time.monotonic() + STAY
        self._tell(self, SPARE if to_spare else MAIN)
