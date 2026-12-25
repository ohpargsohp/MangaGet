"""gui/settings_pages.py — 主視窗的「設定」與「站台管理」兩頁"""

from __future__ import annotations

import re
from dataclasses import asdict, replace
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget,
)

from core.download_manager import MAX_COMICS, MAX_IMAGE_WORKERS, MAX_LOOKUP_WORKERS, MAX_REST, MAX_TOTAL, SLOW_REST
from core.i18n import tr
from core.parser_engine import has_parallel_lookup
from core.site_registry import SiteConfig
from gui import theme
from gui.site_editor import SiteEditor
from gui.widgets import EDGE, ElidedLabel, Toggle, UrlBar, button, choices, label, put, scroll_area, stepper


def site_domain(cfg: SiteConfig) -> str:
    """網域，給人看的。設定檔有寫 base_url 就用它；沒有就從網址規則看，例如 (8comic|comicabc)\\.com/… → 8comic.com。"""
    if host := urlsplit(cfg.base_url or "").netloc:
        return host.removeprefix("www.")
    first = (cfg.url_patterns or [""])[0]
    m = re.search(r"([\w-]+)(?:\|[\w|-]+)?\)?((?:\.[A-Za-z]{2,})+)", first.replace("\\.", "."))
    return m.group(1) + m.group(2) if m else first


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
        row("外觀", "晚上用深色比較不刺眼。",
            choices((("system", "跟隨系統"), ("light", "淺色"), ("dark", "深色")),
                    self._settings.get("theme", "system"), self._set_theme))
        row("自動檢查 MangaGet 新版", "每天最多問 GitHub 一次。有新版只會提醒，不會自己下載。",
            Toggle(bool(self._settings.get("version_check", True)), self._set_version_check, "自動檢查 MangaGet 新版"))
        self.version_hint = _note("")
        self.version_btn = button("", self._on_version_clicked)
        row("版本", self.version_hint, self.version_btn, last=True)

        v.addSpacing(16)
        v.addWidget(label("先用哪個網站", "h3"))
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
        row("全部網站加起來", self.total_hint, stepper(self.dl.total, self._set_total, low=1, high=MAX_TOTAL), into=box)
        level = _note("")
        put(level, "快的網站會多休息幾秒（最多 {n} 秒），跟最慢的差不多時間抓完，對網站比較溫和。", n=SLOW_REST)
        row("放慢快的網站，一起抓完", level, Toggle(self.dl.level, self._set_level, "放慢快的網站，一起抓完"), last=True, into=box)
        v.addWidget(together)
        self._refresh_total_hint()

        v.addSpacing(22)
        v.addWidget(label("各網站的開關與速度", "h3"))
        v.addSpacing(4)
        v.addWidget(_note(
            "同時抓越多、休息越短，下載越快，但網站的負擔越重，也越容易被暫時封鎖。"
            "「同時抓圖」是整個網站合計，不管同時下載幾部。"))
        v.addSpacing(12)
        self.speed_grid = QGridLayout()
        self.speed_grid.setSpacing(14)
        self.speed_grid.setColumnStretch(0, 1)
        self.speed_grid.setColumnStretch(1, 1)
        v.addLayout(self.speed_grid)
        v.addStretch()
        return w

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
        self._settings["site_order"] = self.registry.order
        self._save_settings()
        self._log(tr("網站順序：{names}", names=[c.name for c in self.registry.all_sites()]))
        QTimer.singleShot(0, self._refresh_sites)           # 等這個按鈕的事件跑完再換掉它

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
        if cfg.page_interval:
            why = _note("")
            put(why, "這個網站規定讀網頁至少隔 {n} 秒，所以每話之間最少也會隔這麼久。", n=round(cfg.page_interval))
            rows.addWidget(why)
        body.setVisible(cfg.enabled)            # 關掉的網站收起來，只留開關
        switch.toggled.connect(body.setVisible)
        box.addWidget(body)
        c.setObjectName("card")
        body.setObjectName(f"speed_{cfg.key}")
        return c

    def _set_site_enabled(self, key: str, on: bool) -> None:
        try:
            self.registry.set_enabled(key, on)
        except OSError as exc:
            self._log(tr("[警告] 儲存設定失敗: {reason}", reason=exc))
        self._log(tr("{site}：已開啟" if on else "{site}：已關閉", site=key))
        self._refresh_site_cards()
        self._refresh_total_hint()
        self._refresh_order()                   # 不重建設定頁的卡片，否則手上的開關會被換掉

    def _refresh_total_hint(self) -> None:
        """總共的比開著的網站還少：快的網站要等慢的讓出位子，先講清楚。"""
        sites = sum(c.enabled and not c.page_interval for c in self.registry.all_sites())
        put(self.total_hint, "比開著的網站少，快的網站可能要等慢的抓完才輪得到。" if self.dl.total < sites
            else "有空位時，先給正在抓最少的網站，所以會優先同時抓不同的網站。")

    def _set_total(self, n: int) -> None:
        self.dl.set_total(n)
        self._settings["total_comics"] = self.dl.total
        self._save_settings()
        self._refresh_total_hint()
        self._log(tr("全部網站加起來，同時下載 {n} 部", n=self.dl.total))

    def _set_level(self, on: bool) -> None:
        self.dl.level = on                      # 下一話開始生效
        self._settings["level_sites"] = on
        self._save_settings()

    def _set_speed(self, key: str, **change) -> None:
        sp = replace(self.dl.speed_of(key), **change)
        self.dl.set_speed(key, sp)
        self._settings.setdefault("site_speed", {})[key] = asdict(sp)
        self._save_settings()
        self._log(tr("{site}：同時下載 {comics} 部，同時抓圖 {images} 張，同時查網址 {lookups} 個，每話休息 {rest} 秒",
                     site=key, **asdict(sp)))

    def _set_oldest_first(self, on: bool) -> None:
        self._settings["oldest_first"] = on         # 只影響之後按「下載」的，已經在清單裡的不動
        self._save_settings()

    def _set_version_check(self, on: bool) -> None:
        self._settings["version_check"] = on
        self._save_settings()
        if on:
            self._auto_check_version()

    def _set_auto_check(self, on: bool) -> None:
        self._settings["auto_check"] = on
        self._save_settings()
        if on:
            self._auto_check()

    def _set_theme(self, mode: str) -> None:
        self._settings["theme"] = mode
        self._save_settings()
        self._apply_theme()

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
        self._refresh_total_hint()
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
