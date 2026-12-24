"""gui/saved.py — 書架上「硬碟裡有幾話」的數字，在背景數，不卡畫面"""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from core.chapter_store import count_saved


class _Bridge(QObject):
    counted = Signal(object)


class _Job(QRunnable):
    def __init__(self, bridge: _Bridge, folders: set[str]):
        super().__init__()
        self.bridge, self.folders = bridge, folders

    def run(self) -> None:
        found = {f: count_saved(f) for f in self.folders}
        try:
            self.bridge.counted.emit(found)
        except RuntimeError:        # 視窗已關閉
            pass


class SavedCounts(QObject):
    """主執行緒用。get() 立刻回答目前知道的數字（還沒數過回 None）；數字有變時發 changed。"""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._known: dict[str, tuple[int, int]] = {}
        self._waiting: set[str] = set()
        self._busy = False
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self._bridge = _Bridge(self)
        self._bridge.counted.connect(self._on_counted, Qt.QueuedConnection)

    def get(self, folder) -> tuple[int, int] | None:
        return self._known.get(str(folder))

    def count(self, folders) -> None:
        """重新數一次。正在數的時候先記著，數完再接著數。"""
        self._waiting.update(str(f) for f in folders)
        if self._waiting and not self._busy:
            self._busy = True
            self.pool.start(_Job(self._bridge, self._waiting))
            self._waiting = set()

    def _on_counted(self, found: dict) -> None:
        self._busy = False
        new = {**self._known, **found}
        if new != self._known:
            self._known = new
            self.changed.emit()
        self.count(())
