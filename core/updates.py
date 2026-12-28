"""
updates.py — 書籤有沒有新的一話

UpdateBook    記住每部漫畫「看過哪些話」，算出哪幾話是新的（只在主執行緒用）
UpdateChecker 背景執行緒，一部一部去讀章節清單，把結果用 signal 交回主執行緒

判斷方式：網址和話名都沒看過，才算新的。網站重傳舊的一話（網址變、話名沒變）
或改話名（話名變、網址沒變）都不會誤報。「看過」只會增加不會減少，
網站偶爾只回一半清單時，下次才不會把舊的話全部當成新的。

一下子多得不對勁的（見 sudden.py）另外放在 held，不算新話，所以按鈕、AI、排程都不會自己去抓，
等使用者看過再決定。網站自己改回來的話，下次檢查就會消失。
"""

from __future__ import annotations

import copy
import threading
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QThread, Signal

from . import net, safe_json, sudden
from .chapters import newest_number, site_newest
from .http_gateway import Cancelled, HttpGateway, HttpPolicy
from .i18n import tr
from .lanes import Lanes
from .parser_engine import Chapter, parse_chapter_list, typo_urls

CHECK_EVERY = 6 * 3600        # 自動檢查的間隔（秒）
SITE_PAUSE = 1.0              # 沒有另外設定時，同一個網站兩部之間隔幾秒
SITE_GIVE_UP = 3              # 同一個網站連續失敗幾次，這一輪就不再問
NET_WAIT = 600                # 檢查到一半網路斷了，最多等幾秒；還沒回來就留給下一輪


def _key(url: str) -> str:
    """只留路徑與參數，網域或 http/https 換了仍算同一話。"""
    u = urlsplit(url)
    return u.path.rstrip("/") + (f"?{u.query}" if u.query else "")


