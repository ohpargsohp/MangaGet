"""
search.py — 用名稱搜尋漫畫

一次搜尋會同時問所有開著、而且 plugin 有提供 search() 的網站。每個網站：
  1. 簡體、繁體兩種寫法都問（core/hanzi.py 的 spellings），結果用網址合併
  2. 走下載用的同一個閘門，網站正在要求暫停時不會去敲門
一個網站失敗不影響其他網站；有一種寫法問到就算數。

排序看「名稱有多像」，不看網站給的順序，因為有的網站會拿不相干的湊滿一頁。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from .hanzi import fold, spellings
from .http_gateway import Cancelled, HttpGateway, HttpPolicy
from .i18n import tr
from .parser_engine import SearchHit, can_search, knows_both_scripts, search_site
from .site_registry import SiteConfig

NOT_ALIKE = 6           # 到這一級就是「不太像」，平常先收起來


def alikeness(text: str, hit: SearchHit) -> int:
    """0 完全一樣，數字越大越不像；NOT_ALIKE 是不太像。簡繁、大小寫、空白和標點都不計較。"""
    want, title = fold(text), fold(hit.title)
    if not want or not title:
        return NOT_ALIKE
    if title == want:
        return 0
    if title.startswith(want):
        return 1
    if want in title:
        return 2
    words = [w for w in map(fold, text.split()) if w]
    if len(words) > 1 and all(w in title for w in words):       # 「異世界 劍聖」：兩個詞分開出現也算
        return 3
    if hit.sure:                                                # 網站說是（多半是別名），相信它
        return 4
    if (len(title) > 1 and title in want) or SequenceMatcher(None, want, title).ratio() >= 0.6:
        return 5                                                # 打錯一個字、多打幾個字
    return NOT_ALIKE


def _order(text: str, level: int, hit: SearchHit, place: int) -> tuple:
    """
    一樣像的誰在前面。DM5 同一個名稱每次給的順序都不一樣，所以不能照抄：
    名稱裡有這幾個字的，多出來的字越少越前面；別名看不出多像，才照網站的順序。
    """
    title = fold(hit.title)
    if level == 4:
        return (place,)
    if level < 4:
        return len(title), title
    return -SequenceMatcher(None, fold(text), title).ratio(), title


def is_searchable(text: str) -> bool:
    return bool(fold(text))


def ask_site(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    found: dict[str, SearchHit] = {}
    error: Exception | None = None
    answered = False
    for spelling in [text] if knows_both_scripts(cfg) else spellings(text):
        try:
            for hit in search_site(gw, cfg, spelling):
                found.setdefault(hit.url, hit)
            answered = True
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001  另一種寫法可能還問得到
            error = exc
            gw.log(tr("搜尋「{text}」失敗: {reason}", text=spelling, reason=exc))
            if gw.gate and gw.gate.hold_left():
                break                           # 網站在喊忙，不要換個寫法再問一次
    if not answered and error is not None:
        raise error
    return list(found.values())


@dataclass
class Found:
    """排好順序的一筆結果。"""
    hit: SearchHit
    site: SiteConfig
    level: int


def rank(text: str, hits: dict[str, list[SearchHit]], sites: dict[str, SiteConfig]) -> list[Found]:
    """最像的在前。順序只看名稱和網站，同一個搜尋不管做幾次、打簡體或繁體，都一樣。"""
    rows = []
    for key, found in hits.items():
        for place, hit in enumerate(found):
            level = alikeness(text, hit)
            rows.append(((level, _order(text, level, hit, place), list(sites).index(key), hit.url), Found(hit, sites[key], level)))
    return [f for _rank, f in sorted(rows, key=lambda r: r[0])]


class _Bridge(QObject):
    done = Signal(int, str, object, str)        # 第幾次搜尋, 站台代號, 結果（失敗時為 None）, 失敗原因


class _Job(QRunnable):
    def __init__(self, bridge: _Bridge, ticket: int, cfg: SiteConfig, text: str, gw: HttpGateway, cancel: threading.Event, telling: threading.Lock):
        super().__init__()
        self.bridge, self.ticket, self.cfg, self.text, self.gw = bridge, ticket, cfg, text, gw
        self.cancel, self.telling = cancel, telling

    def run(self) -> None:
        hits, reason = None, ""
        try:
            if self.gw.gate:
                self.gw.gate.refuse_if_busy()
            hits = ask_site(self.gw, self.cfg, self.text)
        except Cancelled:
            return
        except Exception as exc:  # noqa: BLE001
            reason = str(exc)[:200] or type(exc).__name__
        finally:
            self.gw.close()
        with self.telling:                      # 視窗關閉時 bridge 會被銷毀，剛好在這時候回報會閃退；stop() 之後就不再碰它
            if not self.cancel.is_set():
                self.bridge.done.emit(self.ticket, self.cfg.key, hits, reason)


class Searcher(QObject):
    """主執行緒用。start() 之後，每個網站回答時發一次 changed；再按一次 start() 會丟掉上一次的。"""
    changed = Signal()

    def __init__(self, policy: HttpPolicy, gate_of, logger=None, parent=None):
        super().__init__(parent)
        self.policy, self.gate_of, self.log = replace(policy, timeout=15.0, max_retry=2), gate_of, logger
        self.text = ""
        self.sites: dict[str, SiteConfig] = {}          # 這次問了哪些網站
        self.waiting: set[str] = set()                  # 還沒回答的
        self.errors: dict[str, str] = {}
        self._hits: dict[str, list[SearchHit]] = {}
        self._ticket = 0
        self._cancel, self._telling = threading.Event(), threading.Lock()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._on_done, Qt.QueuedConnection)

    def start(self, text: str, sites: list[SiteConfig]) -> None:
        self.stop()
        self.text = " ".join(text.split())
        self.sites = {c.key: c for c in sites if can_search(c)}
        self.waiting, self.errors, self._hits = set(self.sites), {}, {}
        self._cancel = threading.Event()
        for cfg in self.sites.values():
            gw = HttpGateway(self.policy, logger=self.log, cancel=self._cancel, gate=self.gate_of(cfg.key))
            self.pool.start(_Job(self._bridge, self._ticket, cfg, self.text, gw, self._cancel, self._telling))
        self.changed.emit()

    def stop(self) -> None:
        """不要這次的結果了；已經送出去的請求回來也不理它。"""
        self._ticket += 1
        with self._telling:
            self._cancel.set()
        self.waiting = set()

    def _on_done(self, ticket: int, key: str, hits, reason: str) -> None:
        if ticket != self._ticket:
            return
        self.waiting.discard(key)
        if hits is None:
            self.errors[key] = reason
        else:
            self._hits[key] = hits
        self.changed.emit()

    def results(self) -> list[Found]:
        return rank(self.text, self._hits, self.sites)
