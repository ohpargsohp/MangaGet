"""gui/match_dialog.py — 一次幫書架上好幾部漫畫找網站：背景找、邊找邊列、使用者確認後才換"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox

from core.i18n import tr
from core.site_match import Match, SiteMatcher
from gui import lang
from gui.check_list import PickDialog
from gui.search_page import short_name
from gui.source_dialog import LinkThread
from gui.widgets import put


class MatchDialog(PickDialog):
    """todo 是 [(書架代號, 名稱, 資料夾)]。確定後 picked 是要換的 Match，follow 是要不要一起加書籤。"""

    def __init__(self, win, todo: list[tuple]):
        super().__init__(win, "幫書架找網站",
                         "用名稱去各個網站找，再拿硬碟上的每一話對照。九成以上對得上的先幫你打勾。圖不會動，按「換上」之前也不會改任何東西。",
                         "換上")
        self.picked: list[Match] = []
        self.results: list[Match] = []
        self.follow = QCheckBox()
        lang.bind(self.follow, "setText", "同時加入書籤，有新的一話會提醒")
        self.follow.setChecked(True)
        self.column.insertWidget(self.column.count() - 1, self.follow)
        self._linker: LinkThread | None = None
        self._finding = True
        self.matcher = SiteMatcher(todo, [r["url"] for r in win.shelf.all() if r.get("url")],
                                   [c for c in win.registry.all_sites() if c.enabled], win.gw.policy, win.dl.gate_of, win._log)
        self.matcher.progress.connect(self._step, Qt.QueuedConnection)
        self.matcher.found.connect(self._add, Qt.QueuedConnection)
        self.matcher.finished.connect(self._finished, Qt.QueuedConnection)
        self.refresh()
        self.matcher.start()

    def _step(self, i: int, total: int, title: str) -> None:
        put(self.where, "正在找 {i} / {total}：《{title}》", i=i, total=total, title=title)

    def _add(self, m: Match) -> None:
        self.results.append(m)
        if m.cfg is None:
            line = tr("各個網站都沒有名稱完全一樣的") if m.answered else tr("有網站沒有回應，晚點再試")
        elif not m.folders:
            line = tr("{site}，硬碟上沒有分話的資料夾，沒辦法對照", site=short_name(m.cfg))
        elif len(m.pairs) == len(m.folders):
            line = tr("{site}，硬碟上 {have} 話都對得上", site=short_name(m.cfg), have=len(m.folders))
        else:
            line = tr("{site}，硬碟上 {have} 話，對得上 {n} 話", site=short_name(m.cfg), have=len(m.folders), n=len(m.pairs))
        self.list.add(f"{m.title}\n{line}", m, on=m.sure, can=m.cfg is not None)

    def _finished(self) -> None:
        self.matcher.wait()
        self._finding = False
        n = sum(m.cfg is not None for m in self.results)
        put(self.where, "找完了，{n} 部找到，{none} 部沒有", n=n, none=len(self.results) - n)
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        n = len(self.chosen())
        put(self.ok_btn, "換上 {n} 部" if n else "換上", **({"n": n} if n else {}))
        put(self.hint, "可以先換上已經找到的，其他的下次再找。" if self._finding and n else "")

    # ---------- 確定 ----------
    def accept(self) -> None:
        if self._linker is not None or not self.chosen():
            return
        self.picked = self.chosen()
        self._stop()
        self.ok_btn.setEnabled(False)
        put(self.hint, "正在記下對照結果…")
        self._linker = LinkThread([(folder, ch.url) for m in self.picked for folder, ch in m.pairs])
        self._linker.finished.connect(self._linked, Qt.QueuedConnection)
        self._linker.start()

    def _linked(self) -> None:
        self._linker.wait()
        self._linker = None
        super().accept()

    def reject(self) -> None:
        if self._linker is None:                    # 正在寫標記時先寫完，很快
            super().reject()

    def _stop(self) -> None:
        if self._finding:
            self._finding = False
            self.matcher.cancel.set()
            for signal in (self.matcher.progress, self.matcher.found, self.matcher.finished):
                signal.disconnect()
            self.win._keep_until_done(self.matcher)     # 可能還在等網站，執行緒不能中途銷毀

    def done(self, code: int) -> None:
        self._stop()
        super().done(code)
