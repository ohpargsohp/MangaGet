"""
gui/cbz_page.py — CBZ 管理頁：挑哪些漫畫要轉、放在哪裡、轉到哪了、要不要自動轉

轉檔本身在 core/cbz.py。這裡只負責看狀態和下指令；數檔案在背景做，不卡畫面。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QMessageBox, QStyledItemDelegate, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from core.cbz import CbzBook, Files, Job, Maker, Move, Source, look_all, place
from core.i18n import tr
from core.shelf import record_id
from gui import theme
from gui.check_list import PickDialog
from gui.widgets import EDGE, ElidedLabel, Toggle, button, choices, label, put

RESUME_DELAY = 4000         # 打開程式後隔幾毫秒才接著轉，畫面先出來
STATES = {"new": "還沒轉", "done": "已轉", "redo": "要重轉", "gone": "檔案不在", "skip": "不用轉", "holes": "中間缺頁"}
CHECK, TITLE, DONE, STATE, EACH, AUTO = range(6)
HEADS = ("", "漫畫名稱", "已轉", "狀態", "", "自動轉")
WIDTHS = {CHECK: 40, DONE: 132, STATE: 118, EACH: 78, AUTO: 74}


def size_text(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{max(1, round(size / 1e6)) if size else 0} MB"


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


class _Paint(QStyledItemDelegate):
    def paint(self, p: QPainter, opt, index):
        view: CbzTable = self.parent()
        view.draw(p, opt, index.row(), index.column())


class CbzTable(QTableWidget):
    """一列一部。滑鼠點，或用方向鍵移動、按空白鍵。"""
    hit = Signal(int, int)

    def __init__(self, page: CbzPage):
        super().__init__(0, len(HEADS))
        self.page, self.hot = page, (-1, -1)
        self.setObjectName("sources")
        self.setItemDelegate(_Paint(self))
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setShowGrid(False)
        self.setMouseTracking(True)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(54)
        head = self.horizontalHeader()
        head.setSectionsClickable(False)
        head.setHighlightSections(False)
        head.setFixedHeight(36)
        head.setMinimumSectionSize(30)
        head.setSectionResizeMode(QHeaderView.Fixed)
        head.setSectionResizeMode(TITLE, QHeaderView.Stretch)
        for c, w in WIDTHS.items():
            self.setColumnWidth(c, w)
        self.cellClicked.connect(self.hit)
        self.words()

    def words(self) -> None:
        for c, text in enumerate(HEADS):
            it = QTableWidgetItem(tr(text) if text else "")
            it.setTextAlignment((Qt.AlignLeft if c in (TITLE, DONE, STATE) else Qt.AlignHCenter) | Qt.AlignVCenter)
            self.setHorizontalHeaderItem(c, it)

    def _set_hot(self, hot: tuple[int, int]) -> None:
        if hot != self.hot:
            self.hot = hot
            self.viewport().setCursor(Qt.PointingHandCursor if hot[0] >= 0 else Qt.ArrowCursor)
            self.viewport().update()

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        i = self.indexAt(e.position().toPoint())
        self._set_hot((i.row(), i.column()))

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._set_hot((-1, -1))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and self.currentRow() >= 0:
            self.hit.emit(self.currentRow(), self.currentColumn())
        else:
            super().keyPressEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.rowCount():
            p = QPainter(self.viewport())
            p.setPen(theme.color("muted"))
            p.drawText(self.viewport().rect().adjusted(24, 0, -24, -20), Qt.AlignCenter | Qt.TextWordWrap, self.page._cbz_empty())

    def draw(self, p: QPainter, opt, row: int, col: int) -> None:
        t, r = theme.color, opt.rect
        c = self.page._cbz_shown[row]
        picked = c.key in self.page._cbz_picked
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if picked or self.hot[0] == row:
            p.fillRect(r, t("accent_soft" if picked else "sunken"))
        p.setPen(QPen(t("line"), 1))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        small = QFont(opt.font)
        small.setPixelSize(12)
        if self.hasFocus() and self.currentIndex() == self.model().index(row, col):
            p.setPen(QPen(t("accent"), 1.5))
            p.drawRoundedRect(QRectF(r).adjusted(2, 2, -2, -3), 6, 6)
        if col == CHECK:
            if not c.gone:
                box = QRectF(r.center().x() - 8, r.center().y() - 8, 17, 17)
                p.setPen(QPen(t("accent" if picked else "muted"), 1.2))
                p.setBrush(t("accent") if picked else Qt.NoBrush)
                p.drawRoundedRect(box, 4, 4)
                if picked:
                    p.setPen(QPen(t("on_accent"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    x, y = box.x(), box.y()
                    p.drawPolyline([QRect(int(x + a), int(y + b), 1, 1).topLeft() for a, b in ((4, 9), (7, 12), (13, 5))])
        elif col == TITLE:
            sub, warn = self.page._cbz_note(c)
            self._two(p, r.adjusted(4, 0, -10, 0), opt.font, small, c.rec["title"], sub, t("warn" if warn else "muted"))
        elif col == DONE and c.sources:
            total = len(c.sources) - c.count("skip")
            p.setPen(t("ink"))
            box = r.adjusted(0, 9, -22, 0)
            p.drawText(box, Qt.AlignLeft | Qt.AlignTop, tr("{done} / {total} 話", done=c.count("done"), total=total))
            bar = QRectF(box.left(), r.bottom() - 17, box.width(), 5)
            p.setPen(Qt.NoPen)
            p.setBrush(t("hover"))
            p.drawRoundedRect(bar, 2.5, 2.5)
            if total and c.count("done"):
                p.setBrush(t("accent"))
                p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(5, bar.width() * c.count("done") / total), 5), 2.5, 2.5)
        elif col == STATE:
            text, tone = self.page._cbz_state(c)
            if text:
                p.setFont(small)
                w = min(r.width() - 8, p.fontMetrics().horizontalAdvance(text) + 18)
                pill = QRectF(r.left(), r.center().y() - 11, w, 23)
                p.setPen(Qt.NoPen)
                p.setBrush(t({"ok": "ok_soft", "warn": "warn_soft", "bad": "bad_soft", "go": "accent_soft"}.get(tone, "hover")))
                p.drawRoundedRect(pill, 11, 11)
                p.setPen(t({"go": "accent_ink", "": "quiet"}.get(tone, tone)))
                p.drawText(pill, Qt.AlignCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(w - 12)))
        elif col == EACH and c.sources:
            hot = self.hot == (row, col)
            font = QFont(opt.font)
            font.setUnderline(hot)
            p.setFont(font)
            p.setPen(t("accent_ink"))
            p.drawText(r, Qt.AlignCenter, tr("每一話"))
        elif col == AUTO and not c.gone:
            on = self.page._cbz_auto_on(c)
            strong = bool(self.page._settings.get("cbz_auto"))      # 總開關關著時，顏色淡一點
            body = QRectF(r.center().x() - 18, r.center().y() - 10, 36, 21)
            p.setPen(Qt.NoPen)
            p.setBrush(t("accent" if on and strong else "muted" if on else "hover"))
            p.drawRoundedRect(body, 10.5, 10.5)
            p.setBrush(t("surface"))
            p.drawEllipse(QRectF(body.right() - 18 if on else body.left() + 3, body.top() + 3, 15, 15))
        p.restore()

    @staticmethod
    def _two(p, r: QRect, font: QFont, small: QFont, top: str, sub: str, tint) -> None:
        bold = QFont(font)
        bold.setBold(True)
        p.setFont(bold)
        p.setPen(theme.color("ink"))
        mid = r.center().y()
        p.drawText(QRect(r.left(), mid - 21, r.width(), 22), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(top, Qt.ElideRight, r.width()))
        p.setFont(small)
        p.setPen(tint)
        p.drawText(QRect(r.left(), mid + 2, r.width(), 18), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(sub, Qt.ElideRight, r.width()))


class EachDialog(PickDialog):
    """一部漫畫的每一話：挑幾話轉、重轉，或標成不用轉。按下確定後 names 是要轉的話。"""

    def __init__(self, win, comic: Comic):
        super().__init__(win, "每一話", "勾選要轉的話。已經轉過的也可以勾，會重新做一份。標成「不用轉」的，之後都不會動它。", "轉選好的")
        self.comic, self.names = comic, []
        self.where.set_full(comic.rec["title"])
        self.skip_btn = button("標成不用轉", lambda: self._mark(True), name="text")
        self.back_btn = button("恢復要轉", lambda: self._mark(False), name="text")
        for i, b in enumerate((self.skip_btn, self.back_btn), 1):
            b.setAutoDefault(False)
            self.head.insertWidget(i, b)
        self._fill(None)

    def _fill(self, on: set[str] | None) -> None:
        """on：哪些要打勾；None 是照狀態，還沒轉的先勾好。"""
        at = self.list.verticalScrollBar().value()
        self.list.clear()
        for s in reversed(self.comic.sources or []):            # 新的在前，跟章節頁一樣
            state = self.comic.states.get(s.name, "new")
            text = f"{s.name}   {tr(STATES[state])}"
            if state == "holes":
                text += tr("（少了第 {pages} 頁）", pages=[*s.missing[:8], *(["…"] if len(s.missing) > 8 else [])])
            elif not s.sure and state in ("new", "redo"):
                text += tr("（沒核對過）")
            self.list.add(text, s.name, on=s.name in on if on is not None else state in ("new", "redo"), can=state != "holes")
        self.list.verticalScrollBar().setValue(at)
        self.refresh()

    def _mark(self, skip: bool) -> None:
        names = self.chosen()
        self.win.cbz.set_skip(self.comic.key, names, skip)
        self.win.cbz.save()
        files = Files()
        for s in self.comic.sources or ():
            if s.name in names:
                self.comic.states[s.name] = self.win.cbz.state(self.comic.key, s, files)
        self._fill(set(names) if not skip else set())

    def refresh(self) -> None:
        super().refresh()
        names = set(self.chosen())
        for b in (self.skip_btn, self.back_btn):
            b.setEnabled(bool(names))
        size = sum(s.size for s in self.comic.sources or () if s.name in names)
        put(self.hint, "已選 {n} 話，約 {size}", n=len(names), size=size_text(size))

    def accept(self) -> None:
        self.names = self.chosen()
        super().accept()


class CbzPage:
    """MainWindow 的一部分，只是分檔寫；用到的 self.shelf、self.bookmarks 等都在 MainWindow。"""

    def _setup_cbz(self) -> None:
        self.cbz = CbzBook(self.base_dir / "cbz.json", logger=self._log)
        self.maker = Maker(self.cbz, self._cbz_root(), logger=self._log)
        self.maker.changed.connect(self._cbz_changed, Qt.QueuedConnection)
        self.maker.said.connect(self._cbz_said, Qt.QueuedConnection)
        self.maker.idle.connect(self._cbz_idle, Qt.QueuedConnection)
        self._cbz_comics: dict[str, Comic] = {}
        self._cbz_shown: list[Comic] = []
        self._cbz_picked: set[str] = set()
        self._cbz_busy: dict[str, int] = {}
        self._cbz_scope, self._cbz_only = "mark", "all"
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

    # ---------- 畫面 ----------
    def _build_cbz_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, EDGE, 0)
        head.setSpacing(4)
        head.addWidget(label("CBZ", "h1"))
        head.addSpacing(10)
        self.cbz_hint = ElidedLabel("", "muted")
        head.addWidget(self.cbz_hint, 1)
        self.cbz_stop_btn = button("停止轉檔", self._cbz_stop)
        head.addWidget(self.cbz_stop_btn)
        v.addLayout(head)

        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(18, 8, 14, 8)
        box.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label("存放位置", "h2"))
        row.addSpacing(8)
        self.cbz_root_label = ElidedLabel("", "muted")
        row.addWidget(self.cbz_root_label, 1)
        self.cbz_open_btn = button("開啟", lambda: self._open_folder(self._cbz_root()), name="text")
        row.addWidget(self.cbz_open_btn)
        self.cbz_root_btn = button("變更", self._cbz_pick_root)
        row.addWidget(self.cbz_root_btn)
        box.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label("抓齊一話就自動轉", "h2"))
        row.addSpacing(8)
        self.cbz_auto_hint = ElidedLabel("", "muted")
        row.addWidget(self.cbz_auto_hint, 1)
        self.cbz_auto = Toggle(bool(self._settings.get("cbz_auto")), self._cbz_set_auto, "抓齊一話就自動轉")
        row.addWidget(self.cbz_auto)
        box.addLayout(row)
        outer = QHBoxLayout()
        outer.setContentsMargins(10, 0, EDGE, 0)
        outer.addWidget(card)
        v.addLayout(outer)

        tools = QHBoxLayout()
        tools.setContentsMargins(10, 0, EDGE, 0)
        tools.setSpacing(8)
        tools.addWidget(choices((("mark", "書籤"), ("shelf", "整個書架")), self._cbz_scope, self._cbz_set_scope))
        tools.addWidget(choices((("all", "全部"), ("new", "還沒轉"), ("redo", "要重轉"), ("done", "已轉完")),
                                self._cbz_only, self._cbz_set_only))
        tools.addStretch()
        self.cbz_all_btn = button("全選", self._cbz_pick_all, name="link")
        tools.addWidget(self.cbz_all_btn)
        v.addLayout(tools)

        self.cbz_table = CbzTable(self)
        self.cbz_table.hit.connect(self._cbz_hit)
        mid = QHBoxLayout()
        mid.setContentsMargins(10, 0, EDGE, 0)
        mid.addWidget(self.cbz_table)
        v.addLayout(mid, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(10, 0, EDGE, 14)
        foot.setSpacing(8)
        self.cbz_sum = ElidedLabel("", "muted")
        foot.addWidget(self.cbz_sum, 1)
        self.cbz_auto_btns = [button(text, lambda _=False, on=on: self._cbz_auto_picked(on))
                              for text, on in (("自動轉：開", True), ("自動轉：關", False))]
        for b in self.cbz_auto_btns:
            foot.addWidget(b)
        self.cbz_go_btn = button("開始轉檔", self._cbz_go, name="primary")
        foot.addWidget(self.cbz_go_btn)
        v.addLayout(foot)
        self._cbz_show()
        return w

    def _cbz_empty(self) -> str:
        if self._cbz_only != "all" and self._cbz_comics:
            return tr("沒有符合的漫畫。")
        return tr("還沒有書籤。可以改看「整個書架」。") if self._cbz_scope == "mark" else tr("書架上還沒有漫畫。")

    def _cbz_note(self, c: Comic) -> tuple[str, bool]:
        """漫畫名稱下面那行小字，和要不要用警告色。"""
        if c.gone:
            return str(c.folder), False
        if c.sources is None:
            return tr("正在數…"), False
        if holes := c.count("holes"):
            return tr("{n} 話中間缺頁，先不轉", n=holes), True
        loose = sum(not s.sure for s in c.todo())
        size = size_text(sum(s.size for s in c.sources))
        return (tr("{size}，要轉的有 {n} 話沒核對過", size=size, n=loose) if loose else size), False

    def _cbz_state(self, c: Comic) -> tuple[str, str]:
        if c.gone:
            return tr("找不到資料夾"), "bad"
        if c.sources is None:
            return "", ""
        if not c.sources:
            return tr("還沒下載"), ""
        if n := self._cbz_busy.get(c.key):
            return (tr("轉檔中，剩 {n} 話", n=n) if self.maker.now()[0] == c.key else tr("排隊中，{n} 話", n=n)), "go"
        if n := c.count("redo"):
            return tr("{n} 話要重轉", n=n), "warn"
        if n := c.count("new"):
            return (tr("還差 {n} 話", n=n) if c.count("done") else tr("還沒轉")), ""
        if n := c.count("gone"):
            return tr("{n} 話檔案不在", n=n), "warn"
        if n := c.count("holes"):
            return tr("{n} 話缺頁", n=n), "warn"
        if c.count("done"):
            return tr("已轉完"), "ok"
        return tr("不用轉"), ""

    def _cbz_auto_on(self, c: Comic) -> bool:
        on = self.cbz.auto(c.key)
        return on if on is not None else self._bookmarked(c.rec.get("url", ""))

    def _cbz_show(self) -> None:
        """重畫整頁。數字都已經在手上，不碰硬碟。"""
        if not hasattr(self, "cbz_go_btn"):
            return
        root, left = self._cbz_root(), self.maker.left()
        put(self.cbz_root_label, "{path}" if root else "還沒選。跟下載位置分開，可以放在別的磁碟", **({"path": root} if root else {}))
        put(self.cbz_root_btn, "變更" if root else "選資料夾")
        self.cbz_open_btn.setVisible(root is not None)
        put(self.cbz_auto_hint, "只轉右邊有打開的漫畫，而且要確認齊全" if self._settings.get("cbz_auto") else "關著。按「開始轉檔」才會轉")
        self._cbz_busy = self.maker.busy()
        rows = [c for c in self._cbz_comics.values() if self._cbz_scope == "shelf" or self._bookmarked(c.rec.get("url", ""))]
        self._cbz_shown = [c for c in rows if self._cbz_only == "all" or (
            c.count("new") if self._cbz_only == "new" else c.count("redo") if self._cbz_only == "redo"
            else c.count("done") and not c.todo() and not c.count("holes"))]
        self._cbz_shown.sort(key=lambda c: c.gone)          # 找不到資料夾的放最後
        self._cbz_picked &= {c.key for c in rows}
        self.cbz_table.words()
        self.cbz_table.setRowCount(len(self._cbz_shown))
        self.cbz_table.viewport().update()
        done, total = sum(c.count("done") for c in rows), sum(len(c.sources or ()) - c.count("skip") for c in rows)
        if self.maker.waiting:
            put(self.cbz_hint, "等存放的磁碟接上，還有 {n} 話", n=left)
        elif left:
            put(self.cbz_hint, "正在搬 {name}，還有 {n} 話" if self.maker.moving() else "正在轉 {name}，還有 {n} 話",
                name=self.maker.now()[1], n=left)
        else:
            put(self.cbz_hint, "原圖不會動。已轉 {done} / {total} 話" if total else "原圖不會動，另外存一份 CBZ",
                **({"done": done, "total": total} if total else {}))
        self.cbz_stop_btn.setVisible(left > 0)
        self._cbz_total()
        if hasattr(self, "nav"):
            self._set_nav(4, left)              # PAGE_CBZ

    def _cbz_total(self) -> None:
        """下面那行：選了幾部、要轉幾話、要多少空間。"""
        picked = [c for c in self._cbz_comics.values() if c.key in self._cbz_picked]
        todo = [s for c in picked for s in c.todo()]
        can = [c for c in self._cbz_shown if not c.gone]
        put(self.cbz_all_btn, "取消全選" if can and all(c.key in self._cbz_picked for c in can) else "全選")
        self.cbz_all_btn.setEnabled(bool(can))
        self.cbz_go_btn.setEnabled(bool(todo))
        for b in self.cbz_auto_btns:
            b.setEnabled(bool(picked))
        if not picked:
            put(self.cbz_sum, "勾選漫畫，再選要做什麼")
        elif not todo:
            put(self.cbz_sum, "已選 {n} 部，沒有要轉的", n=len(picked))
        else:
            put(self.cbz_sum, "已選 {comics} 部，要轉 {n} 話，約 {size}", comics=len(picked), n=len(todo),
                size=size_text(sum(s.size for s in todo)))

    # ---------- 數檔案 ----------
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

    # ---------- 操作 ----------
    def _cbz_set_scope(self, scope: str) -> None:
        self._cbz_scope = scope
        self._cbz_show()

    def _cbz_set_only(self, only: str) -> None:
        self._cbz_only = only
        self._cbz_show()

    def _cbz_pick_all(self) -> None:
        keys = {c.key for c in self._cbz_shown if not c.gone}
        self._cbz_picked = self._cbz_picked - keys if keys <= self._cbz_picked else self._cbz_picked | keys
        self._cbz_show()

    def _cbz_hit(self, row: int, col: int) -> None:
        c = self._cbz_shown[row]
        if col == AUTO:
            if not c.gone:
                self.cbz.set_auto(c.key, not self._cbz_auto_on(c))
                self.cbz.save()
        elif col == EACH:
            if c.sources:
                self._cbz_each(c)
        elif not c.gone:                    # 還沒下載的也能選，可以先設好自動轉
            self._cbz_picked ^= {c.key}
        self._cbz_show()

    def _cbz_auto_picked(self, on: bool) -> None:
        """一次打開或關掉選好的漫畫的自動轉。勾選留著，可以接著按「開始轉檔」。"""
        change = [c for c in self._cbz_comics.values() if c.key in self._cbz_picked and not c.gone and self._cbz_auto_on(c) != on]
        for c in change:
            self.cbz.set_auto(c.key, on)
        if change:
            self.cbz.save()
        if on and not self._settings.get("cbz_auto"):
            self.toast.say("選的 {n} 部都打開了。上面的總開關還關著，現在還不會自動轉", n=len(self._cbz_picked))
        else:
            self.toast.say("選的 {n} 部，自動轉都打開了" if on else "選的 {n} 部，自動轉都關掉了", n=len(self._cbz_picked))
        self._cbz_show()

    def _cbz_each(self, c: Comic) -> None:
        d = EachDialog(self, c)
        if d.exec() and self._cbz_ask_root():
            want = set(d.names)
            self._cbz_add([self._cbz_job(c, s.folder, force=True) for s in c.sources or () if s.name in want])
        d.deleteLater()

    def _cbz_job(self, c: Comic, folder: Path, **more) -> Job:
        return Job(c.key, c.rec["title"], folder, web=c.rec.get("url", ""), summary=self.intros.text(record_id(c.rec)), **more)

    def _cbz_add(self, jobs: list) -> None:
        if jobs:
            self.maker.root = self._cbz_root()
            self.maker.add(jobs)
        self._cbz_show()

    def _cbz_go(self) -> None:
        if self._cbz_ask_root():
            self._cbz_add([self._cbz_job(c, s.folder) for c in self._cbz_comics.values() if c.key in self._cbz_picked
                           for s in c.todo()])
            self._cbz_picked = set()
            self._cbz_show()

    def _cbz_stop(self) -> None:
        moves = any(isinstance(j, Move) for j in self.maker.stop())
        self.cbz.pending = self.maker.later         # 使用者叫停的，下次打開不要自己又開始
        self.cbz.save()
        if moves:
            self.toast.say("已經停止。還沒搬的留在原本的位置，想接著搬就按「變更」，再選一次同一個資料夾")
        else:
            self.toast.say("已經停止轉檔。轉好的都留著，下次從沒轉的接著做")
        self._cbz_show()

    # ---------- 存放位置 ----------
    def _cbz_ask_root(self) -> bool:
        """還沒選過存放位置的先選。"""
        return self._cbz_root() is not None or self._cbz_pick_root()

    def _cbz_pick_root(self) -> bool:
        now = self._cbz_root()
        out = QFileDialog.getExistingDirectory(self, tr("選擇存放 CBZ 的資料夾"), str(now or self.download_root))
        if not out:
            return False
        have = [m for m in self.cbz.files() if place(m[2].parent.parent) != place(out)]
        if now and place(out) == place(now) and not have:       # 同一個資料夾，也沒有留在別處的
            return False
        if have:
            box = QMessageBox(QMessageBox.Question, tr("變更存放位置"),
                              tr("已經轉好的 {n} 話要一起搬過去嗎？", n=len(have)), parent=self)
            carry = box.addButton(tr("一起搬過去"), QMessageBox.AcceptRole)
            box.addButton(tr("只有新的放新位置"), QMessageBox.NoRole)
            stay = box.addButton(tr("取消"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is stay:
                return False
            if box.clickedButton() is not carry:
                have = []
        self._settings["cbz_root"] = out
        self._save_settings()
        self._log(tr("CBZ 存放位置已設為: {path}", path=out))
        self.maker.root = Path(out)
        self._cbz_add([Move(key, name, file) for key, name, file in have])
        return True

    # ---------- 自動轉 ----------
    def _cbz_set_auto(self, on: bool) -> None:
        if on and not self._cbz_ask_root():
            self.cbz_auto.setChecked(False)
            return
        self._cbz_put_auto(on)
        if on:
            self._cbz_look(self._cbz_ask_old)       # 數好以前有多少，才問得出來

    def _cbz_put_auto(self, on: bool) -> None:
        """只改設定，不問以前的要不要轉。"""
        self._settings["cbz_auto"] = on
        if on:
            self._settings["cbz_since"] = time.time()
        self._save_settings()
        self.cbz_auto.setChecked(on)
        self._cbz_show()

    def _cbz_auto_todo(self, since: float) -> list[tuple[Comic, Source]]:
        """有打開自動轉的漫畫裡，確認齊全、還沒轉，而且在 since 之後抓齊的。"""
        return [(c, s) for c in self._cbz_comics.values() if not c.gone and self._cbz_auto_on(c)
                for s in c.todo() if s.sure and s.since >= max(since, self.cbz.since(c.key))]

    def _cbz_ask_old(self) -> None:
        old = self._cbz_auto_todo(0)
        if not old:
            return
        box = QMessageBox(QMessageBox.Question, tr("抓齊一話就自動轉"),
                          tr("之後抓齊的會自動轉。以前就抓好的 {n} 話（約 {size}）也一起轉嗎？",
                             n=len(old), size=size_text(sum(s.size for _, s in old))), parent=self)
        only = box.addButton(tr("只轉以後新抓的"), QMessageBox.RejectRole)
        both = box.addButton(tr("以前的也一起轉"), QMessageBox.AcceptRole)
        box.setDefaultButton(only)
        box.exec()
        if box.clickedButton() is both:
            self._cbz_add([self._cbz_job(c, s.folder) for c, s in old])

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

    # ---------- 進度、開關程式 ----------
    def _cbz_changed(self, key: str) -> None:
        self._cbz_dirty.add(key)
        if not self._cbz_timer.isActive():
            self._cbz_timer.start()

    def _cbz_said(self, text: str, args: dict) -> None:
        self.toast.say(text, **args)

    def _cbz_idle(self) -> None:
        if (self.maker.made or self.maker.moved) and not self.maker.cancel.is_set():
            if self.maker.moved:
                self.toast.say("搬好了 {n} 話", n=self.maker.moved)
            elif self.maker.failed:
                self.toast.say("CBZ 好了 {n} 話，{bad} 話沒有轉成，原因在下載任務頁的日誌裡", n=self.maker.made, bad=self.maker.failed)
            else:
                self.toast.say("CBZ 好了 {n} 話", n=self.maker.made)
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