class UpdateBook:
    """updates.json：{漫畫網址: {"urls": 看過的網址, "titles": 看過的話名, "new": 新的話,
    "held": 先留著問的, "why": 為什麼要問, "checked": 時間, "good": 上次成功的時間, "error": 原因}}"""

    def __init__(self, path: Path, logger=None):
        self.path, self.log = Path(path), logger or (lambda m: None)
        data = safe_json.load(self.path, dict, self.log)
        self._books: dict[str, dict] = {k: v for k, v in data.items() if isinstance(v, dict)}

    def save(self) -> None:
        try:
            safe_json.save(self.path, self._books)
        except Exception as exc:  # noqa: BLE001
            self.log(tr("[警告] 寫入 {file} 失敗: {reason}", file=self.path.name, reason=exc))

    def new(self, url: str) -> list[Chapter]:
        return [Chapter(t, u) for t, u in self._books.get(url, {}).get("new", [])]

    def held(self, url: str) -> list[Chapter]:
        """多得不對勁、還沒問過使用者的。"""
        return [Chapter(t, u) for t, u in self._books.get(url, {}).get("held", [])]

    def why(self, url: str) -> str:
        """為什麼先留著，給人看的（目前的語言）。"""
        return tr("；").join(tr(text, **args) for text, args in self._books.get(url, {}).get("why", []))

    def accept(self, url: str) -> None:
        """使用者說真的是新的：跟其他新話一樣處理。"""
        if book := self._books.get(url):
            book.update(new=book.get("new", []) + book.get("held", []), held=[], why=[])

    def dismiss(self, url: str) -> None:
        """使用者說不是新的：當成看過，以後不再提。"""
        if book := self._books.get(url):
            self._remember(book, self.held(url))
            book.update(held=[], why=[])

    def error(self, url: str) -> str:
        return self._books.get(url, {}).get("error", "")

    def checked(self, url: str) -> float:
        return self._books.get(url, {}).get("checked", 0)

    def due(self, url: str) -> bool:
        """該自動檢查了嗎？電腦時間往回調過（上次檢查在未來）也算該檢查。"""
        return not 0 <= time.time() - self.checked(url) < CHECK_EVERY

    def record(self, url: str, chapters: list[Chapter], trust: bool = False) -> list[Chapter]:
        """
        記下一次檢查結果，回傳新的話。第一次檢查沒有比較對象，只先記住目前有哪些話。
        trust：使用者自己換的網站，多很多話是正常的，不用懷疑。
        """
        book = self._books.setdefault(url, {})
        if "urls" not in book:
            self._remember(book, chapters)
        urls, titles = set(book["urls"]), set(book["titles"])
        odd = typo_urls(chapters)               # 網站打錯號碼的多半沒有圖，不要當成新的一話
        fresh = [c for c in chapters if _key(c.url) not in urls and c.title not in titles and c.url not in odd]
        now, waiting = time.time(), {_key(u) for _t, u in book.get("held", [])}
        known = book.get("new", [])
        arrived = [c for c in fresh if _key(c.url) not in waiting | {_key(u) for _t, u in known}]      # 這次才冒出來的
        odd, why = sudden.judge(book["titles"] + [t for t, _u in known], arrived,
                                (now - book.get("good", book.get("checked", now))) / 86400) if arrived and not trust else ([], [])
        stop = waiting | {_key(c.url) for c in odd}
        held = [c for c in fresh if _key(c.url) in stop]
        fresh = [c for c in fresh if _key(c.url) not in stop]
        book.update(new=[[c.title, c.url] for c in fresh], held=[[c.title, c.url] for c in held],
                    why=[list(w) for w in why] or (book.get("why", []) if held else []), checked=now, good=now, error="", fails=0)
        return fresh

    def fail(self, url: str, reason: str) -> None:
        """檢查失敗：保留原本知道的新話，只記下原因。"""
        book = self._books.setdefault(url, {})
        book.update(checked=time.time(), error=reason, fails=book.get("fails", 0) + 1)

    def fails(self, url: str) -> int:
        """連續幾次檢查都失敗。"""
        return self._books.get(url, {}).get("fails", 0) if self.error(url) else 0

    def seen(self, url: str, chapters: list[Chapter]) -> None:
        """使用者打開了這部漫畫，目前列出的話都算看過。"""
        book = self._books.setdefault(url, {})
        self._remember(book, chapters)
        now = time.time()
        book.update(new=[], held=[], why=[], checked=now, good=now, error="", fails=0)

    def took(self, url: str, chapters: list[Chapter]) -> None:
        """這幾話已經排進下載了，不用再提醒。其他新的話照樣留著。"""
        if book := self._books.get(url):
            keys = {_key(c.url) for c in chapters}
            for field in ("new", "held"):
                book[field] = [n for n in book.get(field, []) if _key(n[1]) not in keys]
            self._remember(book, chapters)

    def forget(self, url: str) -> dict | None:
        """不再記得這部漫畫。回傳原本的內容，復原時交給 put_back()。"""
        return self._books.pop(url, None)

    def fill(self, books: dict[str, dict]) -> list[str]:
        """補上現在沒有的（還原備份）。回傳補了哪幾部。"""
        added = [u for u in books if u not in self._books]
        self._books.update({u: books[u] for u in added})
        return added

    def snapshot(self, url: str) -> dict | None:
        return copy.deepcopy(self._books.get(url))

    def put_back(self, url: str, book: dict | None) -> None:
        if book:
            self._books[url] = book

    def move(self, old: str, new: str, chapters: list[Chapter]) -> dict | None:
        """
        換網站追：chapters 是新網站現在的章節。舊網站看過的話不要全部又變成「新的」，
        只有號碼比看過的還大的才算新。回傳舊的內容，復原用。
        """
        before = self.forget(old)
        self.follow(new, chapters, (before or {}).get("titles", []))
        return before

    def follow(self, url: str, chapters: list[Chapter], have: list[str]) -> None:
        """開始追一部已經有一些話的漫畫：have 是已經有的話名，比最新的那一話還後面的才算新。"""
        top = site_newest([c.title for c in chapters])
        reached = newest_number(have, top)
        fresh = [c for c in chapters if reached >= 0 and reached < newest_number([c.title]) <= top]
        self.seen(url, [c for c in chapters if c not in fresh])
        self.record(url, chapters, trust=True)

    def comic_of(self, chapter_url: str) -> str:
        """這一話是哪部漫畫的（只查看過的，不連網）；不知道回空字串。"""
        key = _key(chapter_url)
        return next((url for url, b in self._books.items() if key in b.get("urls", [])), "")

    @staticmethod
    def _remember(book: dict, chapters: list[Chapter]) -> None:
        for field, values in (("urls", [_key(c.url) for c in chapters]), ("titles", [c.title for c in chapters])):
            book[field] = list(dict.fromkeys(book.get(field, []) + values))


