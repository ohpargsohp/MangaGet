"""
engine/rescan.py — 重掃來源的引擎部分：掃好幾部漫畫在各網站的狀況、建議、分流、整批換過去

「重掃來源」視窗（gui/rescan_dialog.py）和 AI、指令用的是同一套判斷：RescanWork。
掃描一個網站一條執行緒。規定要等很久的網站（拷貝漫畫、漫畫櫃）最後才掃，而且只掃其他網站都沒有的，除非說要全部掃。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread

from core import chapter_store
from core.download_manager import TaskState
from core.hanzi import fold
from core.parser_engine import can_search, typo_urls
from core.planner import Load, estimate, share
from core.shelf import record_id
from core.sources import Offer, SourceScanner, Wanted, behind, choose, split_move
from core.updates import _key

WAIT, SILENT = "wait", "silent"         # 這一格還沒掃到／網站沒回應
STOP_WAIT = 20                          # 換網站前，等正在抓的任務停下來，最多等幾秒


@dataclass
class Row:
    rec: dict
    title: str
    folder: Path
    key: str                            # 現在用的網站；"" 是還不知道
    marked: bool                        # 有沒有書籤
    pinned: bool                        # 使用者指定過，不要自己改掉
    offers: dict = field(default_factory=dict)      # 站台代號 → Offer／None（沒有）／SILENT；還沒掃到的不在裡面
    pick: str = ""                      # 要用哪個網站
    best: str = ""                      # 建議用哪個
    touched: bool = False               # 使用者自己選過了，之後掃到別的也不要改
    plan: str = "best"                  # 沒有自己選的話照什麼決定："best" 建議的、"spread" 分流


class ApplyThread(QThread):
    """按下確定後：在每一話的標記裡記下新網址，再把還沒抓完的任務分好。圖完全不動。"""

    def __init__(self, links: list[tuple], moves: list[tuple]):
        super().__init__()
        self.links, self.moves = links, moves
        self.plans: list[tuple] = []        # (任務, Offer, 改到新網站抓的話, 留在原本網站的話, 原本有沒有在抓)

    def run(self) -> None:
        for folder, url in self.links:
            try:
                chapter_store.link(folder, url)
            except OSError:                 # 唯讀或被佔住：那話之後會當成沒抓過，不影響其他話
                pass
        end = time.monotonic() + STOP_WAIT
        for task, offer, going, odd in self.moves:
            while task._claimed and time.monotonic() < end:
                time.sleep(0.05)
            self.plans.append((task, offer, *split_move(task.chapters, task.out_dir, task.title, offer, odd), going))


def _minutes(seconds: float) -> int:
    return max(1, round(seconds / 60))


class LinkThread(QThread):
    """在每一話的標記裡記下新網站的網址。只寫標記，不碰圖。"""

    def __init__(self, pairs: list[tuple[Path, str]]):
        super().__init__()
        self.pairs = pairs

    def run(self) -> None:
        for folder, url in self.pairs:
            try:
                chapter_store.link(folder, url)
            except OSError:         # 一話寫不進去（唯讀、被佔住）：那話之後會當成沒抓過，不影響其他話
                pass


class RescanWork:
    """
    跟一個 QObject 合在一起用。套用之後：
      picked   [(書架記錄, Offer, 是不是使用者自己指定的)]
      plans    還沒抓完的任務要怎麼分（見 ApplyThread）
      looked   每個網站都回答了、卻沒有選的書架代號（只給不知道是哪個網站的用，之後不再提醒）
    """

    def _setup_rows(self, win, recs: list[dict], plan: str) -> None:
        self.win = win
        self.picked: list[tuple] = []
        self.plans: list[tuple] = []
        self.looked: set[str] = set()
        self.sites = [c for c in win.registry.all_sites() if c.enabled and (
            can_search(c) or any(r.get("site_key") == c.key for r in recs))]
        self.slow_sites = [c for c in self.sites if c.page_interval]
        self.rows = [Row(r, r["title"], win._folder_of(r), self._key_of(r), win._bookmarked(r.get("url", "")), bool(r.get("pin")),
                         pick=self._key_of(r), plan=plan) for r in recs]
        self._by_id = {record_id(row.rec): i for i, row in enumerate(self.rows)}
        self._urls = {_key(r["url"]): record_id(r) for r in win.shelf.all() if r.get("url")}
        self._scanners: list[SourceScanner] = []
        self._slow_done = False
        self._applier: ApplyThread | None = None

    # ---------- 看得到的地方：視窗會蓋掉 ----------
    def _refresh(self) -> None:
        self._spread()

    def _row_changed(self, i: int) -> None: ...

    def _slow_all(self) -> bool:
        """慢的網站也全部掃嗎。"""
        return False

    def _done(self) -> None:
        """標記寫好、任務停好了，可以套用。"""

    # ---------- 掃描 ----------
    def _key_of(self, rec: dict) -> str:
        if not rec.get("url"):
            return ""
        cfg = self.win.registry.resolve(rec["url"])
        return cfg.key if cfg else rec.get("site_key", "")

    def _start(self) -> None:
        self._slow_done = False
        fast = [c for c in self.sites if not c.page_interval]
        for cfg in fast:
            self._scan(cfg, self.rows)
        if not fast:
            self._start_slow()
        self._refresh()

    def _scan(self, cfg, rows: list[Row]) -> None:
        todo = [Wanted(record_id(r.rec), r.title, r.folder, r.rec["url"] if r.key == cfg.key else "") for r in rows]
        if not todo:
            return
        count, gap = self.win._check_pace(cfg)
        s = SourceScanner(cfg, todo, self.win.sources, self.win.gw.policy, self.win.dl.gate_of, self.win._log, pause=gap, count=count)
        s.offered.connect(self._offered, Qt.QueuedConnection)
        s.finished.connect(self._scanned, Qt.QueuedConnection)
        self._scanners.append(s)
        s.start()

    def _start_slow(self, *_) -> None:
        """慢的網站：只掃別的網站都沒有（或對不齊）的，和現在就在用它的；勾了就全部掃。"""
        for cfg in self.slow_sites:
            busy = {w.rid for s in self._scanners if s.cfg is cfg for w in s.todo}
            self._scan(cfg, [r for r in self.rows if cfg.key not in r.offers and record_id(r.rec) not in busy and (
                self._slow_all() or r.key == cfg.key or not any(isinstance(o, Offer) and o.sure for o in r.offers.values()))])
        self._refresh()

    def _scanned(self) -> None:
        for s in [s for s in self._scanners if s.isFinished()]:
            s.wait()
            self._scanners.remove(s)
        if not self._scanners and not self._slow_done:
            self._slow_done = True
            self._start_slow()
        self._refresh()

    def _again(self) -> None:
        self._stop()
        self.win.sources.forget()
        for r in self.rows:
            r.offers.clear()
        self._start()

    def _offered(self, rid: str, key: str, offer: Offer | None, answered: bool) -> None:
        i = self._by_id[rid]
        self.rows[i].offers[key] = offer if offer or answered else SILENT
        self._suggest(self.rows[i])
        self._row_changed(i)
        self._refresh()

    # ---------- 建議 ----------
    def _usable(self, row: Row) -> list[Offer]:
        """找到的，照網站順序；已經是書架上另一部的不算。"""
        return [o for c in self.sites if isinstance(o := row.offers.get(c.key), Offer) and not self._taken(row, o)]

    def _taken(self, row: Row, offer: Offer) -> bool:
        mine = record_id(row.rec)
        if self._urls.get(_key(offer.url), mine) != mine:
            return True
        return any(r is not row and r.pick == offer.cfg.key and isinstance(o := r.offers.get(r.pick), Offer)
                   and _key(o.url) == _key(offer.url) for r in self.rows)

    def _suggest(self, row: Row) -> None:
        usable = self._usable(row)
        # 現在用的網站沒回應：不知道它是不是比較新，先不要建議換掉
        best = None if row.offers.get(row.key) == SILENT else choose(usable)[0]
        row.best = best.cfg.key if best else ""
        if not row.touched and row.plan == "best":
            row.pick = row.key if row.pinned or not row.best else row.best

    def _spread(self) -> None:
        """
        分流：還沒抓完的，在一樣新的網站之間照速度分。每一頁要等很久的網站不參加。
        已經抓完的不換，除非現在的網站話比較舊。使用者指定過的都不動。
        """
        rows = [r for r in self.rows if r.plan == "spread" and not r.touched]
        for r in rows:
            r.pick = r.key
        slow = {c.key for c in self.slow_sites}
        loads = []
        for r in rows:
            if r.pinned or r.offers.get(r.key) == SILENT:
                continue
            good = [o for o in self._usable(r) if o.sure]
            newest = [o.cfg.key for o in good if not behind(o, good)]
            options = tuple(k for k in newest if k not in slow)
            if options and (left := sum(t.left for t in self._tasks_of(r))):
                loads.append((r, Load(record_id(r.rec), left, options, r.key)))
            elif r.best and r.key not in newest:
                r.pick = r.best
        if not loads:
            return
        mine = {id(t) for r, _ in loads for t in self._tasks_of(r)}
        fixed = [(k, n) for t, k, n in self._queue_after() if id(t) not in mine]
        lanes = self._lanes({k for k, _ in fixed} | {k for _, x in loads for k in x.options})
        where = share([x for _, x in loads], fixed, lanes, self.win.dl.total)
        for r, x in loads:
            r.pick = where[x.id]
            if self._taken(r, r.offers[r.pick]):        # 書架上簡繁各一部，剛好分到同一個網頁
                r.pick = r.key

    # ---------- 還沒抓完的 ----------
    def _queue_after(self, change: bool = True) -> list[tuple]:
        """換好之後 [(任務, 在哪個網站抓, 還有幾話)]，照排隊順序。change=False 是不換的話。"""
        site = {id(t): r.pick for r in self._changes() for t in self._tasks_of(r)} if change else {}
        return [(t, site.get(id(t), t.cfg.key), t.left) for t in self.win.dl.tasks if t.left]

    def _lanes(self, keys) -> dict:
        return {k: self.win.dl.lane_of(k) for k in keys}

    def _changes(self) -> list[Row]:
        return [r for r in self.rows if r.pick != r.key and isinstance(r.offers.get(r.pick), Offer)]

    def _tasks_of(self, row: Row) -> list:
        return [t for t in self.win.dl.tasks if t.state != TaskState.DONE and (
            t.out_dir == row.folder or (t.source_url and t.source_url == row.rec.get("url")))]

    def _loads(self) -> tuple[list[tuple[str, int]], int, int]:
        """（換好之後各網站還有幾話，多的在前；大約幾分鐘；不換要幾分鐘）。都抓完了的話第一個是空的。"""
        after, before = ([(k, n) for _, k, n in self._queue_after(change)] for change in (True, False))
        count: dict[str, int] = {}
        for k, n in after:
            count[k] = count.get(k, 0) + n
        return [(k, count[k]) for k in sorted(count, key=lambda k: -count[k])], *(
            _minutes(estimate(q, self._lanes({k for k, _ in q}), self.win.dl.total)) if q else 0 for q in (after, before))

    # ---------- 選 ----------
    def _pick_plan(self, i: int, plan: str) -> None:
        row = self.rows[i]
        row.touched, row.plan = False, plan
        self._suggest(row)

    def _pick_site(self, i: int, key: str) -> bool:
        """整批改用某個網站時：對不齊的、比現在用的還舊的不選，免得一次換掉反而少了話。"""
        row = self.rows[i]
        offer, now = row.offers.get(key), row.offers.get(row.key)
        if not isinstance(offer, Offer) or not offer.sure or self._taken(row, offer) or (
                isinstance(now, Offer) and behind(offer, [now, offer])):
            return False
        row.pick, row.touched = key, True
        return True

    # ---------- 套用 ----------
    def _apply(self) -> bool:
        """先在背景寫標記、等正在抓的停下來，好了再叫 _done()。沒有要換的回 False。"""
        changes = self._changes()
        if self._applier is not None or not changes:
            return False
        self._stop()
        links, moves = [], []
        for r in changes:
            offer = r.offers[r.pick]
            self.picked.append((r.rec, offer, r.touched and r.pick != r.best))      # 分流分到的不算使用者指定
            links += [(folder, ch.url) for folder, ch in offer.pairs]
            now = r.offers.get(r.key)
            odd = typo_urls(now.chapters) if isinstance(now, Offer) else set()
            for t in self._tasks_of(r):
                going = t._submitted
                self.win.dl.stop_task(t)
                moves.append((t, offer, going, odd))
        self.looked = {record_id(r.rec) for r in self.rows if not r.key and r.pick == r.key
                       and all(r.offers.get(c.key, SILENT) != SILENT for c in self.sites if not c.page_interval)}
        self._applier = ApplyThread(links, moves)
        self._applier.finished.connect(self._applied, Qt.QueuedConnection)
        self._refresh()
        self._applier.start()
        return True

    def _applied(self) -> None:
        self._applier.wait()
        self.plans, self._applier = self._applier.plans, None
        self._done()

    def _stop(self) -> None:
        for s in self._scanners:
            s.cancel.set()
            s.offered.disconnect()
            s.finished.disconnect()
            self.win._keep_until_done(s)        # 可能還在等網站，執行緒不能中途銷毀
        self._scanners = []


class RescanJob(QObject, RescanWork):
    """沒有視窗的重掃：AI 和指令用。掃完等人看過結果、說要換，才會改。"""

    def __init__(self, win, recs: list[dict], plan: str, slow: bool = False):
        super().__init__(win)
        self.slow, self.plan = slow, plan
        self.back: Callable[[], None] | None = None         # 換好之後才有的復原
        self.done = False
        self._setup_rows(win, sorted(recs, key=lambda r: fold(r.get("title", ""))), plan)
        self._start()

    def _slow_all(self) -> bool:
        return self.slow

    @property
    def scanning(self) -> bool:
        return bool(self._scanners) or not self._slow_done

    @property
    def applying(self) -> bool:
        return self._applier is not None

    def stop(self) -> None:
        self._stop()
        self._slow_done = True
        self.win.sources.save()

    def _scanned(self) -> None:
        super()._scanned()
        if not self.scanning:
            self.win.sources.save()

    def _done(self) -> None:
        self.back = self.win._apply_sources(self.picked, self.plans, False, self.looked)
        self.done = True

    def undo(self) -> None:
        """還在換的時候也按得到復原：先記著，換好馬上改回去。"""
        if self.back is not None:
            self.back()
        elif self.applying:
            done = self._done

            def then() -> None:
                done()
                self.back()
            self._done = then


class RescanPart:
    """引擎的一部分：目前這一輪沒有視窗的重掃，一次只有一個。"""

    def _setup_rescan(self) -> None:
        self.rescan: RescanJob | None = None

    def _rescan_start(self, recs: list[dict], plan: str, slow: bool) -> RescanJob:
        if self.rescan is not None:
            self.rescan.stop()
            self.rescan.deleteLater()
        self.rescan = RescanJob(self, recs, plan, slow)
        return self.rescan

    def _rescan_threads(self) -> list:
        r = self.rescan
        return [] if r is None else [*r._scanners, r._applier]

    def _rescan_shutdown(self) -> None:
        if self.rescan is not None:
            if self.rescan._applier is not None:
                self.rescan._applier.wait(3000)
            self.rescan.stop()
