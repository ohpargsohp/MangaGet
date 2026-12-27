"""gui/ai_copy.py — 「複製設定」的小視窗：選哪個 AI 程式，就給它看得懂的寫法。內容在 core/ai_apps.py"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from core import ai_apps
from gui import lang
from gui.widgets import button, choices, label, put


class CopyDialog(QDialog):
    """要填好幾格的（DeepSeek Harness）一格一個複製按鈕，其他的整段複製。"""

    def __init__(self, win, command: list[str], ai_on: bool):
        super().__init__(win)
        self.command, self.kind = command, ""
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumWidth(min(620, win.width() - 40))
        lang.bind(self, "setWindowTitle", "複製設定")
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 14)
        v.setSpacing(12)
        self.pick = choices([(k, f.name) for k, f in ai_apps.FORMS.items()], "json", self.show_form)
        v.addWidget(self.pick, 0, Qt.AlignLeft)
        self.where = label("", "muted")
        self.where.setWordWrap(True)
        self.wrapped = [self.where]
        v.addWidget(self.where)
        self.body = QWidget()
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        v.addWidget(self.body)
        hints = QVBoxLayout()
        hints.setSpacing(3)
        for text in ("檔案裡已經有別的設定的話，只加 mangaget 這一筆，不要整份蓋掉。",
                     "寫法照各家的官方文件，還沒有一個一個實際測過。",
                     *(() if ai_on else ("也記得打開「AI」頁最上面的開關。",))):
            hint = label(text, "muted")
            hint.setWordWrap(True)
            hints.addWidget(hint)
            self.wrapped.append(hint)
        v.addLayout(hints)
        v.addStretch()
        foot = QHBoxLayout()
        self.said = label("", "muted")
        foot.addWidget(self.said)
        foot.addStretch()
        foot.addWidget(button("關閉", self.accept, name="primary"))
        v.addLayout(foot)
        self.show_form("json")

    def show_form(self, kind: str) -> None:
        self.kind = kind
        put(self.said, "")
        put(self.where, ai_apps.FORMS[kind].where)
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            old.setParent(None)
            old.deleteLater()
        for title, text in ai_apps.fields(kind, self.command):
            self.rows.addWidget(self._field(title, text))
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self._fit()

    def _fit(self) -> None:
        """會折行的說明要先算好幾行高，不然視窗會矮一截，下面的內容被切掉。"""
        margins = self.layout().contentsMargins()
        names = self.pick.sizeHint().width() + margins.left() + margins.right()         # 選項多了要跟著變寬，不然字會被切掉
        wide = max(self.width() if self.isVisible() else 0, self.minimumWidth(), names)
        for w in self.wrapped:
            w.setFixedHeight(w.heightForWidth(wide - margins.left() - margins.right()))
        self.body.layout().activate()
        self.layout().activate()
        self.resize(wide, self.layout().totalMinimumSize().height())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()                 # 樣式這時候才套上去，字高跟剛才算的不一樣

    def _field(self, title: str, text: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        if title:
            head = label(title)
            head.setMinimumWidth(70)
            h.addWidget(head)
        box = QPlainTextEdit(text.rstrip("\n"))         # 不折行：貼過去是什麼樣子，這裡就是什麼樣子；太長的可以捲
        box.setObjectName("code")
        box.setReadOnly(True)
        box.setLineWrapMode(QPlainTextEdit.NoWrap)
        box.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        box.ensurePolished()
        lines = box.blockCount()
        wide = max(map(box.fontMetrics().horizontalAdvance, text.splitlines())) > self.minimumWidth() - 250
        box.setFixedHeight(lines * box.fontMetrics().lineSpacing() + 26 + (14 if wide else 0))
        h.addWidget(box, 1)
        h.addWidget(button("複製", lambda: self._copy(text), name="soft"), 0, Qt.AlignTop)
        return w

    def _copy(self, text: str) -> None:
        QApplication.clipboard().setText(text)
        put(self.said, "複製好了")
