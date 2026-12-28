"""gui/proxy_import.py — 一次匯入很多個代理：貼上或選檔案，先看會加哪些，再按匯入"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from core.i18n import tr
from core.proxy import KINDS, MOST, Import, ProxyBook, parse_many
from gui import lang
from gui.widgets import button, choices, label, note, put, set_look

BIG = 2_000_000         # 幾個字以上不讀：一定選錯檔案了
SHOW = 6                # 預覽列幾個


class ProxyImport(QDialog):
    """accept() 之後看 .items：給 ProxyBook.add_many()。"""

    def __init__(self, book: ProxyBook, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 440)
        lang.bind(self, "setWindowTitle", "匯入代理")
        self.book, self.items, self._kind = book, [], "http"
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("http://user:password@1.2.3.4:8080 # Tokyo\nsocks5://1.2.3.4:1080\n1.2.3.4:8080\n1.2.3.4:8080:user:password")
        self.text.setAccessibleName(tr("匯入代理"))
        wait = QTimer(self, singleShot=True, interval=150)
        wait.timeout.connect(self._look)
        self.text.textChanged.connect(wait.start)
        pick = QHBoxLayout()
        pick.addWidget(button("選檔案…", self._open))
        pick.addStretch()
        pick.addWidget(label("沒寫種類的當成", "muted"))
        pick.addWidget(choices(KINDS.items(), self._kind, self._set_kind))
        self.found, self.list = note(), note()
        foot = QHBoxLayout()
        foot.addStretch()
        foot.addWidget(button("取消", self.reject, name="text"))
        self.ok = button("匯入", self.accept, name="primary")
        foot.addWidget(self.ok)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 16)
        v.setSpacing(12)
        v.addWidget(note("一行一個，行尾用「# 名稱」取名字。也可以貼 Clash 的設定檔。只會新增，不會動到原本的。"))
        v.addWidget(self.text, 1)
        v.addLayout(pick)
        v.addWidget(self.found)
        v.addWidget(self.list)
        v.addLayout(foot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self._look()

    def _set_kind(self, kind: str) -> None:
        self._kind = kind
        self._look()

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("選檔案…"), "", "*.txt *.yaml *.yml *.conf *.csv;;*")
        if path:
            self.load(Path(path))

    def load(self, path: Path) -> None:
        try:
            if path.stat().st_size > BIG:
                raise ValueError
            self.text.setPlainText(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):           # 讀不到、太大、不是文字檔
            self.text.clear()
            self._look()
            put(self.found, "讀不了這個檔案，選文字檔試試。")
            set_look(self.found, "tone", "bad")

    def _look(self) -> None:
        got: Import = parse_many(self.text.toPlainText()[:BIG], self._kind)
        self.items = self.book.fresh(got.items)
        left, same = MOST - len(self.book.list), len(got.items) - len(self.items)
        words = [tr("會加入 {n} 個", n=len(self.items))]
        if len(self.items) >= left and same:
            words.append(tr("清單最多 {n} 個，其他的放不下或已經有了", n=MOST))
        elif same:
            words.append(tr("{n} 個已經有了", n=same))
        if got.bad:
            words.append(tr("{n} 行看不懂（第 {lines} 行）", n=len(got.bad), lines=[*got.bad[:8], *(["…"] if len(got.bad) > 8 else [])]))
        if got.other:
            words.append(tr("{n} 個不是 HTTP 或 SOCKS5，連不了，跳過", n=got.other))
        if got.long:
            words.append(tr("{n} 個的帳號或密碼太長，連不了，跳過", n=got.long))
        if self.text.toPlainText().strip():
            self.found.setText(tr("；").join(words))
        else:
            put(self.found, "貼上之後，這裡會先告訴你會加入哪些。")
        set_look(self.found, "tone", "warn" if got.bad and not self.items else "")
        rows = [f"{i['name'] or tr('代理')}  {KINDS[i['kind']]}  {i['host']}:{i['port']}" for i in self.items[:SHOW]]      # 帳號密碼不顯示
        if len(self.items) > SHOW:
            rows.append(tr("…還有 {n} 個", n=len(self.items) - SHOW))
        self.list.setText("\n".join(rows))
        self.ok.setEnabled(bool(self.items))
