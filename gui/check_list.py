"""gui/check_list.py — 可以打勾的清單，和用它做的小視窗（從硬碟加入、幫書架找網站、抓新話）"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from gui import lang
from gui.widgets import ElidedLabel, button, label


class CheckList(QListWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("pickList")
        self.setSpacing(2)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)     # 名稱太長就省略中間，後面的話數才看得到
        self.itemChanged.connect(lambda _it: self.changed.emit())
        self.itemActivated.connect(self._flip)

    def add(self, text: str, data, tip: str = "", on: bool = False, can: bool = True) -> None:
        """can=False 只列出來給人看，不能打勾。"""
        it = QListWidgetItem(text)
        it.setData(Qt.UserRole, data)
        it.setToolTip(tip or text)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable if can else Qt.ItemIsEnabled)
        if can:
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.blockSignals(True)
        self.addItem(it)
        self.blockSignals(False)
        self.changed.emit()

    def _items(self) -> list[QListWidgetItem]:
        """可以打勾的。"""
        return [it for i in range(self.count()) if (it := self.item(i)).flags() & Qt.ItemIsUserCheckable]

    def chosen(self) -> list:
        return [it.data(Qt.UserRole) for it in self._items() if it.checkState() == Qt.Checked]

    def possible(self) -> int:
        return len(self._items())

    @staticmethod
    def _flip(it: QListWidgetItem) -> None:
        if it.flags() & Qt.ItemIsUserCheckable:
            it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def toggle_all(self) -> None:
        want = Qt.Unchecked if len(self.chosen()) == self.possible() else Qt.Checked
        self.blockSignals(True)
        for it in self._items():
            it.setCheckState(want)
        self.blockSignals(False)
        self.viewport().update()
        self.changed.emit()


class PickDialog(QDialog):
    """上面一句說明、中間清單、下面一行狀態和按鈕。子類別自己填清單，並在 refresh() 更新狀態。"""

    def __init__(self, win, title: str, note: str, ok: str):
        super().__init__(win)
        self.win = win
        self.resize(min(640, win.width() - 40), min(600, win.height() - 40))
        lang.bind(self, "setWindowTitle", title)
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(16, 16, 16, 14)
        self.column.setSpacing(10)
        self.note = label(note, "muted")
        self.note.setWordWrap(True)
        self.column.addWidget(self.note)
        self.head = QHBoxLayout()
        self.where = ElidedLabel("", "h2")
        self.head.addWidget(self.where, 1)
        self.list = CheckList()
        self.all_btn = button("全選", self.list.toggle_all, name="link")
        self.head.addWidget(self.all_btn)
        self.column.addLayout(self.head)
        self.column.addWidget(self.list, 1)
        self.foot = QHBoxLayout()
        self.hint = ElidedLabel("", "muted")
        self.foot.addWidget(self.hint, 1)
        self.foot.addWidget(button("取消", self.reject))
        self.ok_btn = button(ok, self.accept, name="primary")
        self.foot.addWidget(self.ok_btn)
        self.column.addLayout(self.foot)
        for b in self.findChildren(QPushButton):        # 按 Enter 是確定，不是全選或取消
            b.setAutoDefault(b is self.ok_btn)
        self.ok_btn.setDefault(True)
        self.list.setFocus()
        self.list.changed.connect(self.refresh)

    def chosen(self) -> list:
        return self.list.chosen()

    def refresh(self) -> None:
        self.all_btn.setEnabled(self.list.possible() > 0)
        self.ok_btn.setEnabled(bool(self.chosen()))
