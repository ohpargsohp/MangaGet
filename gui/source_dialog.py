"""gui/source_dialog.py — 換網站：搜尋別的網站、選一部、把章節對照給使用者看過，才真的換"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from core import chapter_store
from core.chapters import match
from core.search import NOT_ALIKE, Searcher, is_searchable
from core.updates import _key
from gui import lang
from gui.parse_thread import ParseThread
from gui.search_page import short_name
from gui.shelf import CoverWall
from gui.widgets import ElidedLabel, UrlBar, button, label, put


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


class SourceDialog(QDialog):
    """
    wanted=None   整部換網站：拿硬碟上的每一話去對照
    wanted=[…]    只抓這幾話（Chapter 清單）：拿這幾話去對照
    按下確定後，picked 是 {"url", "title", "cfg", "chapters", "pairs"}；
    pairs 是 [(硬碟上的資料夾或原本的 Chapter, 新網站的 Chapter)]。
    """

    def __init__(self, win, title: str, folder: Path, skip_url: str = "", wanted: list | None = None):
        super().__init__(win)
        self.win, self.comic, self.folder, self.skip_url, self.wanted = win, title, Path(folder), skip_url, wanted
        self.picked: dict | None = None
        self._ready: dict | None = None
        self._reader: ParseThread | None = None
        self._linker: LinkThread | None = None
        self.resize(min(860, win.width() - 40), min(640, win.height() - 40))
        lang.bind(self, "setWindowTitle", "換一站抓" if wanted else "換網站追" if skip_url else "找出是哪個網站的")

        self.searcher = Searcher(win.gw.policy, win.dl.gate_of, logger=win._log, parent=self)
        self.searcher.changed.connect(self._show_results)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 8, 14)
        v.setSpacing(10)
        head = ElidedLabel("", "h2")
        put(head, "《{title}》", title=title)
        v.addWidget(head)
        go = button("搜尋", self._search, name="primary")
        go.setAutoDefault(False)
        bar = UrlBar(go)
        self.edit = bar.edit
        self.edit.setText(title)
        self.edit.returnPressed.connect(self._search)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 10, 0)
        top.addWidget(bar)
        v.addLayout(top)
        self.wall = CoverWall(win.search_covers, "", folder=False)
        self.wall.open_text = "選這部"
        self.wall.open_comic.connect(self._read)
        v.addWidget(self.wall, 1)
        self._cover_timer = QTimer(self, singleShot=True, interval=120)
        self._cover_timer.timeout.connect(self._want_covers)
        for signal in (self.wall.verticalScrollBar().valueChanged, self.wall.verticalScrollBar().rangeChanged):
            signal.connect(lambda *_: self._cover_timer.start())

        self.result = label("")
        self.result.setWordWrap(True)
        self.result.setMinimumHeight(40)
        self.result.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.ok_btn = button("換過去", self._accept, name="primary")
        self.ok_btn.setEnabled(False)
        self.ok_btn.setAutoDefault(False)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 10, 0)
        foot.setSpacing(10)
        foot.addWidget(self.result, 1)
        foot.addWidget(button("取消", self.reject))
        foot.addWidget(self.ok_btn)
        v.addLayout(foot)
        put(self.result, "點兩下封面選一部，會先對照章節給你看，還不會更動任何東西。")
        self._search()

    # ---------- 搜尋 ----------
    def _search(self) -> None:
        text = self.edit.text().strip()
        if is_searchable(text):
            self.win.search_covers.drop_waiting()
            self.searcher.start(text, [c for c in self.win.registry.all_sites() if c.enabled])

    def _show_results(self) -> None:
        s = self.searcher
        found = [f for f in s.results() if f.level < NOT_ALIKE and _key(f.hit.url) != _key(self.skip_url or "-")]
        self.wall.fill([{"title": f.hit.title, "url": f.hit.url, "cover": f.hit.cover, "info": f.hit.info,
                         "site": short_name(f.site)} for f in found],
                       lambda r: " · ".join(t for t in (r["site"], r["info"]) if t))
        self.wall.set_empty("搜尋中…" if s.waiting else "沒有找到別的網站有這部。\n換個名稱再搜一次，例如另一種譯名。")
        self._cover_timer.start()

    def _want_covers(self) -> None:
        for rec in self.wall.in_view():
            self.win.search_covers.request_image(rec["url"], rec["cover"])

    # ---------- 讀章節、對照 ----------
    def _read(self, rec: dict) -> None:
        if self._reader is not None or self._linker is not None:
            return
        self._ready = None
        self.ok_btn.setEnabled(False)
        put(self.result, "正在讀《{title}》的章節…", title=rec["title"])
        t = ParseThread(self.win.gw, self.win.registry, rec["url"], self.win.dl.gate_of)
        t.done.connect(self._compare, Qt.QueuedConnection)
        t.failed.connect(self._read_failed, Qt.QueuedConnection)
        t.finished.connect(self._read_finished, Qt.QueuedConnection)
        self._reader = t
        t.start()

    def _read_failed(self, reason: str) -> None:
        put(self.result, "讀不到這部漫畫的章節。{reason}", reason=reason[:160])

    def _read_finished(self) -> None:
        if self._reader is not None:
            self._reader.wait()
            self._reader = None

    def _compare(self, result, cfg) -> None:
        theirs = result.chapters
        names = [c.title for c in theirs]
        self._ready = {"url": self._reader.url, "title": result.comic_title, "cfg": cfg, "chapters": theirs}
        site = short_name(cfg)
        if self.wanted is not None:
            found = match([c.title for c in self.wanted], names, self.comic)
            self._ready["pairs"] = [(self.wanted[i], theirs[j]) for i, j in sorted(found.items())]
            missing = [c.title for i, c in enumerate(self.wanted) if i not in found]
            if missing:
                put(self.result, "{site} 找到 {n} 話，找不到：{names}", site=site, n=len(found),
                    names=missing[:6] + ["…"] * (len(missing) > 6))
            else:
                put(self.result, "{site} 找到 {n} 話，都對得上。抓齊了才會換掉舊的，舊的放到資源回收筒。", site=site, n=len(found))
            put(self.ok_btn, "抓這 {n} 話", n=len(found))
            self.ok_btn.setEnabled(bool(found))
            return
        folders = chapter_store.chapter_folders(self.folder)
        found = match([f.name for f in folders], names, self.comic)
        self._ready["pairs"] = [(folders[i], theirs[j]) for i, j in found.items()]
        if not folders:
            put(self.result, "{site} 有 {total} 話，最新是 {last}。硬碟上還沒有這部漫畫。", site=site, total=len(theirs), last=names[0])
        else:
            lost = [f.name for i, f in enumerate(folders) if i not in found]
            args = dict(site=site, total=len(theirs), last=names[0], have=len(folders), n=len(found))
            if lost:
                put(self.result, "{site} 有 {total} 話，最新是 {last}。硬碟上 {have} 話，{n} 話對得上，不會重抓。"
                                 "對不上的 {lost} 話會留在硬碟，但算沒抓過：{names}",
                    lost=len(lost), names=lost[:4] + ["…"] * (len(lost) > 4), **args)
            else:
                put(self.result, "{site} 有 {total} 話，最新是 {last}。硬碟上 {have} 話，{n} 話對得上，不會重抓。", **args)
        put(self.ok_btn, "換過去" if self.skip_url else "就是這部")
        self.ok_btn.setEnabled(True)

    # ---------- 確定 ----------
    def _accept(self) -> None:
        if self._ready is None or self._linker is not None:
            return
        if self.wanted is not None:
            self.picked = self._ready
            self.accept()
            return
        self.ok_btn.setEnabled(False)
        put(self.result, "正在記下對照結果…")
        self._linker = LinkThread([(folder, ch.url) for folder, ch in self._ready["pairs"]])
        self._linker.finished.connect(self._linked, Qt.QueuedConnection)
        self._linker.start()

    def _linked(self) -> None:
        self._linker.wait()
        self._linker = None
        self.picked = self._ready
        self.accept()

    def reject(self) -> None:
        if self._linker is None:            # 正在寫標記時先寫完，很快
            super().reject()

    def done(self, code: int) -> None:
        self.searcher.stop()
        self.win.search_covers.drop_waiting()
        if self._reader is not None:
            self.win._keep_until_done(self._reader)     # 還在等網站：交給主視窗收尾，執行緒不能中途銷毀
            for signal in (self._reader.done, self._reader.failed, self._reader.finished):
                signal.disconnect()
            self._reader = None
        super().done(code)

