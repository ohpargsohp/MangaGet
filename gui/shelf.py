"""gui/shelf.py — 書架：放大的封面牆，和漫畫頁最上面的橫幅"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QStyle,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from core.i18n import tr
from core.shelf import record_id
from gui import theme
from gui.intro import IntroLine
from gui.widgets import ElidedLabel, _CellDelegate, _Grid, button, label, put

SUB_ROLE = Qt.UserRole + 2        # 標題下方的小字
NEW_ROLE = Qt.UserRole + 3        # 封面右上角的標示：有幾話是新的，或直接給文字；0 和空字串不顯示
PROGRESS_ROLE = Qt.UserRole + 4   # 還沒抓完：0～1；None 不顯示
GAP = 20                          # 封面之間的空隙


class CoverWall(_Grid):
    """
    封面會自動撐滿整個寬度。滑鼠移上去封面浮起，出現「看章節」和開資料夾；
    用鍵盤的話，方向鍵選、Enter 打開，選單鍵或右鍵有全部動作。
    """
    open_comic = Signal(object)
    open_folder = Signal(object)

    def __init__(self, covers, empty: str, menu=(), folder: bool = True):
        """menu 是右鍵選單多出來的項目 [(文字, 函式)]，或是給 rec、回傳這種清單的函式；folder=False 不顯示開資料夾（搜尋結果還沒有資料夾）。"""
        super().__init__(172, 300, empty)
        self.covers = covers
        self._menu, self._folder = menu, folder
        self.open_text = "看章節"
        self.tip = lambda rec: rec.get("title", "")     # 滑鼠停在封面上時顯示什麼
        self._picking = False
        self._hot: tuple[int, str] = (-1, "")        # 滑鼠底下是第幾本、哪個按鈕
        self._cover = QSize(150, 200)
        self._notes = (lambda rec: "", None, None)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setItemDelegate(_CoverDelegate(self))
        self.itemActivated.connect(lambda it: self.open_comic.emit(it.data(Qt.UserRole)))
        covers.ready.connect(self._on_cover)        # 要接到自己的函式：關掉視窗時 Qt 才會一起斷開，接 lambda 不會

    def _on_cover(self, _url: str) -> None:
        self.viewport().update()

    def resizeEvent(self, e):
        w = self.width() - 14                       # 固定預留捲軸寬度
        cell = w // max(2, w // self._min_w)
        self._cover = QSize(cell - GAP, (cell - GAP) * 4 // 3)       # 網站的封面幾乎都是 3:4
        self._row_h = self._cover.height() + 78
        self.setGridSize(QSize(cell, self._row_h))
        super(_Grid, self).resizeEvent(e)

    # ---------- 內容 ----------
    def fill(self, records: list[dict], sub, new=None, progress=None) -> None:
        """
        sub(rec) 是標題下方的小字；new(rec) 是新話數；progress(rec) 是抓到幾成，抓完了回 None。
        重填後保留原本的選取。
        """
        picked = {record_id(r) for r in self.picked()}
        self._notes = (sub, new, progress)
        self._hot = (-1, "")
        self.clear()
        for rec in records:
            item = QListWidgetItem(rec.get("title", ""))
            item.setData(Qt.UserRole, rec)
            self.addItem(item)
            if record_id(rec) in picked:
                item.setSelected(True)
        self.relabel()

    def relabel(self) -> None:
        """只更新小字、新話標示與進度，不動順序和選取。"""
        sub, new, progress = self._notes
        for i in range(self.count()):
            item = self.item(i)
            rec = item.data(Qt.UserRole)
            for role, value in ((SUB_ROLE, sub(rec)), (NEW_ROLE, new(rec) if new else 0),
                                (PROGRESS_ROLE, progress(rec) if progress else None)):
                if item.data(role) != value:
                    item.setData(role, value)

    def current(self) -> dict | None:
        items = self.selectedItems()
        return items[0].data(Qt.UserRole) if items else None

    # ---------- 一次選很多本 ----------
    def set_picking(self, on: bool) -> None:
        """管理模式：點一下就選、再點一下取消，封面左上角有勾選圈；不會打開漫畫。"""
        self._picking = on
        self.clearSelection()
        self.setSelectionMode(QAbstractItemView.MultiSelection if on else QAbstractItemView.SingleSelection)
        self._set_hot((-1, ""))
        self.viewport().update()

    def picked(self) -> list[dict]:
        return [it.data(Qt.UserRole) for it in self.selectedItems()]

    # ---------- 封面上的按鈕 ----------
    def cover_rect(self, cell: QRect) -> QRect:
        return QRect(QPoint(cell.left() + GAP // 2, cell.top() + 12), self._cover)

    def in_view(self) -> list[dict]:
        """目前看得到的那幾本。"""
        view = self.viewport().rect()
        return [it.data(Qt.UserRole) for it in (self.item(i) for i in range(self.count()))
                if self.visualItemRect(it).intersects(view)]

    def action_rects(self, cover: QRect) -> dict[str, QRect]:
        bar = cover.adjusted(8, 0, -8, -8)
        bar.setTop(bar.bottom() - 37)
        if not self._folder:
            return {"open": bar}
        folder = QRect(bar.right() - 37, bar.top(), 38, 38)
        return {"open": QRect(bar.left(), bar.top(), bar.width() - 44, 38), "folder": folder}

    def _what(self, pos: QPoint) -> tuple[int, str]:
        index = self.indexAt(pos)
        if not index.isValid():
            return -1, ""
        if self._picking:
            return index.row(), ""
        cover = self.cover_rect(self.visualRect(index)).translated(0, -LIFT)
        for name, r in self.action_rects(cover).items():
            if r.contains(pos):
                return index.row(), name
        return index.row(), ""

    def _set_hot(self, hot: tuple[int, str]) -> None:
        if hot != self._hot:
            self._hot = hot
            self.viewport().setCursor(Qt.PointingHandCursor if hot[1] else Qt.ArrowCursor)
            self.viewport().update()

    def viewportEvent(self, e):
        if e.type() == QEvent.Leave:
            self._set_hot((-1, ""))
        if e.type() == QEvent.ToolTip:              # 說明是背景慢慢補的，要顯示時才問
            index = self.indexAt(e.pos())
            text = self.tip(index.data(Qt.UserRole)) if index.isValid() else ""
            QToolTip.showText(e.globalPos(), text, self.viewport(), self.visualRect(index)) if text else QToolTip.hideText()
            return True
        return super().viewportEvent(e)

    def mouseMoveEvent(self, e):
        self._set_hot(self._what(e.position().toPoint()))
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        row, name = self._what(e.position().toPoint())
        if name and e.button() == Qt.LeftButton and self.item(row).isSelected():
            rec = self.item(row).data(Qt.UserRole)
            (self.open_comic if name == "open" else self.open_folder).emit(rec)

    def mouseDoubleClickEvent(self, e):
        if not self._picking and not self._what(e.position().toPoint())[1]:     # 按鈕上連點兩下，不要再多開一次
            super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        if self._picking and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            return
        super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        rec = self.current()
        if rec is None or self._picking:
            return
        menu = QMenu(self)
        folder = [("開啟資料夾", lambda: self.open_folder.emit(rec))] if self._folder else []
        for text, slot in ((self.open_text, lambda: self.open_comic.emit(rec)), *folder,
                           *(self._menu(rec) if callable(self._menu) else self._menu)):
            if not text:
                menu.addSeparator()
                continue
            menu.addAction(tr(text)).triggered.connect(lambda _=False, s=slot: s())
        at = e.globalPos() if e.reason() == e.Reason.Mouse else self.viewport().mapToGlobal(
            self.visualItemRect(self.selectedItems()[0]).center())
        menu.exec(at)
        menu.deleteLater()


LIFT = 5        # 滑鼠移上去時封面往上浮幾點


class _CoverDelegate(_CellDelegate):
    def paint(self, p: QPainter, opt, index):
        wall: CoverWall = self.parent()
        t = theme.color
        rec = index.data(Qt.UserRole) or {}
        dpr = wall.devicePixelRatioF()
        hot = wall._hot[0] == index.row()
        cover = wall.cover_rect(opt.rect)
        base = QRect(cover)
        if hot:
            cover.translate(0, -LIFT)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        blur, alpha, drop = (18, 110, 8) if hot else (9, 70, 2)
        p.drawPixmap(cover.topLeft() - QPoint(blur, blur - drop), theme.shadow(cover.size(), 10, blur, alpha, dpr))
        p.drawPixmap(cover.topLeft(), wall.covers.pixmap(record_id(rec), index.data() or "", cover.size(), dpr, 10))
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(cover), 10, 10)
        part = index.data(PROGRESS_ROLE)
        if part is not None:
            p.save()
            p.setClipPath(clip)
            bar = QRectF(cover.left(), cover.bottom() - 5, cover.width(), 6)
            p.fillRect(bar, QColor(20, 24, 31, 150))
            bar.setWidth(cover.width() * max(0.0, min(1.0, part)))
            p.fillRect(bar, QColor("#63b7ee"))
            p.restore()
        if wall._picking:
            self._check(p, cover, bool(opt.state & QStyle.State_Selected))
        elif hot:
            self._actions(p, wall, cover, opt.font)
        if opt.state & QStyle.State_Selected:
            p.setPen(QPen(t("accent"), 2.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(cover).adjusted(-3, -3, 3, 3), 12, 12)
        if fresh := index.data(NEW_ROLE):
            self._badge(p, opt.font, cover, fresh if isinstance(fresh, str)
                        else tr("新 {n} 話", n=fresh) if fresh < 100 else tr("新 99+ 話"))
        font = QFont(opt.font)
        font.setPixelSize(15)
        font.setBold(True)
        fm = QFontMetrics(font)
        p.setFont(font)
        p.setPen(t("ink"))
        y = base.bottom() + 10
        p.drawText(QRect(base.left(), y, base.width(), fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(index.data() or "", Qt.ElideRight, base.width()))
        font.setPixelSize(13)
        font.setBold(False)
        p.setFont(font)
        p.setPen(t("muted"))
        p.drawText(QRect(base.left(), y + fm.height() + 1, base.width(), 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(font).elidedText(index.data(SUB_ROLE) or "", Qt.ElideRight, base.width()))
        p.restore()

    @staticmethod
    def _actions(p: QPainter, wall: CoverWall, cover: QRect, base: QFont) -> None:
        rects = wall.action_rects(cover)
        for name, r in rects.items():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#d9ebf8" if wall._hot[1] == name else "#ffffff"))
            p.drawRoundedRect(QRectF(r), 8, 8)
        font = QFont(base)
        font.setPixelSize(14)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#14181f"))
        p.drawText(rects["open"], Qt.AlignCenter, tr(wall.open_text))
        if "folder" in rects:
            p.drawPixmap(rects["folder"].center() - QPoint(9, 9), theme.pixmap("folder", "#14181f", 20))

    @staticmethod
    def _check(p: QPainter, cover: QRect, on: bool) -> None:
        c = QPoint(cover.left() + 22, cover.top() + 22)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.setBrush(theme.color("accent") if on else QColor(20, 24, 31, 120))
        p.drawEllipse(c, 13, 13)
        if on:
            p.setPen(QPen(theme.color("on_accent"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([c + QPoint(-6, 0), c + QPoint(-2, 4), c + QPoint(6, -4)])

    @staticmethod
    def _badge(p: QPainter, base: QFont, cover: QRect, text: str) -> None:
        font = QFont(base)
        font.setPixelSize(12)
        font.setBold(True)
        w = QFontMetrics(font).horizontalAdvance(text) + 18
        r = QRectF(cover.right() - w - 8, cover.top() + 9, w, 24)
        p.save()
        p.setFont(font)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.color("accent"))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(theme.color("on_accent"))
        p.drawText(r, Qt.AlignCenter, text)
        p.restore()


class Hero(QWidget):
    """漫畫頁最上面：背景是模糊放大的封面，所以每部漫畫的顏色都不一樣。文字一律用白色，不分深淺。"""

    def __init__(self, covers, bookmark, folder, close, switch=None, intro=None):
        super().__init__()
        self.setObjectName("hero")
        self.covers = covers
        self._comic = ("", "")
        self._size = QSize()
        self.cover = QLabel()
        self.title = label("", "heroTitle")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info = label("")
        self.info.setWordWrap(True)
        self.intro = IntroLine()
        if intro:
            self.intro.clicked.connect(intro)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.progress = ElidedLabel("")
        self.bookmark_btn = button("加入書籤", bookmark, icon="bookmark", name="heroMain")
        close_btn = button("", close, icon="close", name="hero", tip="關閉")
        close_btn.setFixedSize(42, 42)
        folder_btn = button("開啟資料夾", folder, icon="folder", name="hero")

        prog = QHBoxLayout()
        prog.setSpacing(12)
        prog.addWidget(self.bar, 0, Qt.AlignVCenter)
        prog.addWidget(self.progress, 1)
        acts = QHBoxLayout()
        acts.setSpacing(10)
        acts.addWidget(self.bookmark_btn)
        acts.addWidget(folder_btn)
        self.switch_btn = button("換網站", switch, icon="sites", name="hero", tip="改從別的網站追這部漫畫") if switch else None
        if self.switch_btn:
            acts.addWidget(self.switch_btn)
        acts.addStretch()
        text = QVBoxLayout()
        text.setSpacing(7)
        text.addStretch()
        text.addWidget(self.title)
        text.addWidget(self.info)
        text.addWidget(self.intro)
        text.addLayout(prog)
        text.addSpacing(5)
        text.addLayout(acts)
        self._row = QHBoxLayout(self)
        self._row.setSpacing(26)
        self._row.addWidget(self.cover, 0, Qt.AlignBottom)
        self._row.addLayout(text, 1)
        self._row.addWidget(close_btn, 0, Qt.AlignTop)
        self.fit(740)

    def fit(self, window_height: int, window_width: int = 1180) -> None:
        """視窗矮的時候封面縮小，位置留給章節；窄的時候「換網站」只留圖示（滑鼠停留有說明）。"""
        if self.switch_btn:
            put(self.switch_btn, "換網站" if window_width >= 1000 else "")
        size = QSize(168, 224) if window_height >= 780 else QSize(126, 168)
        if size != self._size:
            self._size = size
            big = size.width() > 150
            self.cover.setFixedSize(size)
            self.bar.setFixedWidth(240 if big else 150)
            self.intro.set_lines(2 if big else 1)
            self._row.setContentsMargins(32, 26 if big else 18, 26, 26 if big else 18)
            self._restyle()
            self.show_cover()

    def _restyle(self) -> None:
        big = self._size.width() > 150
        long = len(self._comic[1]) > (18 if big else 24)
        self.title.setStyleSheet(f"font-size: {(24 if long else 32) if big else (20 if long else 26)}px;")

    def set_comic(self, url: str, title: str) -> None:
        self._comic = (url, title)
        self.title.setText(title)
        self._restyle()
        self.show_cover()

    def show_cover(self) -> None:
        self.cover.setPixmap(self.covers.pixmap(*self._comic, self._size, self.devicePixelRatioF(), 10))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        back = self.covers.backdrop(*self._comic)
        size = back.size().scaled(self.size(), Qt.KeepAspectRatioByExpanding)
        p.drawPixmap(QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                           size.width(), size.height()), back)
        p.fillRect(self.rect(), QColor(16, 19, 25, 158))
