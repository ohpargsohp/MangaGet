"""gui/backup_dialog.py — 選一天的備份，把書架還原成那天的樣子"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from core.backup import SHELF, Backup, NotABackup, read
from core.i18n import tr
from gui import lang
from gui.widgets import button, note


class BackupDialog(QDialog):
    """選好後 path 是要還原的那一份。"""

    def __init__(self, win, backups: list[Backup]):
        super().__init__(win)
        self.path: Path | None = None
        self.resize(min(560, win.width() - 40), min(520, win.height() - 40))
        lang.bind(self, "setWindowTitle", "還原書架")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 14)
        v.setSpacing(10)
        v.addWidget(note("書架、書籤和下載歷史會變回那時候的樣子，之後才加的會不見。漫畫的檔案和設定都不會動。還原前會先把現在的也留一份。"))
        self.list = QListWidget()
        self.list.setObjectName("pickList")
        self.list.setSpacing(2)
        for b in backups:
            try:
                text = tr("{when}　書架 {n} 部", when=b.when, n=len(read(b.path)[SHELF]))
            except NotABackup:              # 壞掉的不列
                continue
            if b.before:
                text += tr("（拿掉很多部或還原之前）")
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, b.path)
            self.list.addItem(it)
        self.list.itemSelectionChanged.connect(self._refresh)
        self.list.itemDoubleClicked.connect(lambda _it: self.accept())
        v.addWidget(self.list, 1)
        foot = QHBoxLayout()
        foot.addWidget(button("選檔案…", self._pick_file, name="text"))
        foot.addStretch()
        foot.addWidget(button("取消", self.reject))
        self.ok_btn = button("還原", self.accept, name="primary")
        foot.addWidget(self.ok_btn)
        v.addLayout(foot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self._refresh()

    def _refresh(self) -> None:
        self.ok_btn.setEnabled(bool(self.list.selectedItems()))

    def accept(self) -> None:
        if self.path is None:
            if not (picked := self.list.selectedItems()):
                return
            self.path = picked[0].data(Qt.UserRole)
        super().accept()

    def _pick_file(self) -> None:
        """「另存一份」存到別處的，或別台電腦帶過來的。"""
        path, _ = QFileDialog.getOpenFileName(self, tr("選檔案…"), "", "MangaGet (*.zip)")
        if path:
            self.path = Path(path)
            self.accept()
