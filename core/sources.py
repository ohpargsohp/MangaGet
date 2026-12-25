"""
sources.py — 一部漫畫該用哪個網站

像排程器一樣分兩步：
  先淘汰   名稱不一樣的、跟硬碟上的話對不齊的（九成以上才算同一部）
  再挑選   先看有沒有最新話，再照使用者排的網站順序

整部一起決定，不會一話用這個網站、下一話用那個：有的是簡體、有的是繁體，頁數和裁切也不一樣。
SourceScanner 在背景問一個網站；只看不寫，要等使用者按了確定才會改。
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from PySide6.QtCore import Signal

from . import safe_json
from .by_name import SITE_GIVE_UP, SiteAsker, same_title
from .chapter_store import FolderIndex, chapter_folders, count_saved, link, read_marker
from .chapters import match, site_newest
from .hanzi import fold
from .lanes import Lanes
from .parser_engine import Chapter, can_search, parse_chapter_list

SURE = 0.9                  # 硬碟上的話對得上幾成，才算「就是這部」
LAG_OK = 1                  # 只差一話不算落後：各網站上架時間差幾天很正常，不值得為了一話換網站
KEEP = 86400                # 掃過的結果留多久（秒），這段時間內再掃不用重問


@dataclass
class Offer:
    """一個網站上的這部漫畫。"""
    cfg: object
    url: str
    chapters: list[Chapter]
    pairs: list[tuple[Path, Chapter]] = field(default_factory=list)     # 跟硬碟上對得上的
    have: int = 0                       # 硬碟上有幾話；-1 是有圖但沒有分話，沒辦法對照

    @cached_property
    def latest(self) -> int:
        """最新到第幾話（不看小數：有的網站把一話拆成好幾段），看不出來是 -1。總共幾話不準，拆段的會虛胖。"""
        return int(site_newest([c.title for c in self.chapters]))

    @property
    def sure(self) -> bool:
        return self.have == 0 or (self.have > 0 and len(self.pairs) >= SURE * self.have)


def behind(offer: Offer, offers: list[Offer]) -> int:
    """比其他對得上的網站少幾話；差一話以內回 0。"""
    gap = max((o.latest for o in offers if o.sure), default=-1) - offer.latest
    return gap if gap > LAG_OK else 0


def choose(offers: list[Offer]) -> tuple[Offer | None, Offer | None]:
    """
    offers 照使用者排的順序。回傳（該用的, 排在它前面卻因為話比較舊而沒選的）。
    都對不齊就回 (None, None)，讓使用者自己決定。
    """
    good = [o for o in offers if o.sure]
    best = next((o for o in good if not behind(o, good)), None)
    return best, good[0] if best is not None and good[0] is not best else None


def compare(cfg, url: str, chapters: list[Chapter], title: str, folder: Path) -> Offer:
    """拿硬碟上的每一話去對照。"""
    folders = chapter_folders(folder)
    have = len(folders) or (-1 if count_saved(folder)[1] else 0)
    found = match([f.name for f in folders], [c.title for c in chapters], title)
    return Offer(cfg, url, chapters, [(folders[i], chapters[j]) for i, j in found.items()], have)


class SourceBook:
    """cache/sources.json：掃過的結果 {資料夾|網站: {"url", "chapters", "time"}}，一天內不用再問網站。url 空的是沒找到。"""

    def __init__(self, path: Path, logger=None):
        self.path, self.log = Path(path), logger or (lambda m: None)
        self._lock = threading.Lock()           # 好幾個網站同時掃，都會寫進來
        now = time.time()
        self._all = {k: v for k, v in safe_json.load(self.path, dict, self.log).items()
                     if isinstance(v, dict) and 0 <= now - v.get("time", 0) < KEEP}

    def save(self) -> None:
        with self._lock:
            data = dict(self._all)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")   # 只是快取，壞了重問就好
        except OSError:
            pass

    def get(self, folder, key: str) -> tuple[str, list[Chapter]] | None:
        with self._lock:
            hit = self._all.get(f"{folder}|{key}")
        return (hit["url"], [Chapter(t, u) for t, u in hit["chapters"]]) if hit else None

    def put(self, folder, key: str, url: str, chapters: list[Chapter]) -> None:
        entry = {"url": url, "chapters": [[c.title, c.url] for c in chapters], "time": time.time()}
        with self._lock:
            self._all[f"{folder}|{key}"] = entry

    def forget(self) -> None:
        with self._lock:
            self._all.clear()


@dataclass(frozen=True)
class Wanted:
    """要找來源的一部漫畫。url 是它現在在這個網站的主頁（不在這個網站就空的），有的話不必再用名稱找。"""
    rid: str
    title: str
    folder: Path
    url: str = ""


class SourceScanner(SiteAsker):
    """拿一批漫畫去問一個網站。不同網站各開一個，會一起跑，互不拖累。"""
    offered = Signal(str, str, object, bool)        # 書架代號, 站台代號, Offer（沒找到是 None）, 網站有沒有好好回答

    def __init__(self, cfg, todo: list[Wanted], book: SourceBook, *args, count: int = 1, **kw):
        super().__init__([cfg], *args, **kw)
        self.cfg, self.todo, self.book, self.count = cfg, list(todo), book, count

    def work(self) -> None:
        def one(w: Wanted) -> bool:
            known = self.book.get(w.folder, self.cfg.key)
            offer, ok = (compare(self.cfg, *known, w.title, w.folder) if known[0] else None, True) if known else self._look(w)
            if ok and not known:
                self.book.put(w.folder, self.cfg.key, offer.url if offer else "", offer.chapters if offer else [])
            self.offered.emit(w.rid, self.cfg.key, offer, ok)
            dead = self._fails.get(self.cfg.key, 0) >= SITE_GIVE_UP     # 網站沒在回應，後面的都不會真的去問
            return not known and not dead
        Lanes(self.todo, self.count, self.pause, self.cancel, self.gate_of(self.cfg.key)).run(one)

    def _look(self, w: Wanted) -> tuple[Offer | None, bool]:
        if w.url:
            urls = [w.url]
        elif len(fold(w.title)) < 2 or not can_search(self.cfg):
            return None, True
        else:
            hits, ok = self.ask(self.cfg, lambda gw: same_title(gw, self.cfg, w.title))
            if not ok:
                return None, False
            urls = [h.url for h in hits]
        best, answered = None, True
        for url in urls:                            # 同名的可能不只一部，挑跟硬碟對得最齊的
            chapters, ok = self.ask(self.cfg, lambda gw, u=url: parse_chapter_list(gw, self.cfg, u).chapters)
            answered = answered and ok
            if not chapters:
                continue
            offer = compare(self.cfg, url, chapters, w.title, w.folder)
            if best is None or len(offer.pairs) > len(best.pairs):
                best = offer
            if best.sure:
                break
        return best, answered or best is not None


def split_move(chapters: list[Chapter], out_dir: Path, title: str, offer: Offer,
               odd: set[str] = frozenset()) -> tuple[list[Chapter], list[Chapter]]:
    """
    排隊中的話改到另一個網站抓。回傳（新網站的話, 新網站沒有、要留在原本網站抓的話）。
    已經抓好的不再列進去；抓到一半的在標記裡記下新網址，才會接在同一個資料夾，不會多出一份。在背景執行緒跑。
    odd 是原本的網站打錯號碼的話（網址），多半抓不到圖，不留下來卡在清單上。
    """
    index = FolderIndex(out_dir)
    found = match([c.title for c in chapters], [c.title for c in offer.chapters], title)
    moved, left = [], []
    for i, mine in enumerate(chapters):
        folder = index.find(mine.url)
        theirs = offer.chapters[found[i]] if i in found and not mine.redo else None    # redo：使用者指定要這個網站的版本
        if folder is not None and theirs is not None:
            try:
                link(folder, theirs.url)
            except OSError:
                pass
        if folder is not None and read_marker(folder) and not mine.redo:
            continue
        if theirs is not None:
            moved.append(theirs)
        elif mine.url not in odd or mine.redo:
            left.append(mine)
    return moved, left

