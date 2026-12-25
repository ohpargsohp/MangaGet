"""gui/health_dialog.py — 健檢的結果。真正在看的是 core/health.py，這裡只負責叫它跑和顯示"""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from core.health import Finding, check
from core.i18n import tr
from gui import lang
from gui.widgets import button, label, put, scroll_area, set_look

MARK = {"ok": "✓", "warn": "!", "bad": "✕"}


class _Look(QThread):
    found = Signal(object)

    def __init__(self, facts):
        super().__init__()
        self.facts = facts

    def run(self) -> None:
        self.found.emit(check(self.facts))


class HealthDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.findings = win, []
        self.job: _Look | None = None
        self.resize(min(620, win.width() - 40), min(640, win.height() - 40))
        lang.bind(self, "setWindowTitle", "健檢")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(12)
        self.title = label("", "h2")
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        v.addWidget(scroll_area(body, self.rows), 1)
        foot = QHBoxLayout()
        self.copy_btn = button("複製結果", self._copy, name="text")
        self.again_btn = button("再檢查一次", self.start, name="text")
        foot.addWidget(self.copy_btn)
        foot.addWidget(self.again_btn)
        foot.addStretch()
        foot.addWidget(button("關閉", self.accept, name="primary"))
        v.addLayout(foot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.start()

    def start(self) -> None:
        put(self.title, "正在檢查，大約幾秒…")
        self.copy_btn.setEnabled(False)
        self.again_btn.setEnabled(False)
        self.job = _Look(self.win._health_facts())
        self.job.found.connect(self._show, Qt.QueuedConnection)
        self.job.start()

    def _show(self, findings: list[Finding]) -> None:
        self.job.wait()
        self.findings = findings
        while self.rows.count():
            if old := self.rows.takeAt(0).widget():
                old.hide()
                old.deleteLater()
        bad = sum(f.level != "ok" for f in findings)
        put(self.title, "有 {n} 項要注意" if bad else "都沒問題", **({"n": bad} if bad else {}))
        for f in sorted(findings, key=lambda f: ("bad", "warn", "ok").index(f.level)):      # 有問題的放前面，其他照原本順序
            self.rows.addWidget(self._row(f))
        self.rows.addStretch()
        self.copy_btn.setEnabled(True)
        self.again_btn.setEnabled(True)

    @staticmethod
    def _row(f: Finding) -> QWidget:
        w = QFrame()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 9, 8, 9)
        h.setSpacing(12)
        mark = label("", "mark")
        mark.setText(MARK[f.level])
        mark.setFixedWidth(18)
        mark.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        set_look(mark, "tone", f.level)
        h.addWidget(mark, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        what = label("")
        put(what, f.text, **f.args)
        text.addWidget(what)
        if f.fix:
            fix = label("", "muted")
            put(fix, f.fix, **f.fix_args)
            text.addWidget(fix)
        for x in (text.itemAt(i).widget() for i in range(text.count())):
            x.setWordWrap(True)
            x.setTextInteractionFlags(Qt.TextSelectableByMouse)
        h.addLayout(text, 1)
        return w

    def report(self) -> str:
        lines = []
        for f in self.findings:
            lines.append(f"{MARK[f.level]} {tr(f.text, **f.args)}")
            if f.fix:
                lines.append(f"   → {tr(f.fix, **f.fix_args)}")
        return "\n".join(lines)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.report())
        put(self.copy_btn, "已複製")

    def done(self, code: int) -> None:
        if self.job is not None and self.job.isRunning():       # 還在等網路，不要讓視窗關不掉
            self.job.found.disconnect()
            self.win._keep_until_done(self.job)
        super().done(code)
