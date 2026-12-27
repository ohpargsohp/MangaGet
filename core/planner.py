"""
planner.py — 一堆漫畫、幾個快慢不同的網站：誰去哪抓、大約多久抓完

網站的快慢差好幾倍，照話數平均分，快的早就閒著，慢的還在排，反而更久；所以照速度分。
一部漫畫只用一個網站，不拆開。全部是純計算，不碰網路和硬碟。
"""

from __future__ import annotations

import json
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import safe_json

# 抓一話要幾秒（不含休息），還沒有自己的紀錄時用。2026-12 台灣家用網路實測
TYPICAL = {"dm5": 1.1, "8comic": 5.0, "mangabz": 6.0, "copymanga": 4.0, "manhuagui": 4.0, "goda": 6.0, "manhua1234": 6.0}
UNKNOWN = 5.0
SLOWEST = 60.0              # 一話超過這麼久多半是網站在忙線，不當成平常的速度
TIDY = 60                   # 最多回頭檢查幾部能不能留在原本的網站；每一部都要重算一次，幾百部會卡住畫面
MEMORY = 40                 # 大約看最近幾話的平均
ENOUGH = 10                 # 抓滿幾話才評價快慢
RECENT = 100                # 評價快慢大約看最近幾話
USUAL = 20                  # 評價時都換算成幾張的一話
FAST, FINE = 0.1, 0.25      # 平均一張圖幾秒以內算快、算普通；再久算慢


@dataclass(frozen=True)
class Lane:
    """一個網站：抓一話連休息要幾秒、同時幾部、是不是每頁都要等很久（有空位時排最後）。"""
    cost: float
    seats: int = 1
    slow: bool = False


@dataclass(frozen=True)
class Load:
    """一部還沒抓完的漫畫。options 是可以用的網站，照使用者排的順序；now 是現在用的。"""
    id: object
    chapters: int
    options: tuple[str, ...]
    now: str = ""


def pick_next(sites: list[str], busy: Counter, lanes: dict[str, Lane]) -> int | None:
    """
    輪到第幾個；每個網站的位子都滿了回 None。同一個網站裡照排隊順序。
    先後只有在使用者設了「總共幾部」時才有差：先給正在抓最少的網站，每頁要等很久的排最後。
    """
    can = [i for i, s in enumerate(sites) if busy[s] < lanes[s].seats]
    return min(can, key=lambda i: (lanes[sites[i]].slow, busy[sites[i]]), default=None)


def estimate(queue: list[tuple[str, int]], lanes: dict[str, Lane], total: int) -> float:
    """queue 是 [(網站, 話數)]，照排隊順序；total 是總共幾部，0 不限。回傳全部抓完大約幾秒。"""
    waiting, running, now = [q for q in queue if q[1] > 0], [], 0.0
    while waiting or running:
        while not total or len(running) < total:
            i = pick_next([s for s, _ in waiting], Counter(s for _, s in running), lanes)
            if i is None:
                break
            site, n = waiting.pop(i)
            running.append((now + n * lanes[site].cost, site))
        running.sort()
        now, _ = running.pop(0)
    return now


def share(loads: list[Load], fixed: list[tuple[str, int]], lanes: dict[str, Lane], total: int) -> dict:
    """
    照速度分：回傳 {id: 網站}。fixed 是已經決定、不能動的 [(網站, 話數)]。
    先放只有一個選擇的和話多的，每一部都去「加上它之後最早抓完」的網站。
    """
    ends = {s: [0.0] * lane.seats for s, lane in lanes.items()}

    def add(site: str, n: int) -> None:
        seat = min(range(len(ends[site])), key=ends[site].__getitem__)
        ends[site][seat] += n * lanes[site].cost

    for site, n in sorted(fixed, key=lambda f: -f[1]):
        add(site, n)
    where = {}
    for x in sorted(loads, key=lambda x: (len(x.options) > 1, -x.chapters)):
        where[x.id] = min(x.options, key=lambda s: min(ends[s]) + x.chapters * lanes[s].cost)
        add(where[x.id], x.chapters)

    # 留在原本的網站也不會比較慢的，就不要換
    def seconds() -> float:
        return estimate(fixed + [(where[x.id], x.chapters) for x in loads], lanes, total)
    best = seconds()
    for x in sorted(loads, key=lambda x: x.chapters)[:TIDY]:
        if x.now in x.options and where[x.id] != x.now:
            moved, where[x.id] = where[x.id], x.now
            if seconds() > best + 0.5:
                where[x.id] = moved
    return where


