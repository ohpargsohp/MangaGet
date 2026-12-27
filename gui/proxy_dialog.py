"""gui/proxy_dialog.py — 新增、編輯一個代理"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFormLayout, QHBoxLayout, QLineEdit, QMenu, QPushButton, QVBoxLayout

from core import secret
from core.i18n import tr
from core.proxy import KINDS, Proxy, parse
from gui import lang
from gui.widgets import button, choices, label, put, set_look


class ProxyDialog(QDialog):
    """accept() 之後看 .result_args：給 ProxyBook.put() 的參數。password 是 None 代表沒有改。"""

    def __init__(self, proxy: Proxy | None = None, others: list[Proxy] = (), parent=None):
        super().__init__(parent)
        self.setMinimumWidth(440)
        lang.bind(self, "setWindowTitle", "編輯代理" if proxy else "加入代理")
        self.proxy, self.result_args = proxy, {}
        self._kind = proxy.kind if proxy else "http"
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        self.name = QLineEdit(proxy.name if proxy else "")
        self.name.setMaxLength(30)
        self.name.setPlaceholderText(tr("例如：家裡的 Clash"))
        self.kind = choices(KINDS.items(), self._kind, self._set_kind)
        self.host = QLineEdit(proxy.host if proxy else "")
        self.host.setPlaceholderText("127.0.0.1")
        self.port = QLineEdit(str(proxy.port) if proxy else "")
        self.port.setPlaceholderText("7890")
        self.user = QLineEdit(proxy.user if proxy else "")
        self.user.setPlaceholderText(tr("沒有就空著"))
        self.word = QLineEdit()
        self.word.setEchoMode(QLineEdit.Password)
        self.word.setPlaceholderText(tr("換了電腦，要重新填" if proxy and proxy.lost else "已經存好，要改才填" if proxy and proxy.locked else "沒有就空著"))
        self.host.textChanged.connect(self._pasted)
        for text, w in (("名稱", self.name), ("種類", self._left(self.kind)), ("位址", self.host), ("埠號", self.port), ("帳號", self.user), ("密碼", self.word)):
            form.addRow(tr(text), w)
        self._others, self._backup = {p.id: p.name for p in others}, proxy.backup if proxy else ""
        self.spare = button("", self._pick_backup, tip="這個代理壞了，先改用哪一個")
        if others:                          # 只有一個代理的話，沒有東西可以當備用
            form.addRow(tr("壞了改用"), self._left(self.spare))
        self._show_backup()
        self.note = label("", "muted")
        self.note.setWordWrap(True)
        for w in (self.name, self.host, self.port, self.user, self.word):
            w.textChanged.connect(self._calm)
        self._calm()
        foot = QHBoxLayout()
        foot.addStretch()
        foot.addWidget(button("取消", self.reject, name="text"))
        foot.addWidget(button("儲存", self._save, name="primary"))
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 16)
        v.setSpacing(14)
        v.addLayout(form)
        v.addWidget(self.note)
        v.addLayout(foot)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.name.setFocus(Qt.OtherFocusReason)

    @staticmethod
    def _left(w) -> QHBoxLayout:
        h = QHBoxLayout()           # 不然會被表單拉成一整排寬
        h.addWidget(w)
        h.addStretch()
        return h

    def _set_kind(self, kind: str) -> None:
        self._kind = kind

    def _show_backup(self) -> None:
        name = self._others.get(self._backup)
        put(self.spare, "{name} ▾" if name else "沒有備用 ▾", **({"name": name} if name else {}))

    def _pick_backup(self) -> None:
        menu = QMenu(self)
        for pid, name in (("", tr("沒有備用")), *self._others.items()):
            a = menu.addAction(name.replace("&", "&&"))
            a.setCheckable(True)
            a.setChecked(pid == self._backup)
            a.setData(pid)
        if chosen := menu.exec(self.spare.mapToGlobal(self.spare.rect().bottomLeft())):
            self._backup = chosen.data()
            self._show_backup()

    def _pasted(self, text: str) -> None:
        """整串貼進「位址」時，自動拆到各格。"""
        got = parse(text) if ":" in text else {}
        if not got.get("host") or not got.get("port"):
            return
        self.host.blockSignals(True)
        self.host.setText(got["host"])
        self.host.blockSignals(False)
        self.port.setText(str(got["port"]))
        if got.get("kind"):
            self._kind = got["kind"]
            self.kind.buttons[list(KINDS).index(self._kind)].setChecked(True)
        if got.get("user"):
            self.user.setText(got["user"])
            self.word.setText(got.get("password", ""))

    def _calm(self) -> None:
        put(self.note, "密碼會鎖起來再存，只有這台電腦的這個使用者打得開。" if secret.CAN_LOCK
            else "這台電腦沒有上鎖的功能，密碼會照原樣存在 settings.json。")
        set_look(self.note, "tone", "")

    def _wrong(self, text: str, field: QLineEdit) -> None:
        put(self.note, text)
        set_look(self.note, "tone", "bad")
        field.setFocus()

    def _save(self) -> None:
        host, port = self.host.text().strip(), self.port.text().strip()
        if not host or any(c in host for c in " /@"):
            return self._wrong("位址要像 127.0.0.1 或 proxy.example.com", self.host)
        if not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
            return self._wrong("埠號是 1 到 65535 的數字", self.port)
        user, word = self.user.text().strip(), self.word.text()
        if word and not user:
            return self._wrong("有密碼的話，帳號也要填", self.user)
        keep = self.proxy is not None and not word and user == self.proxy.user
        self.result_args = {"name": self.name.text(), "kind": self._kind, "host": host, "port": int(port), "user": user,
                            "password": None if keep else word, "pid": self.proxy.id if self.proxy else "", "backup": self._backup}
        self.accept()
