"""
engine/cbz_work.py — CBZ 管理的引擎部分：看每部轉到哪了、排工作、自動轉。轉檔本身在 core/cbz.py
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal

from core.cbz import CbzBook, Files, Job, Maker, Move, Source, look_all, place
from core.shelf import record_id

RESUME_DELAY = 4000         # 打開程式後隔幾毫秒才接著轉，畫面先出來


@dataclass
class Comic:
    """表格的一列。sources 是 None 表示還在數；gone 是資料夾找不到。"""
    rec: dict
    folder: Path
    key: str
    sources: list[Source] | None = None
    gone: bool = False
    states: dict[str, str] = field(default_factory=dict)        # 話 → 狀態

    def count(self, *states: str) -> int:
        return sum(s in states for s in self.states.values())

    def todo(self) -> list[Source]:
        return [s for s in self.sources or () if self.states.get(s.name) in ("new", "redo")]


class _Bridge(QObject):
    found = Signal(object)


class _Look(QRunnable):
    """數每部有哪些話、轉到哪了。"""

    def __init__(self, bridge: _Bridge, book: CbzBook, folders: dict[str, Path], number: int):
        super().__init__()
        self.bridge, self.book, self.folders, self.number = bridge, book, folders, number

    def run(self) -> None:
        files, out = Files(), {}
        for key, folder in self.folders.items():
            sources = look_all(folder)
            out[key] = (sources, {s.name: self.book.state(key, s, files) for s in sources or ()})
        try:
            self.bridge.found.emit((self.number, out))
        except RuntimeError:        # 視窗已關閉
            pass


class CbzWork:
    """引擎的一部分，只是分檔寫。"""

    def _cbz_show(self) -> None:
        """數字有變。視窗會蓋掉。"""

    def _setup_cbz(self) -> None:
        self.cbz = CbzBook(self.base_dir / "cbz.json", logger=self._log)
        self.maker = Maker(self.cbz, self._cbz_root(), logger=self._log)
        self.maker.changed.connect(self._cbz_changed, Qt.QueuedConnection)
        self.maker.said.connect(self._cbz_said, Qt.QueuedConnection)
        self.maker.idle.connect(self._cbz_idle, Qt.QueuedConnection)
        self._cbz_comics: dict[str, Comic] = {}
        self._cbz_busy: dict[str, int] = {}
        self._cbz_pool = QThreadPool(self)
        self._cbz_pool.setMaxThreadCount(1)
        self._cbz_bridge = _Bridge(self)
        self._cbz_bridge.found.connect(self._cbz_found, Qt.QueuedConnection)
        self._cbz_number = 0                    # 第幾次數；只有全部重數的那次才可以蓋掉其他的
        self._cbz_after: list = []              # 數完之後要做的事
        self._cbz_dirty: set[str] = set()       # 剛轉完一話，等一下重算這幾部
        self._cbz_timer = QTimer(self, singleShot=True, interval=400)
        self._cbz_timer.timeout.connect(self._cbz_recount)

    def _cbz_root(self) -> Path | None:
        root = self._settings.get("cbz_root")
        return Path(root) if root else None

    def _cbz_auto_on(self, c: Comic) -> bool:
        on = self.cbz.auto(c.key)
        return on if on is not None else self._bookmarked(c.rec.get("url", ""))

    def _cbz_look(self, then=None) -> None:
        """重新數整個書架。先畫手上有的，數好再更新。then 是數完要做的事。"""
        if then:
            self._cbz_after.append(then)
        old, comics = self._cbz_comics, {}
        for rec in self.shelf.all():
            folder = self._folder_of(rec)
            c = Comic(rec, folder, place(folder))
            if c.key in old:
                c.sources, c.states, c.gone = old[c.key].sources, old[c.key].states, old[c.key].gone
            comics[c.key] = c
        self._cbz_comics = comics
        self._cbz_number += 1
        self._cbz_pool.start(_Look(self._cbz_bridge, self.cbz, {k: c.folder for k, c in comics.items()}, self._cbz_number))
        self._cbz_show()

    def _cbz_recount(self) -> None:
        """只重數剛才有變動的那幾部。"""
        keys, self._cbz_dirty = self._cbz_dirty & self._cbz_comics.keys(), set()
        if keys:
            self._cbz_pool.start(_Look(self._cbz_bridge, self.cbz, {k: self._cbz_comics[k].folder for k in keys}, 0))
        self._cbz_show()

    def _cbz_found(self, result) -> None:
        number, found = result
        for key, (sources, states) in found.items():
            if c := self._cbz_comics.get(key):
                c.sources, c.states, c.gone = sources, states, sources is None
        self._cbz_show()
        if number and number == self._cbz_number:
            after, self._cbz_after = self._cbz_after, []
            for then in after:
                then()

    def _cbz_job(self, c: Comic, folder: Path, **more) -> Job:
        return Job(c.key, c.rec["title"], folder, web=c.rec.get("url", ""), summary=self.intros.text(record_id(c.rec)), **more)

    def _cbz_add(self, jobs: list) -> None:
        if jobs:
            self.maker.root = self._cbz_root()
            self.maker.add(jobs)
        self._cbz_show()

    def _cbz_stop(self) -> None:
        moves = any(isinstance(j, Move) for j in self.maker.stop())
        self.cbz.pending = self.maker.later         # 使用者叫停的，下次打開不要自己又開始
        self.cbz.save()
        if moves:
            self._tell("已經停止。還沒搬的留在原本的位置，想接著搬就按「變更」，再選一次同一個資料夾")
        else:
            self._tell("已經停止轉檔。轉好的都留著，下次從沒轉的接著做")
        self._cbz_show()

    def _cbz_put_auto(self, on: bool) -> None:
        """只改設定，不問以前的要不要轉。"""
        self._settings["cbz_auto"] = on
        if on:
            self._settings["cbz_since"] = time.time()
        self._save_settings()
        self._cbz_show()

    def _cbz_auto_todo(self, since: float) -> list[tuple[Comic, Source]]:
        """有打開自動轉的漫畫裡，確認齊全、還沒轉，而且在 since 之後抓齊的。"""
        return [(c, s) for c in self._cbz_comics.values() if not c.gone and self._cbz_auto_on(c)
                for s in c.todo() if s.sure and s.since >= max(since, self.cbz.since(c.key))]

    def _cbz_chapter_ready(self, folder: str) -> None:
        """下載那邊剛抓齊一話。"""
        folder = Path(folder)
        key = place(folder.parent)
        self._cbz_dirty.add(key)
        self._cbz_timer.start()
        if not self._settings.get("cbz_auto") or self._cbz_root() is None:
            return
        rec = self.shelf.by_folder(folder.parent)
        if rec is None:
            return
        c = Comic(rec, folder.parent, key)
        if self._cbz_auto_on(c):
            self._cbz_add([self._cbz_job(c, folder, auto=0.0)])

    def _cbz_changed(self, key: str) -> None:
        self._cbz_dirty.add(key)
        if not self._cbz_timer.isActive():
            self._cbz_timer.start()

    def _cbz_said(self, text: str, args: dict) -> None:
        self._tell(text, **args)

    def _cbz_idle(self) -> None:
        if (self.maker.made or self.maker.moved) and not self.maker.cancel.is_set():
            if self.maker.moved:
                self._tell("搬好了 {n} 話", n=self.maker.moved)
            elif self.maker.failed:
                self._tell("CBZ 好了 {n} 話，{bad} 話沒有轉成，原因在下載任務頁的日誌裡", n=self.maker.made, bad=self.maker.failed)
            else:
                self._tell("CBZ 好了 {n} 話", n=self.maker.made)
        self._cbz_recount()

    def _cbz_resume(self) -> None:
        """打開程式時：上次還沒做完的接著做；自動轉打開的話，補上關掉前來不及轉的。"""
        if self._cbz_root() is None or not (self.maker.later or self._settings.get("cbz_auto")):
            return

        def go() -> None:
            jobs = []
            left, self.maker.later = self.maker.later, []       # 到這裡才算接手；在這之前關掉，清單還在
            for item in left:
                if not (isinstance(item, list) and len(item) == 3):
                    continue
                key, name, how = item
                if how == "move":
                    if file := self.cbz.file(key, name):
                        jobs.append(Move(key, name, file))
                elif c := self._cbz_comics.get(key):
                    jobs.append(self._cbz_job(c, c.folder / str(name), force=bool(how)))
            if self._settings.get("cbz_auto"):
                jobs += [self._cbz_job(c, s.folder) for c, s in self._cbz_auto_todo(self._settings.get("cbz_since", 0))]
            self._cbz_add(jobs)
        QTimer.singleShot(RESUME_DELAY, lambda: None if self._closing else self._cbz_look(go))

    def _cbz_close(self) -> None:
        rest = self.maker.stop(wait=3)
        self.maker.note(rest)
        self.cbz.save()
        self._cbz_pool.waitForDone(1500)
