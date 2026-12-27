"""
proxy_diary.py — 代理的測速紀錄，和怎麼照紀錄排順序

  Diary.add      記下一次測速。每個網站、每個代理只留最近 KEEP 次
  Diary.order    一個網站該怎麼排：先比穩不穩，再比快不快。差不多的不動，才不會每天換來換去
  Diary.due      今天要測哪些：一天一次；新加入的先測一次
  Diary.settled  這一站今天能不能動

調整順序只因為代理好不好，不是為了躲網站：網站喊過忙、擋過我們，REFUSED 秒內那一站不測也不換。
存在 cache/proxy_tests.json，只有代理的代號和秒數，沒有位址。全部在主執行緒用。
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from statistics import median

from . import safe_json
from .speedtest import TRIES

KEEP, OLD = 5, 14 * 86400           # 看最近幾次；太久以前的不算
ENOUGH, SURE = 2, 3                 # 測過幾次才能比穩不穩、比快不快：只看一次會被剛好卡一下騙
FASTER = 0.7                        # 要快三成以上才換
REFUSED = 86400.0
TOGETHER = 3600.0                   # 一小時內測好幾次算一次：不然連按幾下，就等於「最近幾次」了

STEADY, FAST = "steady", "fast"     # 為什麼換


def another_day(last: float, now: float) -> bool:
    """跟上次不是同一天。隔太近的不算：半夜 11:59 測完，12:00 不用再測。"""
    return abs(now - last) > 6 * 3600 and datetime.fromtimestamp(last).date() != datetime.fromtimestamp(now).date()


class Diary:
    def __init__(self, path: Path | None = None, log=None):
        self.path, self._log = Path(path) if path else None, log or (lambda _m: None)
        saved = safe_json.load(self.path, dict, self._log) if self.path else {}
        self.last = _number(saved.get("last"))              # 上次全部測過一輪
        self.seen: set[str] = {str(i) for i in _of(saved.get("seen"), list)}
        self.touched = _times(saved.get("touched"))         # 每一站的順序上次什麼時候動過（自動的、使用者自己動的都算）
        self.refused = _times(saved.get("refused"))         # 每一站上次什麼時候喊忙、擋我們
        self.moves = [m for m in _of(saved.get("moves"), list) if isinstance(m, dict) and {"at", "site", "first", "why"} <= m.keys()]
        self.looks: dict[str, dict[str, list]] = {}         # {網站: {代理: [[時間, 幾秒或 None, 中立主機通了幾次]]}}
        for site, by in _of(saved.get("looks"), dict).items():
            for pid, looks in _of(by, dict).items():
                if good := [x for x in _of(looks, list) if _is_look(x)]:
                    self.looks.setdefault(site, {})[pid] = good

    def save(self) -> None:
        if self.path is None:
            return
        try:
            safe_json.save(self.path, {"last": self.last, "seen": sorted(self.seen), "touched": self.touched, "refused": self.refused,
                                       "moves": self.moves, "looks": self.looks})
        except OSError as exc:
            self._log(str(exc))

    # ---------- 記 ----------
    def add(self, good: dict[str, int], took: dict[str, dict[str, float | None]], everyone: bool = True) -> None:
        """
        good 是 {代理: 中立主機通了幾次}，took 是 {網站: {代理: 幾秒或 None}}。
        一個網站誰都連不上的話不記：那是網站掛了，或這台電腦沒有網路，不是代理的事。
        everyone：清單裡的全部都測了，今天不用再測。
        """
        now = time.time()
        for site, got in took.items():
            if all(got.get(p) is None for p in good):
                continue
            for pid, n in good.items():
                looks = self.looks.setdefault(site, {}).setdefault(pid, [])
                if looks and abs(now - looks[-1][0]) < TOGETHER:
                    looks.pop()
                looks.append([now, got.get(pid), n])
                del looks[:-KEEP]
        self.seen |= good.keys()
        if everyone and any(good.values()):             # 一個都不通，多半是沒有網路，等一下再試
            self.last = now

    def forget(self, pid: str) -> None:
        """刪掉了，或改成別的位址：以前的不算。"""
        self.seen.discard(pid)
        for by in self.looks.values():
            by.pop(pid, None)

    def move(self, site: str, first: str, why: str) -> None:
        self.touched[site] = time.time()
        self.moves = [*self.moves, {"at": time.time(), "site": site, "first": first, "why": why}][-10:]

    # ---------- 查 ----------
    def due(self, ids: list[str]) -> list[str]:
        return list(ids) if another_day(self.last, time.time()) else [i for i in ids if i not in self.seen]

    def calm(self, site: str) -> bool:
        """最近沒有喊忙、擋我們。"""
        return abs(time.time() - self.refused.get(site, 0.0)) > REFUSED

    def settled(self, site: str, own: bool = True) -> bool:
        """今天能不能動這一站。跟整體一樣的（own 是 False），整體今天動過也不行。"""
        last = max(self.touched.get(site, 0.0), 0.0 if own else self.touched.get("", 0.0))
        return self.calm(site) and another_day(last, time.time())

    def order(self, site: str, line: list[str]) -> tuple[list[str], str]:
        """回傳（該怎麼排, 為什麼換了第一個）。一個一個往前比，贏過前一個才往前；測得不夠的不動。"""
        marks, out = {p: self._mark(site, p) for p in line}, list(line)
        moved = True
        while moved:
            moved = False
            for i in range(len(out) - 1):
                if _beats(marks[out[i + 1]], marks[out[i]]):
                    out[i], out[i + 1], moved = out[i + 1], out[i], True
        if out[:1] == line[:1]:
            return out, ""
        return out, FAST if marks[out[0]][1] == marks[line[0]][1] else STEADY

    def _mark(self, site: str, pid: str) -> tuple[int, int, float]:
        """（測過幾次, 多不穩：0 很穩～3 都連不上, 平常幾秒）"""
        looks = [x for x in self.looks.get(site, {}).get(pid, ()) if abs(time.time() - x[0]) < OLD]
        took = [x[1] for x in looks if x[1] is not None]
        bad = sum(x[1] is None or x[2] < TRIES - 1 for x in looks)
        shaky = 3 if not took else 0 if bad <= 1 else 2 if bad * 2 > len(looks) else 1
        return len(looks), shaky, median(took) if took else 0.0

    def latest(self) -> tuple[dict[str, int], dict[str, dict[str, float | None]]]:
        """每一格最近一次的結果，跟 add() 收的一樣。給畫面上的表用。"""
        good = {p: looks[-1][2] for by in self.looks.values() for p, looks in by.items()}
        return good, {site: {p: looks[-1][1] for p, looks in by.items() if looks[-1][2]} for site, by in self.looks.items()}


def _beats(a: tuple[int, int, float], b: tuple[int, int, float]) -> bool:
    if min(a[0], b[0]) < ENOUGH:
        return False
    if a[1] != b[1]:
        return a[1] < b[1]
    return a[1] < 3 and min(a[0], b[0]) >= SURE and a[2] <= b[2] * FASTER


def _of(x, kind: type):
    return x if isinstance(x, kind) else kind()


def _number(x) -> float:
    return float(x) if isinstance(x, (int, float)) and 0 <= x < 1e11 else 0.0


def _times(x) -> dict[str, float]:
    return {str(k): _number(v) for k, v in _of(x, dict).items()}


def _is_look(x) -> bool:
    return (isinstance(x, list) and len(x) == 3 and isinstance(x[0], (int, float)) and isinstance(x[2], int)
            and (x[1] is None or isinstance(x[1], (int, float))))
