"""gui/settings_pages.py — 主視窗的「設定」與「站台管理」兩頁"""

from __future__ import annotations


from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget,
)

from core.download_manager import MAX_CHECKS, MAX_COMICS, MAX_IMAGE_WORKERS, MAX_LOOKUP_WORKERS, MAX_REST, MAX_TOTAL
from core.i18n import tr
from core.parser_engine import has_parallel_lookup
from core.planner import ENOUGH
from core.site_registry import SiteConfig, site_domain
from gui import theme
from gui.health_dialog import HealthDialog
from gui.site_editor import SiteEditor
from gui.widgets import EDGE, ElidedLabel, Toggle, UrlBar, button, choices, label, put, rate_label, scroll_area, stepper


def _scroll(page_layout) -> QVBoxLayout:
    body = QWidget()
    v = QVBoxLayout(body)
    v.setContentsMargins(10, 0, 0, 12)
    page_layout.addWidget(scroll_area(body, v), 1)
    return v


def _note(text: str) -> QLabel:
    w = label(text, "muted")
    w.setWordWrap(True)         # 英文比較長；不換行會把整頁撐寬，右邊的按鈕就看不到
    return w


def _clear(layout) -> None:
    while layout.count():
        old = layout.takeAt(0).widget()
        if old:
            old.hide()
            old.deleteLater()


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
            text.addWidget(hint if isinstance(hint, QWidget) else _note(hint))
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
        row("抓完通知我", "全部抓完時，在畫面右下角跳出來。正在看 MangaGet 的時候不會跳。",
            button("試一下", self._on_notify_try, name="text"),
            Toggle(bool(self._settings.get("notify", True)), self._set_notify, "抓完通知我"))
        row("外觀", "晚上用深色比較不刺眼。",
            choices((("system", "跟隨系統"), ("light", "淺色"), ("dark", "深色")),
                    self._settings.get("theme", "system"), self._set_theme))
        row("自動檢查 MangaGet 新版", "每天最多問 GitHub 一次。有新版只會提醒，按了「更新」才會下載。",
            Toggle(bool(self._settings.get("version_check", True)), self._set_version_check, "自動檢查 MangaGet 新版"))
        row("健檢", "檢查資料、硬碟空間、網路、各網站、AI 和排程，看哪裡不對勁，並告訴你怎麼辦。",
            button("開始健檢", self._on_health))
        self.version_hint = _note("")
        self.version_btn = button("", self._on_version_clicked)
        row("版本", self.version_hint, self.version_btn, last=True)

        v.addSpacing(16)
        order_head = QHBoxLayout()
        order_head.addWidget(label("先用哪個網站", "h3"))
        order_head.addStretch()
        order_head.addWidget(button("照速度排", self._on_order_by_speed, name="link",
                                    tip="照這台電腦量到的速度重排，快的在前。規定要慢慢抓的網站排最後"))
        v.addLayout(order_head)
        v.addSpacing(4)
        v.addWidget(_note("好幾個網站都有同一部時，用排在前面的。但前面的網站話比較舊的話，會改用有最新話的那個。"))
        v.addSpacing(12)
        order = QFrame()
        order.setObjectName("card")
        self.order_rows = QVBoxLayout(order)
        self.order_rows.setContentsMargins(18, 8, 10, 8)
        self.order_rows.setSpacing(0)
        v.addWidget(order)

        v.addSpacing(22)
        v.addWidget(label("一次下載幾部", "h3"))
        v.addSpacing(12)
        together = QFrame()
        together.setObjectName("card")
        box = QVBoxLayout(together)
        box.setContentsMargins(18, 2, 16, 2)
        box.setSpacing(0)
        self.total_hint = _note("")
        row("全部網站加起來", self.total_hint, stepper(self.dl.total, self._set_total, low=0, high=MAX_TOTAL, zero="不限"),
            last=True, into=box)
        v.addWidget(together)
        self._refresh_total_hint()

        v.addSpacing(22)
        v.addWidget(label("各網站的開關與速度", "h3"))
        v.addSpacing(4)
        v.addWidget(_note(
            "同時抓越多、休息越短，下載越快，但網站的負擔越重，也越容易被暫時封鎖。"
            "「同時抓圖」是整個網站合計，不管同時下載幾部。每個網站各設各的，互不影響。"))
        v.addSpacing(12)
        self.speed_grid = QGridLayout()
        self.speed_grid.setSpacing(14)
        self.speed_grid.setColumnStretch(0, 1)
        self.speed_grid.setColumnStretch(1, 1)
        v.addLayout(self.speed_grid)
        v.addStretch()
        return w

    def _on_notify_try(self) -> None:
        self.toast.say("送出去了。沒看到的話，看看 Windows 的「專注輔助」或通知是不是關掉了" if self._notify_try()
                       else "這台電腦沒辦法跳出通知")

    def _on_health(self) -> None:
        dlg = HealthDialog(self)
        dlg.exec()
        dlg.deleteLater()

    def _refresh_speed_cards(self) -> None:
        """一個網站一張卡：開關、速度、休息都在這裡調。"""
        _clear(self.speed_grid)
        for i, cfg in enumerate(self.registry.all_sites()):
            self.speed_grid.addWidget(self._speed_card(cfg), i // 2, i % 2, Qt.AlignTop)

    def _refresh_order(self) -> None:
        _clear(self.order_rows)
        sites = self.registry.all_sites()
        for i, cfg in enumerate(sites):
            w = QWidget()
            w.setObjectName(f"order_{cfg.key}")
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 5, 0, 5)
            h.setSpacing(4)
            n = label("", "h2")
            n.setText(str(i + 1))
            n.setFixedWidth(26)
            h.addWidget(n)
            h.addWidget(ElidedLabel(cfg.name, "h2"), 1)
            h.addWidget(rate_label(self.dl.rate_of(cfg.key)), 0, Qt.AlignVCenter)
            h.addSpacing(8)
            if not cfg.enabled:
                h.addWidget(label("已關閉", "pill"), 0, Qt.AlignVCenter)
                h.addSpacing(6)
            for icon, tip, delta, can in (("up", "上移", -1, i > 0), ("down", "下移", 1, i < len(sites) - 1)):
                b = button("", lambda k=cfg.key, d=delta: self._move_site(k, d), icon=icon, name="flat", tip=tip)
                keep = b.sizePolicy()
                keep.setRetainSizeWhenHidden(True)      # 最上面的不能再上移：藏起來，但位置留著才會對齊
                b.setSizePolicy(keep)
                h.addWidget(b)
                if not can:
                    b.hide()
            self.order_rows.addWidget(w)

    def _move_site(self, key: str, delta: int) -> None:
        self.registry.move(key, delta)
        self._put_order(self.registry.order)
        QTimer.singleShot(0, self._refresh_sites)           # 等這個按鈕的事件跑完再換掉它

    def _on_order_by_speed(self) -> None:
        if not self._rated():
            self.toast.say("還沒有量得夠準的網站。平常下載時會順便量，抓滿 {n} 話就有", n=ENOUGH)
            return
        before = self._order_by_speed()
        if before is None:
            self.toast.say("現在就是照速度排的")
            return

        def undo() -> None:
            self._put_order(before)
            self._refresh_sites()
        self._refresh_sites()
        self.toast.say("已照速度重排，之後的建議會跟著新順序", undo)

    def _speed_card(self, cfg: SiteConfig) -> QFrame:
        c = QFrame()
        c.setObjectName("card")
        box = QVBoxLayout(c)
        box.setContentsMargins(18, 14, 16, 16)
        box.setSpacing(8)
        name = QVBoxLayout()
        name.setSpacing(1)
        name.addWidget(ElidedLabel(cfg.name, "h2"))
        name.addWidget(ElidedLabel(site_domain(cfg), "muted"))
        head = QHBoxLayout()
        head.addLayout(name, 1)
        switch = Toggle(cfg.enabled, lambda on, k=cfg.key: self._set_site_enabled(k, on))
        switch.setAccessibleName(cfg.name)
        head.addWidget(switch)
        box.addLayout(head)

        body = QWidget()
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        sp = self.dl.speed_of(cfg.key)
        fields = [("同時下載幾部", "comics", 1, MAX_COMICS), ("同時抓圖", "images", 1, MAX_IMAGE_WORKERS),
                  ("每話休息（秒）", "rest", 0, MAX_REST)]
        if has_parallel_lookup(cfg):
            fields.insert(1, ("同時查網址", "lookups", 1, MAX_LOOKUP_WORKERS))
        for text, field, low, high in fields:
            h = QHBoxLayout()
            h.addWidget(label(text), 1)
            h.addWidget(stepper(getattr(sp, field), lambda n, k=cfg.key, f=field: self._set_speed(k, **{f: n}),
                                low=low, high=high))
            rows.addLayout(h)
        rows.addSpacing(6)
        rows.addWidget(label("檢查新話、重掃來源", "muted"))
        for text, field, low, high in (("一次幾部", "checks", 1, MAX_CHECKS), ("每部間隔（秒）", "check_rest", 1, MAX_REST)):
            h = QHBoxLayout()
            h.addWidget(label(text), 1)
            h.addWidget(stepper(getattr(sp, field), lambda n, k=cfg.key, f=field: self._set_speed(k, **{f: n}), low=low, high=high))
            rows.addLayout(h)
        if cfg.page_interval:
            why = _note("")
            put(why, "這個網站規定讀網頁至少隔 {n} 秒。下載每話之間最少會隔這麼久，檢查新話也是一次一部、照這個間隔。", n=round(cfg.page_interval))
            rows.addWidget(why)
        body.setVisible(cfg.enabled)            # 關掉的網站收起來，只留開關
        switch.toggled.connect(body.setVisible)
        box.addWidget(body)
        c.setObjectName("card")
        body.setObjectName(f"speed_{cfg.key}")
        return c

    def _refresh_total_hint(self) -> None:
        """設了上限，網站之間就會搶位子，先講清楚。"""
        put(self.total_hint, "位子是共用的，滿了的話，別的網站要等有人抓完才輪得到。想要互不等待就調回不限。" if self.dl.total
            else "每個網站各抓各的，互不等待。一個網站同時幾部，在下面的卡片調。")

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

    def _site_switched(self) -> None:
        self._refresh_site_cards()
        self._refresh_order()                   # 不重建設定頁的卡片，否則手上的開關會被換掉

    # ---------- 站台管理頁 ----------
    def _build_sites_page(self) -> QWidget:
        w = QWidget()
        page = QVBoxLayout(w)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, EDGE, 0)
        head.addWidget(label("站台管理", "h1"))
        head.addStretch()
        head.addWidget(button("重新載入", self._on_reload_sites, name="text"))
        head.addWidget(button("新增站台", self._on_add_site, name="primary"))
        page.addLayout(head)
        self.site_cards = _scroll(page)
        self.site_cards.setSpacing(10)
        self.site_cards.setAlignment(Qt.AlignTop)
        return w

    def _refresh_sites(self) -> None:
        self._refresh_site_cards()
        self._refresh_order()
        self._refresh_speed_cards()

    def _refresh_site_cards(self) -> None:
        _clear(self.site_cards)
        for cfg in self.registry.all_sites():
            c = QFrame()
            c.setObjectName("card")
            h = QHBoxLayout(c)
            h.setContentsMargins(18, 12, 10, 12)
            h.setSpacing(6)
            text = QVBoxLayout()
            text.setSpacing(2)
            text.addWidget(ElidedLabel(cfg.name, "h2"))
            sub = ElidedLabel("", "muted")
            put(sub, "{domain}　設定檔 {file}", domain=site_domain(cfg), file=f"sites/{cfg.key}.yaml")
            text.addWidget(sub)
            h.addLayout(text, 1)
            h.addWidget(rate_label(self.dl.rate_of(cfg.key)), 0, Qt.AlignVCenter)
            h.addSpacing(8)
            if not cfg.enabled:
                h.addWidget(label("已關閉", "pill"), 0, Qt.AlignVCenter)
                h.addSpacing(6)
            h.addWidget(button("編輯", lambda k=cfg.key: self._on_edit_site(k), name="text"))
            h.addWidget(button("刪除", lambda k=cfg.key: self._on_delete_site(k), name="text"))
            self.site_cards.addWidget(c)

    def _on_add_site(self) -> None:
        dlg = SiteEditor(parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            if not cfg.key:
                QMessageBox.warning(self, tr("錯誤"), tr("站台代號不可為空"))
                return
            self.registry.sites[cfg.key] = cfg
            self.registry.save(cfg)
            self._refresh_sites()

    def _on_edit_site(self, key: str) -> None:
        dlg = SiteEditor(self.registry.sites[key], parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            self.registry.sites[cfg.key] = cfg
            self.registry.save(cfg)
            QTimer.singleShot(0, self._refresh_sites)       # 等這個按鈕的事件跑完再換掉它

    def _on_delete_site(self, key: str) -> None:
        if QMessageBox.question(self, tr("確認"), tr("刪除站台設定「{key}」？", key=key)) == QMessageBox.Yes:
            self.registry.delete(key)
            QTimer.singleShot(0, self._refresh_sites)

    def _on_reload_sites(self) -> None:
        self.registry.load()
        self._refresh_sites()
        self._log(tr("已重新載入站台設定"))