@dataclass(frozen=True)
class Rate:
    """一個網站快不快，見 _Fit。"""
    level: str              # "fast"、"fine"、"slow"；"few" 抓得不夠多，還說不準；"told" 網站規定每頁要隔很久
    seconds: float = 0.0    # 平均一張圖幾秒；"told" 是規定隔幾秒
    chapters: int = 0       # 看過幾話


class _Fit:
    """
    一話的張數和秒數，邊抓邊記，換算成「USUAL 張的一話，平均一張幾秒」。
    直接拿秒數除以張數不公平：每一話都要先花時間查網址，張數少的漫畫平均起來就顯得慢，
    結果比的是最近抓了哪部漫畫，不是網站。所以分成固定的時間和每張的時間來算（直線擬合）。
    """

    def __init__(self, n: int = 0, *sums: float):
        self.n = n                          # 幾話，最多 RECENT
        self.sums = list(sums) or [0.0] * 4     # 張數、秒數、張數²、張數×秒數 的平均

    def add(self, images: int, seconds: float) -> None:
        self.n = min(self.n + 1, RECENT)
        for i, v in enumerate((images, seconds, images * images, images * seconds)):
            self.sums[i] += (v - self.sums[i]) / self.n

    def seconds(self) -> float:
        if not self.n:
            return 0.0
        p, s, pp, ps = self.sums
        spread, even = pp - p * p, s / p
        each = (ps - p * s) / spread if spread > 9 else even       # 張數都差不多就分不出來，照比例算
        each = max(0.0, min(even, each))
        return (s + each * (USUAL - p)) / USUAL

    @classmethod
    def load(cls, v) -> "_Fit | None":
        ok = isinstance(v, list) and len(v) == 5 and all(isinstance(x, (int, float)) and x > 0 for x in v) and v[2] <= SLOWEST
        return cls(int(v[0]), *map(float, v[1:])) if ok else None


class Pace:
    """cache/pace.json：各網站在這台電腦上抓一話、抓一張圖平均要幾秒。下載執行緒會同時寫，所以要鎖。"""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        saved = safe_json.load(self.path, dict) if self.path else {}
        self._seen = {k: (float(v[0]), int(v[1])) for k, v in saved.items() if _pair(v[:2] if isinstance(v, list) else v)}
        self._fit = {k: f for k, v in saved.items() if k in self._seen and (f := _Fit.load(v[2:]))}

    def of(self, site: str) -> float:
        return self._seen.get(site, (TYPICAL.get(site, UNKNOWN), 0))[0]

    def known(self, site: str) -> bool:
        """在這台電腦上抓過，或知道大概多快。"""
        return site in self._seen or site in TYPICAL

    def rate(self, site: str, interval: float = 0.0) -> Rate:
        fit = self._fit.get(site) or _Fit()
        with self._lock:
            seconds, n = fit.seconds(), fit.n
        if interval > 0:
            return Rate("told", interval, n)
        if n < ENOUGH:
            return Rate("few", seconds, n)
        return Rate("fast" if seconds <= FAST else "fine" if seconds <= FINE else "slow", seconds, n)

    def learn(self, site: str, seconds: float, images: int = 0) -> None:
        seconds = min(seconds, SLOWEST)
        with self._lock:
            mean, n = self._seen.get(site, (TYPICAL.get(site, UNKNOWN), 4))     # 一開始那幾話不要讓它跳太大
            n = min(n + 1, MEMORY)
            self._seen[site] = (mean + (seconds - mean) / n, n)
            if images > 0:
                self._fit.setdefault(site, _Fit()).add(images, seconds)     # 評價只看真的量到的，不從大概的數字開始

    def save(self) -> None:
        if self.path is None:
            return
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                data = {k: [round(m, 2), n] for k, (m, n) in self._seen.items()}
                for k, f in self._fit.items():
                    data[k] += [f.n, *(round(x, 4) for x in f.sums)]
                self.path.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass                                    # 只是估時間用的，存不了就算了


def fastest_first(keys: list[str], rates: dict[str, Rate]) -> list[str]:
    """快的在前。還說不準的排在後面，規定要隔很久的排最後；同一種裡維持原本的先後。"""
    def place(k: str) -> tuple:
        r = rates[k]
        return {"few": 1, "told": 2}.get(r.level, 0), 0 if r.level in ("few", "told") else r.seconds
    return sorted(keys, key=place)


def _pair(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v) and 0 < v[0] <= SLOWEST
