"""gui/update_dialog.py — 一鍵更新的小視窗：下載進度、取消；準備好就關掉程式，交給 core/updater.py 換成新版"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QVBoxLayout

from core import updater
from core.i18n import tr
from core.proxy import GITHUB
from gui import lang
from gui.widgets import ElidedLabel, button, label, put

HELPER_WAIT = 30        # 等 helper 起來，最多幾秒。起不來就不關程式，免得關了之後什麼都沒有


class UpdateDialog(QDialog):
    """打開就開始下載。準備好、helper 也起來了才 accept()，由主視窗關掉程式。"""

    def __init__(self, win, latest: int):
        super().__init__(win)
        self.win = win
        self.setMinimumWidth(460)
        lang.bind(self, "setWindowTitle", "更新到 v{n}", n=latest)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(12)
        note = label("下載完會自己關掉、換成新版，再重新打開。書架、書籤、設定和漫畫都不會動，正在抓的會接著抓。")
        note.setWordWrap(True)
        v.addWidget(note)
        self.bar = QProgressBar()
        self.bar.setObjectName("big")
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        v.addWidget(self.bar)
        self.hint = ElidedLabel("", "muted")
        put(self.hint, "正在問 GitHub…")
        v.addWidget(self.hint)
        foot = QHBoxLayout()
        foot.addWidget(button("看這版改了什麼", win._open_download_page, name="link"))
        foot.addStretch()
        self.cancel_btn = button("取消", self.reject)
        foot.addWidget(self.cancel_btn)
        v.addLayout(foot)

        self.job = updater.Updater(win.base_dir, win.proxies.route(GITHUB))
        self.job.progress.connect(self._on_progress, Qt.QueuedConnection)
        self.job.failed.connect(self._on_failed, Qt.QueuedConnection)
        self.job.ready.connect(self._on_ready, Qt.QueuedConnection)
        self._wait = QTimer(self, interval=100)
        self._wait.timeout.connect(self._look_for_helper)
        self._until = 0.0
        self.job.start()

    def _on_progress(self, have: int, total: int) -> None:
        self.bar.setRange(0, total)
        self.bar.setValue(have)
        put(self.hint, "已下載 {have} / {total} MB", have=f"{have / 1e6:.1f}", total=f"{total / 1e6:.1f}")

    def _on_ready(self) -> None:
        self.job.wait()
        self.bar.setRange(0, 0)
        put(self.hint, "準備換成新版…")
        self.cancel_btn.setEnabled(False)
        self._until = time.monotonic() + HELPER_WAIT
        try:
            self._helper = updater.hand_over(self.win.base_dir)
        except OSError as exc:
            self._on_failed(tr("新版打不開，可能被防毒軟體擋住") + f"\n{exc}")
            return
        self._wait.start()

    def _look_for_helper(self) -> None:
        if updater.helper_is_up(self.win.base_dir):
            self._wait.stop()
            self.accept()
        elif self._helper.poll() is not None or time.monotonic() > self._until:
            self._wait.stop()
            if self._helper.poll() is None:
                self._helper.kill()
            self._on_failed(tr("新版打不開，可能被防毒軟體擋住"))

    def _on_failed(self, why: str) -> None:
        self.job.wait()
        updater.clean(self.win.base_dir)
        self.why = why
        super().reject()

    why = ""

    def reject(self) -> None:
        if not self.cancel_btn.isEnabled():         # helper 已經接手，不能中途反悔
            return
        self.job.cancel.set()
        for s in (self.job.progress, self.job.failed, self.job.ready):
            s.disconnect()
        self.win._keep_until_done(self.job)
        super().reject()
