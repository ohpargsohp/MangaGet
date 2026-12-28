"""gui/site_editor.py — 站台新增／編輯對話框"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from core.i18n import tr
from core.site_registry import SiteConfig
from gui.widgets import Toggle, choices


class SiteEditor(QDialog):
    def __init__(self, cfg: SiteConfig | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("編輯站台" if cfg else "新增站台"))
        self.setMinimumWidth(480)
        self._existing = cfg

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(5)
        self.key = QLineEdit(cfg.key if cfg else "")
        self.key.setEnabled(cfg is None)  # 既有站台不可改代號（等於檔名）
        self.name = QLineEdit(cfg.name if cfg else "")
        self.enabled = Toggle(cfg.enabled if cfg else True, lambda _on: None, "啟用")
        self.patterns = QPlainTextEdit("\n".join(cfg.url_patterns) if cfg else "")
        self.patterns.setPlaceholderText(tr("每行一條網址正則，例如：\ndm5\\.com/manhua-"))
        self.patterns.setFixedHeight(60)

        self._mode = cfg.list_mode if cfg else "html"
        self.list_mode = choices((("html", "HTML"), ("rss", "RSS")), self._mode, self._set_mode)
        self.list_container = QLineEdit(cfg.list_container or "" if cfg else "")
        self.list_item = QLineEdit(cfg.list_item or "" if cfg else "")
        self.title_selector = QLineEdit(cfg.title_selector or "" if cfg else "")
        self.base_url = QLineEdit(cfg.base_url if cfg else "")
        self.image_plugin = QLineEdit(cfg.image_plugin or "" if cfg else "")
        self.image_selector = QLineEdit(cfg.image_selector if cfg else "img")

        self.cover_selector = QLineEdit(cfg.cover_selector or "" if cfg else "")
        self.cover_selector.setPlaceholderText(tr("選填，沒填會自動判斷"))

        form.addRow(tr("站台代號（檔名）"), self.key)
        form.addRow(tr("顯示名稱"), self.name)
        form.addRow(tr("啟用"), self.enabled)
        form.addRow(tr("URL 正則"), self.patterns)
        mode = QHBoxLayout()            # 不然會被表單拉成一整排寬
        mode.addWidget(self.list_mode)
        mode.addStretch()
        form.addRow(tr("清單模式"), mode)
        form.addRow(tr("清單容器 selector"), self.list_container)
        form.addRow(tr("章節連結 selector/tag"), self.list_item)
        form.addRow(tr("標題 selector"), self.title_selector)
        form.addRow("base_url", self.base_url)
        form.addRow(tr("圖片外掛（plugins/）"), self.image_plugin)
        form.addRow(tr("圖片 selector（通用）"), self.image_selector)

        form.addRow(tr("封面 selector"), self.cover_selector)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 16)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _set_mode(self, mode: str) -> None:
        self._mode = mode

    def result_config(self) -> SiteConfig:
        patterns = [p.strip() for p in self.patterns.toPlainText().splitlines() if p.strip()]
        # 先帶入原設定，再蓋上表單內容：http、list_url_transform 等表單沒有的欄位才不會遺失
        keep = {k: v for k, v in vars(self._existing).items()
                if k != "key" and not k.startswith("_")} if self._existing else {}
        return SiteConfig.from_dict(self.key.text().strip(), {
            **keep,
            "name": self.name.text().strip(),
            "enabled": self.enabled.isChecked(),
            "url_patterns": patterns,
            "list_mode": self._mode,
            "list_container": self.list_container.text().strip() or None,
            "list_item": self.list_item.text().strip() or None,
            "title_selector": self.title_selector.text().strip() or None,
            "base_url": self.base_url.text().strip(),
            "image_plugin": self.image_plugin.text().strip() or None,
            "image_selector": self.image_selector.text().strip() or "img",
            "cover_selector": self.cover_selector.text().strip() or None,
        })
