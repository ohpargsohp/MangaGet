"""gui/widgets.py — 可重用的小元件：文字、按鈕、開關、數字調整、章節格。書架在 shelf.py，任務卡在 task_cards.py"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QWidget,
)

from core.i18n import tr
from core.planner import ENOUGH
from gui import theme
from gui.lang import bind

STATUS_ROLE = Qt.UserRole + 1     # 章節格："done" / "some" / "typo"（網站打錯號碼） / ""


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


def note(text: str = "", /, **args) -> QLabel:
    w = label("", "muted")
    if text:
        put(w, text, **args)
    w.setWordWrap(True)         # 英文比較長；不換行會把整頁撐寬，右邊的按鈕就看不到
    return w


ICON_TINT = {"primary": "on_accent", "soft": "accent_ink", "link": "accent_ink", "heroMain": "#1170b4", "hero": "#ffffff"}


class _Seg(QPushButton):
    """choices() 裡的按鈕。選到的會變粗體，寬度一律照粗體算，否則英文的頭尾會被切掉。"""

    def sizeHint(self):
        s = super().sizeHint()
        bold, now = QFont(self.font()), QFont(self.font())
        bold.setBold(True)
        now.setBold(False)
        extra = QFontMetrics(bold).horizontalAdvance(self.text()) - QFontMetrics(now).horizontalAdvance(self.text())
        s.setWidth(s.width() + max(0, extra) + 2)
        return s

    minimumSizeHint = sizeHint


def button(text: str, slot, *, icon: str = "", name: str = "", tip: str = "") -> QPushButton:
    b = _Seg() if name == "seg" else QPushButton()
    if text:
        put(b, text)
    if name:
        b.setObjectName(name)
    if icon:
        theme.set_icon(b, icon, ICON_TINT.get(name, "quiet"))
    if tip:
        put_tip(b, tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)      # 用鍵盤才會出現焦點框，滑鼠點擊不會
    b.clicked.connect(lambda _=False: slot())
    return b


RATES = {"fast": ("快", "ok"), "fine": ("普通", ""), "slow": ("慢", "warn"), "few": ("還不夠準", ""), "told": ("要慢慢來", "")}


def rate_label(rate) -> QLabel:
    """一個網站快不快（core.planner.Rate）：一句話，快的綠色、慢的橘色。"""
    tone = RATES[rate.level][1]
    w = label("", "status")
    if rate.level == "told":
        put(w, "規定每頁隔 {n} 秒", n=f"{rate.seconds:g}")
    elif rate.level == "few":
        put(w, "抓滿 {all} 話才能評價，現在 {n} 話", all=ENOUGH, n=rate.chapters)
        w.setObjectName("muted")
    else:
        put(w, {"fast": "快　一張圖 {s} 秒", "fine": "普通　一張圖 {s} 秒", "slow": "慢　一張圖 {s} 秒"}[rate.level], s=f"{rate.seconds:.2f}")
    put_tip(w, "平均一張圖幾秒，以一話 20 張來算，看這台電腦最近抓的話。網路、同時抓幾張不一樣，數字就會變")
    set_look(w, "tone", tone)
    return w


def set_look(widget, name: str, value: str) -> None:
    """改樣式表用的屬性（例如 tone="ok"），並讓樣式重新套用。"""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def restyle(widget, name: str) -> None:
    """換成另一種樣式（objectName），例如把選中的按鈕換成 "soft"。"""
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def tray(*widgets, name: str = "tray") -> QFrame:
    """把幾個相關的小按鈕放進同一個底色的托盤裡。"""
    f = QFrame()
    f.setObjectName(name)
    h = QHBoxLayout(f)
    h.setContentsMargins(3, 3, 3, 3)
    h.setSpacing(3)
    for w in widgets:
        h.addWidget(w)
    return f


def choices(options, current, on_pick, name: str = "tray") -> QFrame:
    """一排只能選一個的按鈕。options 是 [(值, 文字)]；目前的按鈕清單在回傳元件的 .buttons。"""
    buttons = []
    for value, text in options:
        b = button(text, lambda v=value: on_pick(v), name="seg")
        b.setCheckable(True)
        b.setChecked(value == current)
        buttons.append(b)
    f = tray(*buttons, name=name)
    group = QButtonGroup(f)
    for b in buttons:
        group.addButton(b)
    f.buttons = buttons
    return f


def stepper(value: int, on_change, low: int = 1, high: int = 8, zero: str = "") -> QFrame:
    """「− 數字 +」，數值夾在 low～high；按住不放就一直加減。zero：0 的時候顯示什麼字。"""
    now = [value]
    num = label("", "h2")
    num.setAlignment(Qt.AlignCenter)
    num.setFixedWidth(64 if zero else 26)

    def show(n: int) -> None:
        now[0] = n
        put(num, zero if zero and not n else "{n}", **({} if zero and not n else {"n": n}))
        minus.setEnabled(n > low)
        plus.setEnabled(n < high)

    def step(delta: int) -> None:
        n = max(low, min(high, now[0] + delta))
        show(n)
        on_change(n)
    minus = button("−", lambda: step(-1), name="step", tip="減少")
    plus = button("+", lambda: step(1), name="step", tip="增加")
    for b in (minus, plus):
        b.setAutoRepeat(True)
        b.setAutoRepeatDelay(400)
        b.setAutoRepeatInterval(90)
    show(value)
    f = tray(minus, num, plus)
    f.layout().setSpacing(0)
    return f


EDGE = 24         # 內容右邊留多寬；左邊是頁面邊界 22 + 10，右邊是 8 + 24，兩邊一樣


def scroll_area(body: QWidget, layout) -> QScrollArea:
    """可捲動的內容。捲軸出現時從右邊的留白扣，內容寬度不變，才會一直跟標題列對齊。"""
    body.setObjectName("scrollBody")
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(body)
    m = layout.contentsMargins()

    def fit(_low: int, high: int) -> None:
        layout.setContentsMargins(m.left(), m.top(), EDGE - (12 if high else 0), m.bottom())
    area.verticalScrollBar().rangeChanged.connect(fit)
    fit(0, 0)
    return area


class Toggle(QAbstractButton):
    """滑動開關。"""

    def __init__(self, on: bool, on_change, tip: str = ""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedSize(52, 34)
        if tip:
            bind(self, "setAccessibleName", tip)
        self._at = float(on)            # 圓鈕的位置：0 在左、1 在右
        self._slide = QVariantAnimation(self, duration=130, easingCurve=QEasingCurve(QEasingCurve.OutCubic))
        self._slide.valueChanged.connect(self._move_to)
        self.toggled.connect(self._run)
        self.clicked.connect(lambda now: on_change(now))

    def _run(self, on: bool) -> None:
        self._slide.stop()
        self._slide.setStartValue(self._at)
        self._slide.setEndValue(float(on))
        self._slide.start()

    def _move_to(self, at) -> None:
        self._at = float(at)
        self.update()

    def paintEvent(self, _e):
        t = theme.color
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        body = QRectF(2, 3, 48, 28)
        p.setPen(QPen(t("accent"), 1.5) if self.hasFocus() else Qt.NoPen)
        if self.hasFocus():
            p.drawRoundedRect(QRectF(0.75, 1.75, 50.5, 30.5), 15, 15)
        p.setPen(Qt.NoPen)
        p.setBrush(t("accent" if self.isChecked() else "hover"))
        p.drawRoundedRect(body, 14, 14)
        p.setBrush(t("on_accent" if self.isChecked() else "surface"))
        p.drawEllipse(QRectF(5 + 20 * self._at, 6, 22, 22))


class NavButton(QPushButton):
    """側欄按鈕：文字靠左，數量靠右。"""

    def __init__(self, icon: str):
        super().__init__()
        self.count = 0
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        theme.set_icon(self, icon, "side_ink", 20)

    def show_text(self, text: str, count: int = 0) -> None:
        self.count = count
        self.setText("  " + text)
        self.setAccessibleName(text + (tr("（{n}）", n=count) if count else ""))
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count:
            p = QPainter(self)
            font = QFont(self.font())
            font.setPixelSize(12)
            font.setBold(True)
            p.setFont(font)
            p.setPen(theme.color("accent_ink"))
            p.drawText(self.rect().adjusted(0, 0, -14, 0), Qt.AlignRight | Qt.AlignVCenter, str(self.count))


class UrlBar(QFrame):
    """貼網址、打名稱的那一條：圖示、輸入框、按鈕合成一體，點進去整條的框會變色。"""

    def __init__(self, go: QPushButton):
        super().__init__()
        self.setObjectName("urlbar")
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 6, 6, 6)
        h.setSpacing(8)
        self._icon = QLabel()
        self.edit = QLineEdit()
        self.edit.setClearButtonEnabled(True)
        self.edit.installEventFilter(self)
        self.retint()
        h.addWidget(self._icon)
        h.addWidget(self.edit, 1)
        h.addWidget(go)

    def retint(self) -> None:
        self._icon.setPixmap(theme.pixmap("search", theme.tokens()["muted"], 20))

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.FocusIn, QEvent.FocusOut):
            set_look(self, "focus", "true" if e.type() == QEvent.FocusIn else "false")
        return super().eventFilter(obj, e)


class Toast(QFrame):
    """視窗下方浮出來的一行話，帶一個「復原」。過一陣子自己消失；又做了別的事時，換成新的那一句。"""

    def __init__(self, parent: QWidget, seconds: int = 15):
        super().__init__(parent)
        self.setObjectName("toast")
        self._undo = None
        self._timer = QTimer(self, singleShot=True, interval=seconds * 1000)
        self._timer.timeout.connect(self.hide)
        h = QHBoxLayout(self)
        h.setContentsMargins(18, 10, 10, 10)
        h.setSpacing(14)
        self.words = label("")
        self.btn = button("復原", self._on_undo, name="toastBtn")
        h.addWidget(self.words)
        h.addWidget(self.btn)
        self.hide()

    def say(self, text: str, undo=None, **args) -> None:
        put(self.words, text, **args)
        self._undo = undo
        self.btn.setVisible(undo is not None)
        self.show()
        self.place()
        self.raise_()
        self._timer.start()

    def _on_undo(self) -> None:
        undo, self._undo = self._undo, None
        self.hide()
        if undo:
            undo()

    def place(self) -> None:
        """放在上層元件的中間偏下。"""
        self.adjustSize()
        box = self.parentWidget().rect()
        self.move((box.width() - self.width()) // 2, box.height() - self.height() - 26)


class ElidedLabel(QLabel):
    """放不下就用「…」收尾的單行文字，滑鼠停留可看全文。裡面常常是網站寫的漫畫名，一律當成純文字。"""

    def __init__(self, text: str = "", name: str = ""):
        super().__init__()
        self._full = ""
        self.setTextFormat(Qt.PlainText)
        if name:
            self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.set_full(text)

    def set_full(self, text: str) -> None:
        if text != self._full:
            self._full = text
            # 提示框會自己猜是不是 HTML，所以要先轉好；太長的當成 HTML 才會自動換行
            self.setToolTip(f"<span>{escape(text)}</span>" if "<" in text or len(text) > 100 else text)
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

    def set_empty(self, text: str) -> None:
        """沒有內容時顯示的提示（中文原文，畫的時候才翻譯）。"""
        if text != self._empty:
            self._empty = text
            self.viewport().update()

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
        super().__init__(128, 50, "")
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setItemDelegate(_ChapterDelegate(self))


class _ChapterDelegate(_CellDelegate):
    """還沒抓的最亮，抓過的淡掉並打勾，選到的整格上色。"""

    def paint(self, p: QPainter, opt, index):
        t = theme.color
        r = QRectF(opt.rect).adjusted(4, 4, -4, -4)
        selected = bool(opt.state & QStyle.State_Selected)
        hover = bool(opt.state & QStyle.State_MouseOver)
        status = index.data(STATUS_ROLE)
        done = status == "done"
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(t("accent" if selected else "cell_done" if done else "cell"))
        edge = "accent" if selected or hover else "cell_done" if done else "cell_line"
        p.setPen(QPen(t(edge), 1))
        p.drawRoundedRect(r, 9, 9)
        text_r = r.adjusted(12, 0, -10, 0)
        if status:
            text_r.setRight(r.right() - 28)
            c = QPoint(int(r.right() - 16), int(r.center().y()) + 1)
            p.setPen(QPen(t("on_accent" if selected else "ok" if done else "warn"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            if done:
                p.drawPolyline([c + QPoint(-5, -1), c + QPoint(-1, 3), c + QPoint(5, -5)])
            else:
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c + QPoint(0, -1), 4, 4)
        p.setPen(t("on_accent" if selected else "cell_done_ink" if done or status == "typo" else "ink"))
        if selected:
            font = QFont(opt.font)
            font.setBold(True)
            p.setFont(font)
        text = p.fontMetrics().elidedText(index.data() or "", Qt.ElideRight, int(text_r.width()))
        p.drawText(text_r, Qt.AlignVCenter | Qt.AlignLeft, text)
        p.restore()
