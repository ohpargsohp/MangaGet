"""
site_match.py — 幫不知道是哪個網站的漫畫找網站（別的工具抓的）

同名不一定是同一部，話數也可能差很多，所以找到同名的之後，還要拿硬碟上的每一話去對照。
九成以上對得上就不再問別的網站；都不到的話，留對上最多的那個，由使用者決定。
這裡只看不寫，要等使用者按了確定才會記下來。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Signal

from .by_name import SiteAsker, same_title
from .chapter_store import chapter_folders
from .chapters import match
from .hanzi import fold
from .parser_engine import Chapter, parse_chapter_list
from .updates import _key

SURE = 0.9                  # 對得上幾成才算「就是這部」


@dataclass
class Match:
    rid: str                                    # 書架代號
    title: str
    folders: list[Path] = field(default_factory=list)       # 硬碟上的每一話
    cfg: object = None                          # 找到的網站；None 是沒找到
    url: str = ""
    chapters: list[Chapter] = field(default_factory=list)
    pairs: list[tuple[Path, Chapter]] = field(default_factory=list)     # 對得上的
    answered: bool = True                       # 有網站沒回應的話，下次再找可能就有

    @property
    def sure(self) -> bool:
        return bool(self.folders) and len(self.pairs) >= SURE * len(self.folders)


class SiteMatcher(SiteAsker):
    """todo 是 [(書架代號, 名稱, 資料夾)]；taken 是書架上已經有的漫畫主頁，不要配給另一部。"""
    progress = Signal(int, int, str)            # 第幾部, 共幾部, 名稱
    found = Signal(object)                      # Match

    def __init__(self, todo: list[tuple[str, str, Path]], taken, *args, **kw):
        super().__init__(*args, **kw)
        self.todo, self.taken = list(todo), {_key(u) for u in taken}

    def work(self) -> None:
        for i, (rid, title, folder) in enumerate(self.todo, 1):
            if self.cancel.is_set():
                return
            self.progress.emit(i, len(self.todo), title)
            best = self._look(rid, title, chapter_folders(folder))
            if best.url:
                self.taken.add(_key(best.url))
            self.found.emit(best)
            if i < len(self.todo) and self.cancel.wait(self.pause):
                return

    def _look(self, rid: str, title: str, folders: list[Path]) -> Match:
        best = Match(rid, title, folders)
        if len(fold(title)) < 2:
            return best
        for cfg in self.sites:
            hits, ok = self.ask(cfg, lambda gw, c=cfg: same_title(gw, c, title))
            best.answered = best.answered and ok
            for hit in hits or []:
                if _key(hit.url) in self.taken:
                    continue
                chapters, ok = self.ask(cfg, lambda gw, c=cfg, u=hit.url: parse_chapter_list(gw, c, u).chapters)
                best.answered = best.answered and ok
                if not chapters:
                    continue
                pairs = [(folders[i], chapters[j]) for i, j in match([f.name for f in folders], [c.title for c in chapters], title).items()]
                if best.cfg is None or len(pairs) > len(best.pairs):
                    best.cfg, best.url, best.chapters, best.pairs = cfg, hit.url, chapters, pairs
                if best.sure or not folders:
                    return best
        return best
