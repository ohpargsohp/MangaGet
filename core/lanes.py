"""
lanes.py — 一個網站開幾個櫃台：檢查新話、重掃來源共用

每個櫃台辦完一部，休息幾秒，再叫下一號。幾個櫃台、休息多久，每個網站各自設定（SiteSpeed.checks、check_rest）。
網站喊忙或一直失敗時，這一輪只留一個櫃台。同時還是要過 SiteGate：網站規定的間隔、暫停都照它的。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable

from .http_gateway import Cancelled, SiteGate


class Lanes:
    def __init__(self, items: Iterable, count: int, gap: float, cancel: threading.Event, gate: SiteGate | None = None):
        self._items, self._lock = iter(items), threading.Lock()
        self.count, self.gap, self.cancel, self.gate = max(1, count), gap, cancel, gate
        self._before = gate.troubles if gate else 0
        self._broken: BaseException | None = None

    def run(self, do: Callable[[object], bool]) -> None:
        """do(一部) 回傳有沒有真的去問網站；沒有的話（早就知道答案）不用休息。全部辦完才回來。"""
        others = [threading.Thread(target=self._lane, args=(i, do), daemon=True) for i in range(1, self.count)]
        for t in others:
            t.start()
        self._lane(0, do)
        for t in others:
            t.join()
        if self._broken is not None:
            raise self._broken

    def _lane(self, number: int, do) -> None:
        try:
            while not self.cancel.is_set() and self._broken is None and number < self.count:
                with self._lock:
                    try:
                        item = next(self._items)
                    except StopIteration:
                        return
                asked = do(item)
                if self.gate and (self.gate.troubles > self._before or self.gate.hold_left() > 0):
                    self.count = 1              # 其他櫃台辦完手上這一部就收
                if asked and self.cancel.wait(self.gap):
                    return
        except Cancelled:
            pass
        except Exception as exc:  # noqa: BLE001  帶回去給開櫃台的那一邊
            self._broken = exc
