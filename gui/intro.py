"""gui/intro.py — 漫畫說明：橫幅上的一兩行，按下去看全部"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import QDialog, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from core.i18n import tr
from gui import lang
from gui.widgets import button, label, put, scroll_area


class IntroLine(QWidget):
    """只顯示前一兩行，放不下就用「…」；按一下（或按 Enter）看全部。沒有說明時整個不佔位置。"""
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self._text, self._lines = "", 1
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        lang.bind(self, "setToolTip", "看全部說明")
        self.hide()

    def set_text(self, text: str) -> None:
        self._text = " ".join(text.split())
        self.setAccessibleName(self._text)
        self.setVisible(bool(text))
        self.update()

    def text(self) -> str:
        return self._text

    def set_lines(self, n: int) -> None:
        self._lines = n
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        return QSize(200, self.fontMetrics().lineSpacing() * self._lines + 2)

    minimumSizeHint = lambda self: QSize(80, self.sizeHint().height())      # noqa: E731

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(QColor(255, 255, 255, 255 if self.underMouse() or self.hasFocus() else 205))
        fm: QFontMetrics = self.fontMetrics()
        layout = QTextLayout(self._text, self.font())
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        layout.beginLayout()
        for i in range(self._lines):
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(self.width())
            y = i * fm.lineSpacing()
            rest = self._text[line.textStart():]
            if i == self._lines - 1 and line.textLength() < len(rest):
                p.drawText(QPointF(0, y + fm.ascent()), fm.elidedText(rest, Qt.ElideRight, self.width()))
            else:
                p.drawText(QPointF(0, y + fm.ascent()), rest[:line.textLength()].rstrip())
        layout.endLayout()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class IntroDialog(QDialog):
    """看全部。answer 是使用者按了什麼："again" 重新抓，"remove" 拿掉，空字串是關閉。"""

    def __init__(self, parent, title: str, text: str, site: str, by_name: bool):
        super().__init__(parent)
        self.answer = ""
        lang.bind(self, "setWindowTitle", "漫畫說明")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 16, 14)
        v.setSpacing(12)
        head = label("", "h1")
        head.setText(title)
        head.setWordWrap(True)
        v.addWidget(head)
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setContentsMargins(0, 0, 10, 0)
        self.words = label("")
        self.words.setText(text)
        self.words.setWordWrap(True)
        self.words.setTextInteractionFlags(Qt.TextSelectableByMouse)
        inner.addWidget(self.words)
        inner.addStretch()
        v.addWidget(scroll_area(body, inner), 1)
        self.note = label("", "muted")
        self.note.setWordWrap(True)
        if by_name:
            put(self.note, "這段是照名稱在 {site} 找到的。如果不是同一部，請按「拿掉」。", site=site)
        elif site:
            put(self.note, "來自 {site}", site=site)
        v.addWidget(self.note)
        row = QHBoxLayout()
        row.addWidget(button("重新抓", lambda: self._leave("again"), name="text"))
        row.addWidget(button("拿掉", lambda: self._leave("remove"), name="text", tip="拿掉這段說明，以後也不會自動再抓"))
        row.addStretch()
        close = button("關閉", self.reject, name="primary")
        close.setDefault(True)
        row.addWidget(close)
        v.addLayout(row)
        width = min(620, parent.width() - 60)
        self.resize(width, min(self.words.heightForWidth(width - 60) + 190, 520, parent.height() - 60))     # 文字短就矮一點

    def _leave(self, answer: str) -> None:
        self.answer = answer
        self.accept()


def tip(title: str, text: str) -> str:
    """滑鼠停在書架封面上時顯示的內容。"""
    short = text if len(text) <= 260 else text[:260].rstrip() + "…"
    return f"<b>{escape(title)}</b><br>{escape(short)}".replace("\n", "<br>") if text else escape(title)
