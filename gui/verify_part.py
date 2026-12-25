"""
gui/verify_part.py — 核對「待核對」的話：開始、停止、進度、結果，主視窗的一部分

真正核對的在 core/verify.py，一個網站一條執行緒。這裡收結果，並讓使用者決定對不上的要怎麼辦。
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout

from core import chapter_store
from core.i18n import tr
from core.parser_engine import Chapter
from core.shelf import record_id
from core.verify import Finding, Todo, Verifier, VerifyBook, confirm
from gui.check_list import PickDialog
from gui.widgets import ElidedLabel, button, put

RECOUNT = 3000              # 核對時每隔幾毫秒重數一次書架，太勤硬碟會一直讀


class ShortDialog(PickDialog):
    """網站有、硬碟沒有的頁：選哪幾話要補。"""

    def __init__(self, win, found: list[tuple[str, Finding]]):
        super().__init__(win, "可能缺頁的話", "跟網站比，這些話少了幾頁。補的時候只抓缺的那幾頁。", "補下載")
        for title, f in found:
            self.list.add(f"{title} · {f.folder.name}\n" + tr("硬碟 {have} 頁，網站 {site} 頁", have=f.have, site=f.site), f, on=True)
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        put(self.where, "已選 {n} 話", n=len(self.chosen()))


class VerifyPart:
    """MainWindow 的一部分，只是分檔寫。"""

    def _setup_verify(self) -> None:
        self.verify_book = VerifyBook(self.base_dir / "cache" / "verify.json")
        self._verifiers: list[Verifier] = []
        self._verify_total, self._verify_found = 0, []
        self._verify_stopped = False                # 使用者叫停的
        self._verify_dirty: set = set()             # 話數要重數的資料夾
        self._verify_timer = QTimer(self, singleShot=True, interval=RECOUNT)
        self._verify_timer.timeout.connect(self._verify_recount)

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
        self.verify_short_btn = button("看缺頁的", self._verify_show, name="soft")
        self.verify_ok_btn = button("知道了", self._verify_close, name="text")
        for b in (self.verify_stop_btn, self.verify_ok_btn, self.verify_more_btn, self.verify_short_btn):
            m.addWidget(b)
        self.verify_bar.hide()
        wrap = QHBoxLayout()
        wrap.addWidget(self.verify_bar)
        return wrap

    # ---------- 開始、停止 ----------
    @property
    def _verifying(self) -> bool:
        return any(not v.isFinished() for v in self._verifiers)

    def _verify(self, recs: list[dict]) -> int:
        """在背景核對這幾部。回傳真的會核對的有幾部；正在下載的、不知道是哪個網站的先跳過。"""
        if self._verifying:
            return 0
        sites, seen = {}, set()
        for r in recs:
            cfg, folder = self.registry.resolve(r["url"]) if r.get("url") else None, self._folder_of(r)
            if cfg is None or folder in seen or self._busy_titles([r]):
                continue
            seen.add(folder)
            sites.setdefault(cfg.key, (cfg, []))[1].append(Todo(record_id(r), r["title"], r["url"], folder))
        self._verify_total, self._verify_found, self._verify_stopped = 0, [], False
        self._verifiers = [Verifier(cfg, todo, self.verify_book, self.gw.policy, self.dl.gate_of, self._log) for cfg, todo in sites.values()]
        for v in self._verifiers:
            v.planned.connect(self._verify_planned, Qt.QueuedConnection)
            v.found.connect(self._verify_got, Qt.QueuedConnection)
            v.finished.connect(self._verify_done, Qt.QueuedConnection)
            v.start()
        if seen:
            self._log(tr("開始核對 {n} 部的頁數", n=len(seen)))
        self._verify_refresh()
        return len(seen)

    def _verify_click(self, recs: list[dict]) -> None:
        if self._verifying:
            self.toast.say("正在核對，等這一輪做完")
        elif not self._verify(recs):
            self.toast.say("沒有可以核對的。正在下載的、不知道是哪個網站的不能核對")

    def _verify_stop(self) -> None:
        self._verify_stopped = True
        for v in self._verifiers:
            v.cancel.set()
        self._verify_refresh()

    def _verify_close(self) -> None:
        self._verify_found = []
        self._verify_refresh()

    def _verify_shutdown(self) -> None:
        for v in self._verifiers:
            v.cancel.set()
        for v in self._verifiers:
            v.wait(300)
        self.verify_book.save()

    # ---------- 收結果 ----------
    def _verify_planned(self, n: int) -> None:
        self._verify_total += n
        self._verify_refresh()

    def _verify_got(self, f: Finding) -> None:
        self._verify_found.append(f)
        if f.verdict == "ok":
            self._verify_dirty.add(f.folder.parent)
            if not self._verify_timer.isActive():
                self._verify_timer.start()
        self._verify_refresh()

    def _verify_recount(self) -> None:
        dirty, self._verify_dirty = self._verify_dirty, set()
        self.saved.count(dirty)

    def _verify_done(self) -> None:
        if self._verifying:
            return
        for v in self._verifiers:
            v.wait()                # finished 發出時執行緒還在收尾，這時丟掉物件 Qt 會直接 abort
        self._verifiers = []
        self.verify_book.save()
        n = {k: len(self._verify_with(k)) for k in ("ok", "short", "more", "lost")}
        self._log(tr("核對完了：{ok} 話齊全，{short} 話可能缺頁，{more} 話比網站多頁，{lost} 話網站上找不到", **n))
        self._verify_recount()
        if self._current_cfg is not None:
            self._mark_downloaded()
        self._verify_refresh()

    def _verify_with(self, verdict: str) -> list[Finding]:
        return [f for f in self._verify_found if f.verdict == verdict]

    def _verify_refresh(self) -> None:
        going = self._verifying
        ok, short, more = (len(self._verify_with(k)) for k in ("ok", "short", "more"))
        done = len(self._verify_found)
        self.verify_bar.setVisible(going or done > 0)
        for b, on in ((self.verify_stop_btn, going and not self._verify_stopped), (self.verify_ok_btn, not going),
                      (self.verify_short_btn, not going and short), (self.verify_more_btn, not going and more)):
            b.setVisible(bool(on))
        if going and self._verify_stopped:
            put(self.verify_label, "正在停止…")
        elif going and not self._verify_total:
            put(self.verify_label, "正在看有哪些話要核對…")
        elif going:
            put(self.verify_label, "正在核對頁數 {done} / {total} 話，{ok} 話齊全", done=done, total=self._verify_total, ok=ok)
        elif done:
            put(self.verify_label, "核對了 {done} 話：{ok} 話齊全，{short} 話可能缺頁，{more} 話比網站多頁",
                done=done, ok=ok, short=short, more=more)

    # ---------- 對不上的怎麼辦 ----------
    def _verify_show(self) -> None:
        titles = {record_id(r): r["title"] for r in self.shelf.all()}
        dlg = ShortDialog(self, [(titles.get(f.rid, f.folder.parent.name), f) for f in self._verify_with("short")])
        if dlg.exec():
            tasks = self._verify_fix(dlg.chosen())
            self.toast.say("已加入 {n} 部，只抓缺的那幾頁", n=len(tasks))
        dlg.deleteLater()

    def _verify_fix(self, found: list[Finding]) -> list:
        """補缺的頁。用原本的資料夾名稱，才會補在同一個資料夾裡。回傳加入的任務。"""
        by_comic: dict[str, list[Finding]] = {}
        for f in found:
            if f.chapter is not None and f.folder.is_dir():
                by_comic.setdefault(f.rid, []).append(f)
        tasks = []
        with self.dl.batch():
            for rid, some in by_comic.items():
                rec = self.shelf.get(rid)
                cfg = self.registry.resolve(some[0].chapter.url) or (self.registry.resolve(rec["url"]) if rec and rec.get("url") else None)
                if rec is None or cfg is None:
                    continue
                for f in some:
                    chapter_store.begin(f.folder, f.chapter.url)    # 不知道來源的，就當成這個網站的，只補缺的頁
                chapters = [Chapter(f.folder.name, f.chapter.url) for f in some]
                tasks.append(self._enqueue(cfg, rec | {"time": time.strftime("%Y-%m-%d %H:%M:%S")}, chapters, some[0].folder.parent))
        used = {id(f) for some in by_comic.values() for f in some}
        self._verify_found = [f for f in self._verify_found if id(f) not in used]
        self._verify_refresh()
        self._refresh_lists()
        return tasks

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
