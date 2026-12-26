"""gui/task_cards.py — 下載任務：正在抓的放大，排隊中和已結束的縮成一行"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from core.download_manager import DownloadTask, TaskState, group_of
from core.i18n import tr
from core.site_registry import short_name
from gui.widgets import ElidedLabel, button, label, put, set_look


class TaskCard(QFrame):
    """兩種卡片共用的部分。group 固定不變；任務換區時由主視窗換一張新的卡。"""
    toggle = Signal(object)
    open_folder = Signal(object)
    move = Signal(object, int)
    remove = Signal(object)
    group = ""
    COVER, RADIUS = QSize(36, 48), 5

    def __init__(self, task: DownloadTask, covers, left=lambda task: None):
        """left(task) 回傳大約還要幾秒，說不準是 None。"""
        super().__init__()
        self.task, self.covers, self.left = task, covers, left
        self.cover = QLabel()
        self.cover.setFixedSize(self.COVER)
        self.detail = ElidedLabel("", "muted")
        self.build()
        self.refresh_cover()
        self.refresh()

    def _icon(self, icon: str, tip: str, slot):
        return button("", slot, icon=icon, name="flat", tip=tip)

    def _folder(self):
        return self._icon("folder", "開啟資料夾", lambda: self.open_folder.emit(self.task))

    def refresh_cover(self) -> None:
        self.cover.setPixmap(self.covers.pixmap(
            self.task.source_url, self.task.title, self.COVER, self.devicePixelRatioF(), self.RADIUS))


class BigCard(TaskCard):
    group = "run"
    COVER, RADIUS = QSize(90, 120), 9

    def build(self) -> None:
        self.setObjectName("card")
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(ElidedLabel(self.task.title, "bigTitle"), 1)
        site = label("", "pill")
        site.setText(short_name(self.task.cfg))         # 好幾個網站會一起抓，要看得出各自在抓誰
        head.addWidget(site, 0, Qt.AlignVCenter)
        head.addSpacing(4)
        head.addWidget(self._folder())
        head.addWidget(button("停止", lambda: self.toggle.emit(self.task)))
        self.number = label("", "bigNumber")
        self.total = label("")
        foot = QHBoxLayout()
        foot.setSpacing(5)
        foot.addWidget(self.detail, 1, Qt.AlignBottom)
        foot.addSpacing(12)
        self.time = label("", "muted")
        self.time.setContentsMargins(0, 0, 10, 4)
        foot.addWidget(self.time, 0, Qt.AlignBottom)
        foot.addWidget(self.number, 0, Qt.AlignBottom)
        foot.addWidget(self.total, 0, Qt.AlignBottom)
        self.total.setContentsMargins(0, 0, 0, 3)
        self.detail.setContentsMargins(0, 0, 0, 4)
        self.bar = QProgressBar()
        self.bar.setObjectName("big")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        body = QVBoxLayout()
        body.setSpacing(8)
        body.addLayout(head)
        body.addStretch()
        body.addLayout(foot)
        body.addWidget(self.bar)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 16, 18, 16)
        row.setSpacing(20)
        row.addWidget(self.cover)
        row.addLayout(body, 1)
        self.setFixedHeight(self.COVER.height() + 34)       # 只有一張卡時不要被撐高

    def refresh(self) -> None:
        t = self.task
        part = t.cur_done / t.cur_total if t.cur_total else 0
        self.bar.setValue(int(1000 * min(1.0, (t.done_chapters + part) / max(1, t.total_chapters))))
        self.number.setText(str(t.done_chapters))
        put(self.total, "/ {total} 話", total=t.total_chapters)
        self._show_left(self.left(t))
        if t.message:                       # 休息中、網站要求暫停
            self.detail.set_full(t.text())
        elif t.cur_total:
            self.detail.set_full(tr("正在抓 {title}，第 {done} / {total} 張",
                                    title=t.cur_chapter_title, done=t.cur_done, total=t.cur_total))
        else:
            self.detail.set_full(tr("正在抓 {title}，查詢圖片中", title=t.cur_chapter_title))


    def _show_left(self, seconds: float | None) -> None:
        self.time.setVisible(seconds is not None)
        if seconds is None:
            return
        n = round(seconds / 60)
        if n < 1:
            put(self.time, "不到 1 分鐘")
        elif n < 90:
            put(self.time, "大約還要 {n} 分鐘", n=n)
        else:
            put(self.time, "大約還要 {h} 小時 {n} 分", h=n // 60, n=n % 60)


# 只有說明文字看不出來的才標；「部分完成」和「已停止」的說明已經寫了原因，把位置留給它
_STATUS = {TaskState.DONE: ("完成", "ok"), TaskState.ERROR: ("錯誤", "bad")}


class RowCard(TaskCard):
    """一行的任務。資料夾、上移、下移、移除平常藏著，滑鼠移過去或用 Tab 走到時才出現。"""

    def build(self) -> None:
        self.setObjectName("taskRow")
        self.setMinimumHeight(60)
        self.group = group_of(self.task)
        self.status = label("", "status")
        self.run_btn = button("開始", lambda: self.toggle.emit(self.task), name="link")
        self.tools = QWidget()
        tools = QHBoxLayout(self.tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(0)
        moves = [self._icon("up", "上移", lambda: self.move.emit(self.task, -1)),
                 self._icon("down", "下移", lambda: self.move.emit(self.task, 1))] if self.group == "wait" else []
        for b in (self._folder(), *moves,
                  self._icon("close", "從清單移除（不會刪除檔案）", lambda: self.remove.emit(self.task))):
            b.installEventFilter(self)
            tools.addWidget(b)
        self._fade = QGraphicsOpacityEffect(self.tools)
        self._fade.setOpacity(0)
        self.tools.setGraphicsEffect(self._fade)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 5, 8, 5)
        row.setSpacing(14)
        self.title = ElidedLabel(self.task.title, "h2")
        row.addWidget(self.cover)
        row.addWidget(self.title, 1000)              # 先給它，但最多三成寬（見 resizeEvent）
        row.addWidget(self.detail, 1)
        row.addWidget(self.tools)
        row.addWidget(self.status)
        row.addWidget(self.run_btn)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.title.setMaximumWidth(int(self.width() * 0.3))     # 每一行的說明才會從同一個位置開始

    def _show_tools(self, on: bool) -> None:
        on = on or self.underMouse() or any(b.hasFocus() for b in self.tools.children() if isinstance(b, QWidget))
        self._fade.setOpacity(1 if on else 0)
        set_look(self, "hot", "true" if on else "false")

    def enterEvent(self, e):
        super().enterEvent(e)
        self._show_tools(True)

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._show_tools(False)

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self._show_tools(e.type() == QEvent.FocusIn)
        return super().eventFilter(obj, e)

    def refresh(self) -> None:
        t = self.task
        if self.group == "wait":
            text = tr("{site}，等前面的抓完，共 {total} 話" if t._submitted else "尚未開始，共 {total} 話",
                      site=short_name(t.cfg), total=t.total_chapters)
            status, tone, act = "", "", "停止" if t._submitted else "開始"
        else:
            text = t.text()
            if t.message == "完成，全部章節已確認齊全":      # 右邊已經寫了「完成」，這裡講幾話就好
                text = tr("{n} 話都抓齊了", n=t.total_chapters)
            if t.state in (TaskState.STOPPED, TaskState.ERROR):
                text += tr("　已抓 {done} / {total} 話", done=t.ok_chapters, total=t.total_chapters)
            status, tone = _STATUS.get(t.state, ("", ""))
            act = {TaskState.DONE: "", TaskState.PARTIAL: "補齊缺圖"}.get(t.state, "繼續")
        self.detail.set_full(text)
        self.status.setVisible(bool(status))
        if status:
            put(self.status, status)
        set_look(self.status, "tone", tone)
        self.run_btn.setVisible(bool(act))
        self.status.setContentsMargins(0, 0, 0 if act else 12, 0)
        if act:
            put(self.run_btn, act)


def make_card(task: DownloadTask, covers, left=lambda task: None) -> TaskCard:
    return (BigCard if group_of(task) == "run" else RowCard)(task, covers, left)
