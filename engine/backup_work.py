"""
engine/backup_work.py — 書架備份：每天自動留一份、拿掉很多部之前多留一份、還原。怎麼存在 core/backup.py

沒有開視窗的那一種也會自動留；還原只有使用者能在視窗的「設定」頁按。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer

from core.backup import HISTORY, MANY, MARKS, SHELF, UPDATES, Backups, read
from core.i18n import tr

LOOK_EVERY = 3600_000           # 一直開著的話，隔多久看一次是不是換天了


class BackupWork:
    """引擎的一部分，只是分檔寫。"""

    def _setup_backup(self) -> None:
        self.backups = Backups(self.base_dir, self._log)
        self.shelf.before_drop = lambda n: self.backups.before() if n >= MANY else None
        self._backup_timer = QTimer(self, interval=LOOK_EVERY)
        self._backup_timer.timeout.connect(self.backups.daily)
        self._backup_timer.start()
        self.backups.daily()

    def _clear_history(self) -> None:
        """清空下載歷史，備份裡的也一起清。"""
        self.history.clear()
        self.backups.forget(HISTORY)

    def _restore(self, path: Path):
        """
        書架、書籤、歷史換成備份裡的樣子，回傳復原。看過哪些話只補上現在沒有的，不然這幾天抓過的又會變成新話。
        先把現在的也留一份，留不成就不還原。檔案不對丟 NotABackup，寫不進去丟 OSError。
        """
        saved = read(path)
        self.backups.make(mark="_before")
        now = self.shelf.all(), self.bookmarks.all(), self.history.all()
        added = self.updates.fill(saved.get(UPDATES, {}))

        def put(shelf: list, marks: list, history: list) -> None:
            self.shelf.put_all(shelf)
            self.bookmarks.set_all(marks)
            self.history.set_all(history)
            self.updates.save()
            self._refresh_lists()

        def undo() -> None:
            for url in added:
                self.updates.forget(url)
            put(*now)
        put(saved[SHELF], saved.get(MARKS, now[1]), saved.get(HISTORY, now[2]))
        self._log(tr("書架已還原成備份 {name}：{n} 部", name=Path(path).name, n=len(saved[SHELF])))
        return undo
