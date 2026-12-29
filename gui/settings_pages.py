"""gui/settings_pages.py — 主視窗的「設定」頁。網站的開關、速度、代理在 sites_page.py"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QFrame, QHBoxLayout, QVBoxLayout, QWidget

from core import ai_apps, desktop
from core.backup import NotABackup
from core.i18n import tr
from gui import theme
from gui.backup_dialog import BackupDialog
from gui.health_dialog import HealthDialog
from gui.widgets import ElidedLabel, Toggle, UrlBar, button, choices, label, note, put, scroll_area


def _scroll(page_layout) -> QVBoxLayout:
    body = QWidget()
    v = QVBoxLayout(body)
    v.setContentsMargins(10, 0, 0, 12)
    page_layout.addWidget(scroll_area(body, v), 1)
    return v


def _day(at: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(at))


class SettingsPages:
    """MainWindow 的一部分，只是分檔寫；用到的 self.dl、self.registry 等都在 MainWindow。"""

    # ---------- 設定頁 ----------
    def _build_settings_page(self) -> QWidget:
        w = QWidget()
        page = QVBoxLayout(w)
        title = label("設定", "h1")
        title.setContentsMargins(10, 0, 0, 0)
        page.addWidget(title)
        v = _scroll(page)
        v.setSpacing(0)

        def row(title: str, hint, *widgets, last: bool = False, into=None) -> None:
            into = v if into is None else into
            h = QHBoxLayout()
            h.setContentsMargins(0, 14, 0, 14)
            h.setSpacing(8)
            text = QVBoxLayout()
            text.setSpacing(3)
            text.addWidget(label(title, "h2"))
            text.addWidget(hint if isinstance(hint, QWidget) else note(hint))
            h.addLayout(text, 1)
            h.addSpacing(12)
            for x in widgets:
                h.addWidget(x, 0, Qt.AlignVCenter)
            into.addLayout(h)
            if not last:
                line = QFrame()
                line.setObjectName("divider")
                line.setFixedHeight(1)
                into.addWidget(line)

        self.settings_root_label = ElidedLabel(str(self.download_root), "muted")
        row("下載位置", self.settings_root_label,
            button("開啟", lambda: self._open_folder(self.download_root)),
            button("變更", self._on_change_root))
        row("下載順序", "一次選很多話時，先抓哪邊。從第 1 話開始的話，抓到一半就能先看。",
            choices(((True, "從第 1 話"), (False, "從最新的")),
                    bool(self._settings.get("oldest_first", True)), self._set_oldest_first))
        row("自動檢查書籤更新", "打開程式時檢查，之後每 6 小時一次。關閉後仍可在書籤頁手動檢查。",
            Toggle(bool(self._settings.get("auto_check", True)), self._set_auto_check, "自動檢查書籤更新"))
        self.site_check_hint = note("")
        row("每週檢查網站", self.site_check_hint, Toggle(bool(self._settings.get("site_check")), self._set_site_check, "每週檢查網站"))
        self._refresh_site_check()
        row("抓完通知我", "全部抓完、或代理換到備用的時候，在畫面右下角跳出來。正在看 MangaGet 的時候不會跳。",
            button("試一下", self._on_notify_try, name="text"),
            Toggle(bool(self._settings.get("notify", True)), self._set_notify, "抓完通知我"))
        row("外觀", "晚上用深色比較不刺眼。",
            choices((("system", "跟隨系統"), ("light", "淺色"), ("dark", "深色")),
                    self._settings.get("theme", "system"), self._set_theme))
        row("自動檢查 MangaGet 新版", "每天最多問 GitHub 一次。有新版只會提醒，按了「更新」才會下載。",
            Toggle(bool(self._settings.get("version_check", True)), self._set_version_check, "自動檢查 MangaGet 新版"))
        row("書架備份", "每天自動留一份書架、書籤和下載歷史，留最近 14 天。刪錯了可以還原。不含漫畫的檔案和設定。",
            button("另存一份", self._on_backup_save, name="text"),
            button("還原", self._on_restore))
        row("健檢", "檢查資料、硬碟空間、網路、各網站、AI 和排程，看哪裡不對勁，並告訴你怎麼辦。",
            button("開始健檢", self._on_health))
        if desktop.LINUX:
            self.menu_btn = button("", self._on_menu)
            row("應用程式選單", "放進去之後，不用開終端機，像其他程式一樣點圖示就能打開。MangaGet 搬家以後要再放一次。", self.menu_btn)
            self._refresh_menu()
        self.version_hint = note("")
        self.version_btn = button("", self._on_version_clicked)
        row("版本", self.version_hint, self.version_btn, last=True)

        v.addStretch()
        return w

    def _refresh_site_check(self) -> None:
        seen = self._site_seen()
        if self._site_checker is not None:
            put(self.site_check_hint, "正在檢查，每站只看幾頁，要一兩分鐘…")
        elif not self._settings.get("site_check") or not seen["at"]:
            put(self.site_check_hint, "每週找一個沒在下載的時候，到開著的網站各看幾頁、抓一張圖，不能用了就通知你。每站只送幾個請求。")
        elif seen["bad"]:
            put(self.site_check_hint, "上次檢查 {date}，不能用的：{names}。明天會再看一次。", date=_day(seen["at"]), names=self._site_names(seen["bad"]))
        else:
            put(self.site_check_hint, "上次檢查 {date}，都能用。", date=_day(seen["at"]))

    def _refresh_menu(self) -> None:
        self._in_menu = desktop.in_menu(ai_apps.command()[:-1])
        put(self.menu_btn, "拿掉" if self._in_menu else "放進去")

    def _on_menu(self) -> None:
        try:
            if self._in_menu:
                desktop.remove_from_menu()
            else:
                png = QBuffer()
                png.open(QIODevice.OpenModeFlag.WriteOnly)
                theme.logo(256).save(png, "PNG")
                desktop.add_to_menu(ai_apps.command()[:-1], bytes(png.data()))
        except OSError as exc:
            self.toast.say("沒有改成：{reason}", reason=exc)
            return
        self._refresh_menu()
        self.toast.say("放好了，在應用程式選單找 MangaGet" if self._in_menu else "已經從應用程式選單拿掉")

    def _on_notify_try(self) -> None:
        self.toast.say("送出去了。沒看到的話，看看 Windows 的「專注輔助」或通知是不是關掉了" if self._notify_try()
                       else "這台電腦沒辦法跳出通知")

    def _on_backup_save(self) -> None:
        """存到別的硬碟，或帶去別台電腦。"""
        name = str(self.download_root.anchor or "") + f"MangaGet-backup-{time.strftime('%Y-%m-%d')}.zip"
        path, _ = QFileDialog.getSaveFileName(self, tr("另存一份"), name, "MangaGet (*.zip)")
        if not path:
            return
        try:
            done = self.backups.make(Path(path))
        except OSError as exc:
            self.toast.say("沒有存成：{reason}", reason=exc)
            return
        if done:
            self.toast.say("存好了：{path}", path=done)
        else:
            self.toast.say("書架和書籤都是空的，沒有東西可以備份")

    def _on_restore(self) -> None:
        dlg = BackupDialog(self, self.backups.all())
        if dlg.exec() and dlg.path:
            try:
                undo = self._restore(dlg.path)
            except NotABackup:
                self.toast.say("這個檔案不是 MangaGet 的備份，或已經壞掉")
            except OSError as exc:
                self.toast.say("沒有還原：現在的書架存不成備份（{reason}）", reason=exc)
            else:
                self.toast.say("書架還原好了，共 {n} 部", undo, n=len(self.shelf.all()))
        dlg.deleteLater()

    def _on_health(self) -> None:
        dlg = HealthDialog(self)
        dlg.exec()
        dlg.deleteLater()

    def _on_system_scheme(self, *_):
        if self._settings.get("theme", "system") == "system":
            QTimer.singleShot(0, self._apply_theme)

    def _apply_theme(self) -> None:
        before = theme.tokens()
        theme.apply(QApplication.instance(), self._settings.get("theme", "system"))
        if theme.tokens() is not before:
            theme.retint(self)
            for bar in self.findChildren(UrlBar):
                bar.retint()
