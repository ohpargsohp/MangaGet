"""
verify.py — 核對：硬碟上「待核對」的話，拿頁數去跟網站比，不重新下載

2026-12 用作者書架上的 24 話試過：DM5 全部對得上，Mangabz 對上大半，8comic 只有少數對得上，
多半是硬碟上的反而多幾頁（別的版本、多了廣告頁）。所以規則要嚴：
  ok     第 1 頁到最後一頁都在、張數也跟網站一模一樣，才蓋上完成標記
  short  網站有、硬碟沒有（或只有半張）：可能真的缺頁，列給使用者決定要不要重抓
  more   一頁都沒少，但硬碟比網站多：多半是另一個版本，由使用者決定要不要當成齊全
  lost   網站的清單上找不到這一話，沒辦法比
  same   整話都是同一張圖（或超過一半），頁數再對也沒用；不用問網站，要不要重抓由使用者決定
圖一律不動。一個網站一條執行緒，跟下載走同一個閘門。
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Signal

from .by_name import SITE_GIVE_UP, SiteAsker
from .chapter_store import MARKER, FolderIndex, chapter_folders, local_images, mark_complete, missing_pages, read_marker, repeated, scan
from .chapters import match
from .parser_engine import Chapter, NeedsAge, get_chapter_downloader, parse_chapter_list, resolve_images_with_meta

PAUSE = 1.0                 # 兩話之間休息幾秒：只讀一頁網頁，不抓圖，比下載輕很多
KEEP = 30 * 86400           # 對不上的記多久，這段時間圖沒有變就不再問


def judge(whole: set[int], cut: set[int], site: int) -> str:
    if site <= 0:
        return "lost"
    if missing_pages(whole, site):
        return "short"
    return "ok" if not cut and len(whole) == site else "more"


@dataclass
class Finding:
    """一話的結果。chapter 是網站上的這一話，要重抓時用。"""
    rid: str
    folder: Path
    verdict: str
    have: int = 0
    site: int = 0
    chapter: Chapter | None = None
    same: int = 0               # 有幾頁是同一張圖


@dataclass(frozen=True)
class Todo:
    rid: str
    title: str
    url: str
    folder: Path


class VerifyBook:
    """cache/verify.json：對不上的 {話的資料夾: [結果, 硬碟幾張, 網站幾張, 時間]}。對得上的已經有完成標記，不用記。"""

    def __init__(self, path: Path):
        self.path, self._lock = Path(path), threading.Lock()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        now = time.time()
        self._all = {k: v for k, v in data.items() if isinstance(v, list) and len(v) == 4 and isinstance(v[3], (int, float))
                     and 0 <= now - v[3] < KEEP} if isinstance(data, dict) else {}

    def get(self, folder: Path, have: int) -> tuple[str, int] | None:
        with self._lock:
            v = self._all.get(str(folder))
        return (v[0], v[2]) if v and v[1] == have else None

    def put(self, folder: Path, verdict: str, have: int, site: int) -> None:
        with self._lock:
            if verdict == "ok":
                self._all.pop(str(folder), None)
            else:
                self._all[str(folder)] = [verdict, have, site, time.time()]

    def save(self) -> None:
        with self._lock:
            data = dict(self._all)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")    # 只是快取，壞了重問就好
        except OSError:
            pass


def confirm(folder: Path, images: int, url: str) -> None:
    """
    蓋上完成標記。標記的時間要跟圖一樣舊：CBZ 的自動轉看這個時間分「以前的」和「新抓的」，
    不然核對完，幾千話舊的會全部自己轉起來。
    """
    newest = max((e.stat().st_mtime for e in os.scandir(folder) if e.is_file()), default=time.time())
    mark_complete(folder, images, url)
    os.utime(folder / MARKER, (newest, newest))


def unsure(comic: Path) -> list[Path]:
    """這部漫畫有哪幾話還沒確認過。一張圖都沒有的不算。"""
    return [d for d in chapter_folders(comic) if read_marker(d) is None and local_images(d)]


class Verifier(SiteAsker):
    """核對同一個網站上的一批漫畫。"""
    planned = Signal(int)                   # 又找到幾話要核對
    found = Signal(object)                  # Finding

    def __init__(self, cfg, todo: list[Todo], book: VerifyBook, *args, again: bool = False, **kw):
        super().__init__([cfg], *args, **kw)
        self.cfg, self.todo, self.book, self.again = cfg, list(todo), book, again
        self.pause = kw.get("pause") if kw.get("pause") is not None else PAUSE

    @property
    def dead(self) -> bool:
        return self._fails.get(self.cfg.key, 0) >= SITE_GIVE_UP

    def work(self) -> None:
        if get_chapter_downloader(self.cfg) is not None:
            return                          # 整話交給外掛自己下載的，問不到頁數
        plan = [(t, folders) for t in self.todo if (folders := unsure(t.folder))]
        self.planned.emit(sum(len(f) for _t, f in plan))
        for t, folders in plan:
            if self.cancel.is_set() or self.dead:
                break
            chapters, ok = self.ask(self.cfg, lambda gw, u=t.url: parse_chapter_list(gw, self.cfg, u).chapters)
            if ok:
                try:
                    self._comic(t, folders, chapters)
                except NeedsAge as exc:         # 這部要先確認年齡，問哪一話都一樣，換下一部
                    if self.log:
                        self.log(f"{t.folder.name}: {exc}")
                self.book.save()

    def _comic(self, t: Todo, folders: list[Path], chapters: list[Chapter]) -> None:
        index = FolderIndex(t.folder)
        # 先看標記裡記過的網址，最準；再看話名。已經確認過的也要一起對，免得它們的話被別的資料夾認走
        pairs = {f: c for c in chapters if (f := index.find(c.url)) is not None}
        left = [f for f in chapter_folders(t.folder) if f not in pairs]
        used = {c.url for c in pairs.values()}
        spare = [c for c in chapters if c.url not in used]
        pairs |= {left[i]: spare[j] for i, j in match([f.name for f in left], [c.title for c in spare], t.title).items()}
        for folder in folders:
            if self.cancel.is_set() or self.dead:
                return
            if not folder.is_dir():         # 核對到一半被刪掉或換掉了
                continue
            chapter = pairs.get(folder)
            whole, cut = scan(folder)
            if chapter is None:
                self.found.emit(Finding(t.rid, folder, "lost", len(whole | cut)))
                continue
            if same := repeated(folder):
                self.found.emit(Finding(t.rid, folder, "same", len(whole | cut), chapter=chapter, same=same))
                continue
            known = None if self.again else self.book.get(folder, len(whole))
            if known:
                self.found.emit(Finding(t.rid, folder, known[0], len(whole), known[1], chapter))
                continue
            images, ok = self.ask(self.cfg, lambda gw, u=chapter.url, h=whole: resolve_images_with_meta(gw, self.cfg, u, h))
            if not ok:
                continue
            site = images.expected or len(images)
            verdict = judge(whole, cut, site)
            if verdict == "ok":
                try:
                    confirm(folder, site, chapter.url)
                except OSError:             # 唯讀、被佔住：下次再說
                    continue
            self.book.put(folder, verdict, len(whole), site)
            self.found.emit(Finding(t.rid, folder, verdict, len(whole), site, chapter))
            if self.cancel.wait(self.pause):
                return
