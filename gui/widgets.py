"""gui/widgets.py — 可重用的畫面元件：章節格、封面牆、任務卡、空白提示"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout,
)

from core.download_manager import TaskState
from core.i18n import tr
from gui import theme
from gui.lang import bind

STATUS_ROLE = Qt.UserRole + 1     # 章節格："done" / "some" / ""
SUB_ROLE = Qt.UserRole + 2        # 封面牆：標題下方的小字
NEW_ROLE = Qt.UserRole + 3        # 封面牆：有幾話是新的，0 不顯示


def put(w, text: str, /, **args) -> None:
    """設定元件的文字（中文原文），之後切換語言會自動跟著變。"""
    bind(w, "set_full" if isinstance(w, ElidedLabel) else "setText", text, **args)


def put_tip(w, text: str) -> None:
    bind(w, "setToolTip", text)
    bind(w, "setAccessibleName", text)


def label(text: str = "", name: str = "") -> QLabel:
    w = QLabel()
    if text:        # 空白的之後才填資料（例如漫畫名），不能記成原文，否則切換語言會被清空
        put(w, text)
    if name:
        w.setObjectName(name)
    return w


def button(text: str, slot, *, icon: str = "", name: str = "", tip: str = "") -> QPushButton:
    b = QPushButton()
    if text:
        put(b, text)
    if name:
        b.setObjectName(name)
    if icon:
        theme.set_icon(b, icon, "on_accent" if name == "primary" else "ink")
    if tip:
        put_tip(b, tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)      # 用鍵盤才會出現焦點框，滑鼠點擊不會
    b.clicked.connect(lambda _=False: slot())
    return b


def set_tone(widget, tone: str) -> None:
    if widget.property("tone") != tone:
        widget.setProperty("tone", tone)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class ElidedLabel(QLabel):
    """放不下就用「…」收尾的單行文字，滑鼠停留可看全文。"""

    def __init__(self, text: str = "", name: str = ""):
        super().__init__()
        self._full = ""
        if name:
            self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.set_full(text)

    def set_full(self, text: str) -> None:
        if text != self._full:
            self._full = text
            self.setToolTip(text)
            self._elide()

    def full(self) -> str:
        return self._full

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(0, self.width())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._elide()


class _Grid(QListWidget):
    """會自動排成多欄的清單（stretch=True 時欄寬撐滿整列）；沒有內容時顯示提示文字。"""

    def __init__(self, min_w: int, row_h: int, empty: str, stretch: bool = True):
        super().__init__()
        self._min_w, self._row_h, self._empty, self._stretch = min_w, row_h, empty, stretch
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.Adjust)
        self.setUniformItemSizes(True)
        self.setMovement(QListView.Static)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)

    def resizeEvent(self, e):
        w = self.width() - 16         # 固定預留捲軸寬度，捲軸出現時版面才不會跳
        cell = w // max(1, w // self._min_w) if self._stretch else self._min_w
        self.setGridSize(QSize(cell, self._row_h))
        super().resizeEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0 and self._empty:
            p = QPainter(self.viewport())
            p.setPen(theme.color("muted"))
            p.drawText(self.viewport().rect().adjusted(24, 0, -24, -40),
                       Qt.AlignCenter | Qt.TextWordWrap, tr(self._empty))


class _CellDelegate(QStyledItemDelegate):
    """每一格都用滿整個格子（預設只會跟文字一樣大）。"""

    def sizeHint(self, opt, index):
        return self.parent().gridSize()


# ---------- 章節格 ----------
class ChapterGrid(_Grid):
    def __init__(self):
        super().__init__(132, 46, "")
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setItemDelegate(_ChapterDelegate(self))


class _ChapterDelegate(_CellDelegate):
    def paint(self, p: QPainter, opt, index):
        t = theme.color
        r = QRectF(opt.rect).adjusted(3.5, 3.5, -3.5, -3.5)
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        status = index.data(STATUS_ROLE)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(t("accent") if selected or hover else t("line"), 1.6 if selected else 1))
        p.setBrush(t("accent_soft") if selected else t("surface"))
        p.drawRoundedRect(r, 7, 7)
        ink = "muted" if status == "done" and not selected else "ink"
        text_r = r.adjusted(11, 0, -10, 0)
        if status:
            text_r.setRight(r.right() - 26)
            c = QPoint(int(r.right() - 15), int(r.center().y()) + 1)
            mark = t("ok" if status == "done" else "warn")
            p.setPen(QPen(mark, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            if status == "done":
                p.drawPolyline([c + QPoint(-5, -1), c + QPoint(-1, 3), c + QPoint(5, -5)])
            else:
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c + QPoint(0, -1), 4, 4)
        p.setPen(t(ink))
        text = opt.fontMetrics.elidedText(index.data() or "", Qt.ElideRight, int(text_r.width()))
        p.drawText(text_r, Qt.AlignVCenter | Qt.AlignLeft, text)
        p.restore()


# ---------- 封面牆（歷史、書籤） ----------
class CoverWall(_Grid):
    COVER = QSize(132, 186)

    def __init__(self, covers, empty: str):
        super().__init__(158, 266, empty, stretch=False)
        self.covers = covers
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setItemDelegate(_CoverDelegate(self))
        covers.ready.connect(lambda _url: self.viewport().update())

    def fill(self, records: list[dict], sub, new=None) -> None:
        """sub(rec) 是標題下方的小字；new(rec) 是新話數，會在封面角落標出來。重填後保留原本的選取。"""
        picked = (self.current() or {}).get("url")
        self.clear()
        for rec in records:
            item = QListWidgetItem(rec.get("title", ""))
            item.setData(Qt.UserRole, rec)
            item.setToolTip(rec.get("title", ""))
            self.addItem(item)
            if picked and rec.get("url") == picked:
                self.setCurrentItem(item)
        self.relabel(sub, new)

    def relabel(self, sub, new=None) -> None:
        """只更新小字與新話標示，不動順序和選取。"""
        for i in range(self.count()):
            item = self.item(i)
            rec = item.data(Qt.UserRole)
            item.setData(SUB_ROLE, sub(rec))
            item.setData(NEW_ROLE, new(rec) if new else 0)

    def current(self) -> dict | None:
        items = self.selectedItems()
        return items[0].data(Qt.UserRole) if items else None


class _CoverDelegate(_CellDelegate):
    def paint(self, p: QPainter, opt, index):
        wall: CoverWall = self.parent()
        t = theme.color
        cell = QRectF(opt.rect).adjusted(4.5, 4.5, -4.5, -4.5)
        rec = index.data(Qt.UserRole) or {}
        size = CoverWall.COVER
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if opt.state & QStyle.State_Selected:
            p.setPen(QPen(t("accent"), 1))
            p.setBrush(t("accent_soft"))
            p.drawRoundedRect(cell, 9, 9)
        elif opt.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(t("sunken"))
            p.drawRoundedRect(cell, 9, 9)
        x = int(cell.center().x() - size.width() / 2)
        y = int(cell.top() + 8)
        pm = wall.covers.pixmap(rec.get("url", ""), index.data() or "", size, wall.devicePixelRatioF())
        p.drawPixmap(x, y, pm)
        if fresh := index.data(NEW_ROLE):
            self._badge(p, opt.font, x + size.width(), y, tr("新 {n} 話", n=fresh) if fresh < 100 else tr("新 99+ 話"))
        fm = opt.fontMetrics
        p.setPen(t("ink"))
        ty = y + size.height() + 6
        p.drawText(QRect(x, ty, size.width(), fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(index.data() or "", Qt.ElideRight, size.width()))
        small = QFont(opt.font)
        small.setPixelSize(12)
        p.setFont(small)
        p.setPen(t("muted"))
        p.drawText(QRect(x, ty + fm.height() + 1, size.width(), 18), Qt.AlignLeft | Qt.AlignVCenter,
                   index.data(SUB_ROLE) or "")
        p.restore()


    @staticmethod
    def _badge(p: QPainter, base: QFont, right: int, top: int, text: str) -> None:
        font = QFont(base)
        font.setPixelSize(12)
        font.setBold(True)
        w = QFontMetrics(font).horizontalAdvance(text) + 16
        r = QRectF(right - w - 6, top + 6, w, 22)
        p.save()
        p.setFont(font)
        p.setPen(QPen(theme.color("surface"), 1.5))      # 細邊框：封面顏色相近時也看得清楚
        p.setBrush(theme.color("accent"))
        p.drawRoundedRect(r, 11, 11)
        p.setPen(theme.color("on_accent"))
        p.drawText(r, Qt.AlignCenter, text)
        p.restore()


# ---------- 任務卡 ----------
_TONE = {TaskState.RUNNING: "run", TaskState.DONE: "ok", TaskState.PARTIAL: "warn",
         TaskState.ERROR: "bad", TaskState.STOPPED: "", TaskState.QUEUED: ""}


class TaskCard(QFrame):
    toggle = Signal(object)
    open_folder = Signal(object)
    move = Signal(object, int)
    remove = Signal(object)
    COVER = QSize(58, 82)

    def __init__(self, task, covers):
        super().__init__()
        self.setObjectName("card")
        self.task, self.covers = task, covers
        self.cover = QLabel()
        self.cover.setFixedSize(self.COVER)
        self.title = ElidedLabel(task.title, "h2")
        self.pill = label("", "pill")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.detail = ElidedLabel("", "muted")
        self.count = label("", "muted")

        def flat(icon, tip, slot):
            return button("", slot, icon=icon, name="flat", tip=tip)
        self.run_btn = flat("play", "開始", lambda: self.toggle.emit(self.task))
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(self.title, 1)
        head.addSpacing(8)
        head.addWidget(self.pill, 0, Qt.AlignVCenter)
        head.addSpacing(8)
        for b in (self.run_btn,
                  flat("folder", "開啟資料夾", lambda: self.open_folder.emit(self.task)),
                  flat("up", "上移", lambda: self.move.emit(self.task, -1)),
                  flat("down", "下移", lambda: self.move.emit(self.task, 1)),
                  flat("close", "從清單移除（不會刪除檔案）", lambda: self.remove.emit(self.task))):
            head.addWidget(b)
        foot = QHBoxLayout()
        foot.addWidget(self.detail, 1)
        foot.addSpacing(12)
        foot.addWidget(self.count)
        body = QVBoxLayout()
        body.setSpacing(8)
        body.addLayout(head)
        body.addWidget(self.bar)
        body.addLayout(foot)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 12, 12, 12)
        row.setSpacing(14)
        row.addWidget(self.cover)
        row.addLayout(body, 1)
        self.refresh_cover()
        self.refresh()

    def refresh_cover(self) -> None:
        self.cover.setPixmap(self.covers.pixmap(
            self.task.source_url, self.task.title, self.COVER, self.devicePixelRatioF()))

    def refresh(self) -> None:
        t = self.task
        tone = _TONE[t.state]
        put(self.pill, t.state.value)
        set_tone(self.pill, tone)
        set_tone(self.bar, tone)
        part = t.cur_done / t.cur_total if t.state == TaskState.RUNNING and t.cur_total else 0
        self.bar.setValue(int(1000 * min(1.0, (t.done_chapters + part) / max(1, t.total_chapters))))
        put(self.count, "{done} / {total} 話", done=t.done_chapters, total=t.total_chapters)
        text = t.text()
        if t.state == TaskState.RUNNING and t.message:      # 休息中、網站要求暫停
            pass
        elif t.state == TaskState.RUNNING:
            text = t.cur_chapter_title
            text += tr("　第 {done} / {total} 張", done=t.cur_done, total=t.cur_total) if t.cur_total else tr("　查詢圖片中")
        elif t.state == TaskState.QUEUED:
            text = tr("等待前面的任務完成" if t._submitted else "尚未開始")
        self.detail.set_full(text)
        busy = t.state == TaskState.RUNNING or t._submitted
        self.run_btn.setEnabled(t.state != TaskState.DONE)
        icon, tip = ("stop", "停止") if busy else ("play", "補齊缺圖" if t.state == TaskState.PARTIAL else "開始")
        if self.run_btn.property("iconName") != icon or self.run_btn.toolTip() != tr(tip):
            theme.set_icon(self.run_btn, icon)
            put_tip(self.run_btn, tip)