class UpdateChecker(QThread):
    """
    books 是 [(漫畫網址, SiteConfig 或 None)]，站台設定由主執行緒先查好，背景不碰 registry。
    各站同時問、互不等待；一站幾部一起、隔幾秒由 pace(站台設定) 決定，見 lanes.py。
    """
    result = Signal(str, object, str)      # 網址, 章節清單（失敗時為 None）, 失敗原因
    progress = Signal(int, int)            # 第幾部, 共幾部

    def __init__(self, books: list, policy: HttpPolicy, logger=None, pace=lambda cfg: (1, SITE_PAUSE), gate_of=None):
        """gate_of(站台代號) 回傳那個網站的 SiteGate：網站要求暫停時，檢查書籤也要跟著等。"""
        super().__init__()
        self.books = list(books)
        self.pace = pace
        self.cancel = threading.Event()
        self.policy, self.log, self.gate_of = replace(policy, timeout=15.0, max_retry=2), logger, gate_of
        self._gws: dict[tuple, HttpGateway] = {}
        self._lock, self._done = threading.Lock(), 0
        self.offline = False            # 網路斷太久，剩下的沒問

    def run(self) -> None:
        sites: dict[str, tuple] = {}
        for url, cfg in self.books:
            sites.setdefault(cfg.key if cfg else "", (cfg, []))[1].append(url)
        lost = sites.pop("", (None, []))[1]
        threads = [threading.Thread(target=self._site, args=site, daemon=True) for site in sites.values()]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for url in lost:
            if not self.cancel.is_set() and not self.offline:
                self._step()
                self.result.emit(url, None, tr("沒有對應的網站設定，或已停用"))
        for gw in self._gws.values():
            gw.close()

    def _step(self, more: int = 1) -> None:
        with self._lock:
            self._done += more
            n = self._done
        self.progress.emit(n, len(self.books))

    def _site(self, cfg, urls: list[str]) -> None:
        count, gap = self.pace(cfg)
        fails = 0

        def one(url: str) -> bool:
            nonlocal fails
            self._step()
            if fails >= SITE_GIVE_UP or self.offline:
                return False                        # 網站大概掛了，別再敲門；下一輪再試
            chapters, reason = self._ask(cfg, url)

            def own() -> bool:                      # 走自己代理的不等：只有這個網站連不上。等的時候可能改，每次都重問
                return bool(self.gate_of) and self.gate_of(cfg.key).route().own
            while chapters is None and not own() and not net.online():      # 是我們的網路斷了，不能怪網站
                self._step(0)                       # 畫面改成「網路斷了」
                if not net.wait_back(self.cancel, NET_WAIT, own):
                    self.offline = True
                    return False
                self._step(0)
                chapters, reason = self._ask(cfg, url)
            if not self.cancel.is_set():
                fails = 0 if chapters else fails + 1
                self.result.emit(url, chapters or None, reason)
            return True
        Lanes(urls, count, gap, self.cancel, self.gate_of(cfg.key) if self.gate_of else None).run(one)

    def _gw(self, key: str) -> HttpGateway:
        """requests.Session 不能跨執行緒共用，每條執行緒各自一個。"""
        mine = key, threading.get_ident()
        if mine not in self._gws:
            self._gws[mine] = HttpGateway(self.policy, logger=self.log, cancel=self.cancel,
                                          gate=self.gate_of(key) if self.gate_of else None)
        return self._gws[mine]

    def _ask(self, cfg, url: str) -> tuple[list[Chapter] | None, str]:
        """（章節, 原因）。連不上是 None；連得上、但是讀不到章節是空的。"""
        try:
            got = parse_chapter_list(self._gw(cfg.key), cfg, url)
            return got.chapters, "" if got.chapters else got.excuse()
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001  一部失敗不影響其他部
            return None, str(exc)[:200] or type(exc).__name__
