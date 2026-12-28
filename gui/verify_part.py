"""
gui/verify_part.py — 核對「待核對」的話：進度列、結果，和對不上的要怎麼辦，主視窗的一部分

開始、停止、收結果的在 engine/verify_work.py。
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout

from core import chapter_store
from core.i18n import tr
from core.shelf import record_id
from core.verify import Finding, confirm
from gui.check_list import PickDialog
from gui.widgets import ElidedLabel, button, put


class ShortDialog(PickDialog):
    """缺頁的、很多頁是同一張圖的：選哪幾話要補。"""

    def __init__(self, win, found: list[tuple[str, Finding]]):
        super().__init__(win, "有問題的話", "少了幾頁的，只抓缺的那幾頁。很多頁是同一張圖的，會整話重抓，抓齊了才把舊的放進資源回收筒。", "補下載")
        for title, f in found:
            why = tr("{have} 頁裡有 {same} 頁是同一張圖", have=f.have, same=f.same) if f.same else \
                tr("硬碟 {have} 頁，網站 {site} 頁", have=f.have, site=f.site)
            self.list.add(f"{title} · {f.folder.name}\n{why}", f, on=True)
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        put(self.where, "已選 {n} 話", n=len(self.chosen()))


class VerifyPart:
    """MainWindow 的一部分，只是分檔寫。"""

    def _build_verify_bar(self) -> QHBoxLayout:
        self.verify_bar = QFrame()
        self.verify_bar.setObjectName("card")
        m = QHBoxLayout(self.verify_bar)
        m.setContentsMargins(18, 6, 8, 6)
        m.setSpacing(6)
        self.verify_label = ElidedLabel("")
        m.addWidget(self.verify_label, 1)
        self.verify_stop_btn = button("停止", self._verify_stop, name="text")
        self.verify_more_btn = button("多頁的也算齊全", self._verify_accept, name="text",
                                      tip="一頁都沒少，只是比網站多幾頁，多半是另一個版本")
        self.verify_short_btn = button("看有問題的", self._verify_show, name="soft")
        self.verify_ok_btn = button("知道了", self._verify_close, name="text")
        for b in (self.verify_stop_btn, self.verify_ok_btn, self.verify_more_btn, self.verify_short_btn):
            m.addWidget(b)
        self.verify_bar.hide()
        wrap = QHBoxLayout()
        wrap.addWidget(self.verify_bar)
        return wrap

    # ---------- 開始、停止 ----------
    def _verify_click(self, recs: list[dict]) -> None:
        if self._verifying:
            self.toast.say("正在核對，等這一輪做完")
        elif not self._verify(recs):
            self.toast.say("沒有可以核對的。正在下載的、不知道是哪個網站的不能核對")

    def _verify_close(self) -> None:
        self._verify_found = []
        self._verify_refresh()

    # ---------- 收結果 ----------
    def _verify_refresh(self) -> None:
        going = self._verifying
        ok, short, more, same = (len(self._verify_with(k)) for k in ("ok", "short", "more", "same"))
        done = len(self._verify_found)
        self.verify_bar.setVisible(going or done > 0)
        for b, on in ((self.verify_stop_btn, going and not self._verify_stopped), (self.verify_ok_btn, not going),
                      (self.verify_short_btn, not going and short + same), (self.verify_more_btn, not going and more)):
            b.setVisible(bool(on))
        if going and self._verify_stopped:
            put(self.verify_label, "正在停止…")
        elif going and not self._verify_total:
            put(self.verify_label, "正在看有哪些話要核對…")
        elif going:
            put(self.verify_label, "正在核對頁數 {done} / {total} 話，{ok} 話齊全", done=done, total=self._verify_total, ok=ok)
        elif same:
            put(self.verify_label, "核對了 {done} 話：{ok} 話齊全，{short} 話可能缺頁，{same} 話很多頁是同一張圖，{more} 話比網站多頁",
                done=done, ok=ok, short=short, same=same, more=more)
        elif done:
            put(self.verify_label, "核對了 {done} 話：{ok} 話齊全，{short} 話可能缺頁，{more} 話比網站多頁",
                done=done, ok=ok, short=short, more=more)

    # ---------- 對不上的怎麼辦 ----------
    def _verify_show(self) -> None:
        titles = {record_id(r): r["title"] for r in self.shelf.all()}
        dlg = ShortDialog(self, [(titles.get(f.rid, f.folder.parent.name), f) for f in self._verify_with("short") + self._verify_with("same")])
        if dlg.exec():
            tasks = self._verify_fix(dlg.chosen())
            self.toast.say("已加入 {n} 部到下載任務", n=len(tasks))
        dlg.deleteLater()

    def _verify_accept(self) -> None:
        """比網站多頁的，也標成齊全。"""
        done = []
        for f in self._verify_with("more"):
            try:
                whole, cut = chapter_store.scan(f.folder)
                if whole and not cut and f.chapter is not None and not chapter_store.missing_pages(whole, max(whole)):
                    confirm(f.folder, max(whole), f.chapter.url)
                    done.append(f)
            except OSError:
                pass
        ids = {id(f) for f in done}
        self._verify_found = [f for f in self._verify_found if id(f) not in ids and f.verdict != "more"]
        self.saved.count({f.folder.parent for f in done})
        self._verify_refresh()

        def undo() -> None:
            for f in done:
                (f.folder / chapter_store.MARKER).unlink(missing_ok=True)
            self.saved.count({f.folder.parent for f in done})
        self.toast.say("{n} 話也標成齊全了", undo, n=len(done))
