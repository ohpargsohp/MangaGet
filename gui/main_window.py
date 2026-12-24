"""gui/main_window.py — 主視窗：左側導覽 + 六個分頁"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QScrollArea, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import chapter_store, safe_json, task_store
from core.download_manager import (
    MAX_IMAGE_WORKERS, MAX_LOOKUP_WORKERS, MAX_REST, DownloadManager, SiteSpeed, TaskState,
)
from core.http_gateway import HttpGateway, HttpPolicy
from core.i18n import LANGUAGES, language, tr
from core.json_store import JsonListStore
from core.parser_engine import has_parallel_lookup, parse_chapter_list
from core.site_registry import SiteRegistry
from core.updates import UpdateBook, UpdateChecker
from gui import lang, theme
from gui.covers import CoverStore
from gui.site_editor import SiteEditor
from gui.widgets import (
    STATUS_ROLE, ChapterGrid, CoverWall, ElidedLabel, TaskCard, button, label, put,
)

PAGE_DOWNLOAD, PAGE_TASKS, PAGE_HISTORY, PAGE_BOOKMARKS, PAGE_SITES, PAGE_SETTINGS = range(6)


class _UiLogBridge(QObject):
    """
    把「任何執行緒」的日誌訊息，安全地送到主執行緒的畫面日誌框。

    v6 當機根因：MainWindow._log 被當成 HttpGateway 的 logger 傳進下載 worker，
    plugin 每章都會呼叫 gw.log(...)（例如 DM5「共解析出 N 張圖片」），
    等於背景執行緒直接呼叫 log_box.appendPlainText()——Qt 元件只能在主執行緒碰，
    碰了就是 C 層記憶體毀損：視窗瞬間消失（segfault/abort）或整個卡死。
    QueuedConnection 修正當年只蓋到 signal，這條「直接函式呼叫」的路沒被蓋到。

    這個物件住在主執行緒；從任何執行緒 emit line，Qt 都會把它排進主執行緒的
    事件佇列，由主執行緒自己執行 appendPlainText。
    """
    line = Signal(str)


class _ParseThread(QThread):
    """在背景執行章節清單解析，避免凍結 UI。"""
    done = Signal(object, object)   # (ParseResult, SiteConfig)
    failed = Signal(str)

    def __init__(self, gw, registry, url):
        super().__init__()
        self.gw, self.registry, self.url = gw, registry, url

    def run(self):
        cfg = self.registry.resolve(self.url)
        if not cfg:
            self.failed.emit(tr("找不到能處理此網址的站台設定"))
            return
        try:
            result = parse_chapter_list(self.gw, cfg, self.url)
            if not result.chapters:
                self.failed.emit(tr("未解析到章節。診斷: {debug}", debug=result.debug))
                return
            self.done.emit(result, cfg)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    COVER = QSize(108, 152)

    def __init__(self, base_dir: Path):
        super().__init__()
        self.base_dir = base_dir
        self.setMinimumSize(860, 560)
        self.resize(1120, 740)

        # 日誌橋接必須最先建立：下面的 registry.load() 就會呼叫 _log。
        # 以 self 為 parent，生命週期跟著視窗、住在主執行緒。
        self._log_bridge = _UiLogBridge(self)
        self._log_bridge.line.connect(self._append_log_box, Qt.QueuedConnection)
        self._parse_thread: _ParseThread | None = None
        self._current_url = ""
        self._current_title = ""
        self._current_cfg = None

        # 語言要最先決定，後面載入站台時的日誌才會是對的語言
        self._settings_path = base_dir / "settings.json"
        self._settings = self._load_settings()
        lang.use(self._settings.get("language") or self._first_language())
        lang.bind(self, "setWindowTitle", "MangaKit — 漫畫下載器")

        self.registry = SiteRegistry(base_dir / "sites", logger=self._log)
        self.registry.load()
        self.gw = HttpGateway(HttpPolicy(), logger=self._log)
        self.dl = DownloadManager(self.gw)
        # 顯式用 QueuedConnection：下載 worker 在背景執行緒 emit 這些 signal，
        # 佇列連接強制槽函式一定在「主執行緒的事件迴圈」執行。這是 PySide6 的鐵律——
        # 若讓槽在 worker 執行緒碰 UI，會直接 C 層 segfault、視窗瞬間消失且沒有任何
        # Python 錯誤。（signal 之外還有「直接函式呼叫」這條路，見 _UiLogBridge 與 _log。）
        self.dl.signals.task_updated.connect(self._on_task_updated, Qt.QueuedConnection)
        self.dl.signals.task_list_changed.connect(self._refresh_tasks, Qt.QueuedConnection)
        self.dl.signals.log.connect(self._log, Qt.QueuedConnection)

        # 歷史與書籤：共用 JSON 清單持久化，存在 exe 旁邊
        self.history = JsonListStore(base_dir / "history.json", logger=self._log)
        self.bookmarks = JsonListStore(base_dir / "bookmarks.json", logger=self._log)
        self.updates = UpdateBook(base_dir / "updates.json", logger=self._log)
        self._checker: UpdateChecker | None = None
        self.covers = CoverStore(base_dir / "cache" / "covers", self.gw, self.registry, self)
        self.covers.ready.connect(self._on_cover_ready)

        self.download_root = Path(self._settings.get("download_root") or (base_dir / "Comic"))
        self._concurrent = max(1, min(8, int(self._settings.get("max_concurrent", 2))))
        self.dl.set_max_concurrent(self._concurrent)
        # v12-v13 只有一個全域張數：當作各站的起始值，之後各站分開調整
        self.dl.default_speed = SiteSpeed(images=self._settings.get("image_workers", 4)).clamped()
        for key, sp in self._settings.get("site_speed", {}).items():
            self.dl.site_speed[key] = replace(self.dl.default_speed, **{
                k: sp[k] for k in ("images", "lookups", "rest") if k in sp}).clamped()
        theme.apply(QApplication.instance(), self._settings.get("theme", "system"))

        # 上次沒下載完的任務：先放回清單，不自動開始
        self._tasks_path = base_dir / "tasks.json"
        tasks, self._interrupted, self._orphan_tasks = task_store.restore(
            safe_json.load(self._tasks_path, list, self._log), self.registry.sites, self._log)
        self.dl.tasks.extend(tasks)
        self._saved_tasks: list | None = None
        self._closing = False

        self._cards: dict[int, TaskCard] = {}   # task_id → 任務卡
        self.pages = QStackedWidget()
        self.pages.setFocusPolicy(Qt.ClickFocus)
        for build in (self._build_download_page, self._build_tasks_page, self._build_history_page,
                      self._build_bookmarks_page, self._build_sites_page, self._build_settings_page):
            page = build()
            page.setObjectName("page")
            page.layout().setContentsMargins(24, 20, 24, 20)
            page.layout().setSpacing(14)
            self.pages.addWidget(page)
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_side())
        h.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self._refresh_sites_table()
        self._refresh_history()
        self._refresh_bookmarks()
        self._refresh_tasks()
        self._go(PAGE_DOWNLOAD)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme)
        # 開啟後先讓畫面出來再檢查；程式一直開著時，每半小時看看有沒有到期的
        QTimer.singleShot(3000, self._auto_check)
        self._check_timer = QTimer(self)
        self._check_timer.timeout.connect(self._auto_check)
        self._check_timer.start(30 * 60 * 1000)

    def _load_settings(self) -> dict:
        return safe_json.load(self._settings_path, dict, self._log)

    def _save_settings(self) -> None:
        self._settings["download_root"] = str(self.download_root)
        try:
            safe_json.save(self._settings_path, self._settings)
        except Exception as exc:  # noqa: BLE001
            self._log(tr("[警告] 儲存設定失敗: {reason}", reason=exc))

    # ---------- 側欄與換頁 ----------
    def _build_side(self) -> QWidget:
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(184)
        v = QVBoxLayout(side)
        v.setContentsMargins(12, 18, 12, 16)
        v.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        pm = theme.logo(60)
        pm.setDevicePixelRatio(2)
        logo.setPixmap(pm)
        brand.addSpacing(6)
        brand.addWidget(logo)
        brand.addWidget(label("MangaKit", "brand"), 1)
        v.addLayout(brand)
        v.addSpacing(16)
        self.nav = QButtonGroup(self)
        for i, icon in enumerate(("download", "tasks", "history", "bookmark", "sites", "settings")):
            b = QPushButton()
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
            theme.set_icon(b, icon, "side_ink", 20)
            self.nav.addButton(b, i)
            if i == PAGE_SITES:
                v.addStretch()
            v.addWidget(b)
            self._set_nav(i)
        self.nav.idClicked.connect(self._go)
        v.addSpacing(10)
        langs = QHBoxLayout()
        langs.setSpacing(4)
        # 兩種語言都用自己的寫法，看不懂目前語言的人也找得到
        self.lang_buttons = self._choices(LANGUAGES.items(), language(), self._set_language, name="lang")
        for b in self.lang_buttons:
            langs.addWidget(b, 1)
        v.addLayout(langs)
        return side

    def _set_nav(self, page: int, n: int = 0) -> None:
        """側欄文字；n 大於 0 時在後面標數量。"""
        text = tr(("下載", "下載任務", "歷史", "書籤", "站台管理", "設定")[page])
        self.nav.button(page).setText("  " + text + (tr("（{n}）", n=n) if n else ""))

    def _go(self, page: int) -> None:
        self.nav.button(page).setChecked(True)
        self.pages.setCurrentIndex(page)
        {PAGE_DOWNLOAD: self.url_input, PAGE_HISTORY: self.history_wall, PAGE_BOOKMARKS: self.bookmarks_wall,
         PAGE_SITES: self.sites_table}.get(page, self.pages).setFocus()
        if page == PAGE_DOWNLOAD:
            self._mark_downloaded()
        elif page in (PAGE_HISTORY, PAGE_BOOKMARKS):
            # 打開這頁才去補封面，平常啟動不多連網
            for rec in (self.history if page == PAGE_HISTORY else self.bookmarks).all():
                self._want_cover(rec.get("url", ""), rec.get("title", ""), rec.get("path"))

    # ---------- 封面 ----------
    def _want_cover(self, url: str, title: str, path: str | None = None, *, again: bool = False) -> None:
        folder = Path(path) if path else self.download_root / self._safe(title)
        self.covers.request(url, folder, again=again)

    def _on_cover_ready(self, url: str) -> None:
        if url == self._current_url:
            self._show_cover()
        for card in self._cards.values():
            if card.task.source_url == url:
                card.refresh_cover()

    def _show_cover(self) -> None:
        self.cover_label.setPixmap(self.covers.pixmap(
            self._current_url, self._current_title, self.COVER, self.devicePixelRatioF()))

    # ---------- 下載頁 ----------
    def _build_download_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.url_input = QLineEdit()
        self.url_input.setObjectName("url")
        lang.bind(self.url_input, "setPlaceholderText", "貼上漫畫主頁網址，支援 DM5 動漫屋、8comic 無限動漫")
        self.url_input.setClearButtonEnabled(True)
        self.url_input.returnPressed.connect(self._on_parse)
        self.parse_btn = button("解析", self._on_parse, name="primary")
        row.addWidget(self.url_input, 1)
        row.addWidget(self.parse_btn)
        v.addLayout(row)

        self.download_stack = QStackedWidget()
        self.download_stack.addWidget(self._build_download_start())
        self.download_stack.addWidget(self._build_comic_view())
        v.addWidget(self.download_stack, 1)
        return w

    def _build_download_start(self) -> QWidget:
        """還沒解析任何漫畫時的畫面：最近下載過的封面，點兩下直接打開。"""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        self.start_title = label("最近下載", "h1")
        self.start_hint = label("點兩下封面，就會重新讀取章節，看看有沒有新的一話。", "muted")
        self.recent_wall = CoverWall(
            self.covers, "把漫畫主頁的網址貼到上面，按「解析」就會列出所有章節。\n下載過的漫畫之後會出現在這裡。")
        self.recent_wall.itemActivated.connect(lambda it: self._open_comic(it.data(Qt.UserRole)))
        self.resume_bar = QFrame()
        self.resume_bar.setObjectName("bar")
        r = QHBoxLayout(self.resume_bar)
        r.setContentsMargins(16, 10, 10, 10)
        r.setSpacing(10)
        self.resume_label = ElidedLabel("", "h2")
        r.addWidget(self.resume_label, 1)
        r.addWidget(button("看清單", lambda: self._go(PAGE_TASKS)))
        r.addWidget(button("繼續下載", self._on_resume, icon="play", name="primary"))
        v.addWidget(self.resume_bar)
        v.addSpacing(8)
        v.addWidget(self.start_title)
        v.addWidget(self.start_hint)
        v.addSpacing(6)
        v.addWidget(self.recent_wall, 1)
        return w

    def _build_comic_view(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)

        self.cover_label = QLabel()
        self.cover_label.setFixedSize(self.COVER)
        self.title_label = label("", "comicTitle")
        self.title_label.setWordWrap(True)
        self.title_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_label = label("", "muted")
        self.info_label.setWordWrap(True)
        self.bookmark_btn = button("加入書籤", self._on_add_bookmark, icon="bookmark")
        open_btn = button("開啟資料夾", lambda: self._open_folder(
            self.download_root / self._safe(self._current_title)), icon="folder")
        back_btn = button("關閉", lambda: self.download_stack.setCurrentIndex(0), icon="close")
        info = QVBoxLayout()
        info.setSpacing(8)
        info.addSpacing(4)
        info.addWidget(self.title_label)
        info.addWidget(self.info_label)
        info.addStretch()
        acts = QHBoxLayout()
        for b in (self.bookmark_btn, open_btn, back_btn):
            acts.addWidget(b)
        acts.addStretch()
        info.addLayout(acts)
        head = QHBoxLayout()
        head.setSpacing(20)
        head.addWidget(self.cover_label)
        head.addLayout(info, 1)
        v.addLayout(head)

        tools = QHBoxLayout()
        tools.addWidget(label("章節", "h2"))
        tools.addSpacing(6)
        tip = ElidedLabel("", "muted")
        put(tip, "Shift 選一段，Ctrl 加選，按住拖曳也能連選")
        tools.addWidget(tip, 1)
        self.chapter_grid = ChapterGrid()
        for text, slot in (("選未下載", self._select_new), ("全選", self.chapter_grid.selectAll),
                           ("反選", self._invert_selection), ("清除", self.chapter_grid.clearSelection)):
            tools.addWidget(button(text, slot))
        v.addLayout(tools)
        self.chapter_grid.itemSelectionChanged.connect(self._update_selected_count)
        v.addWidget(self.chapter_grid, 1)

        bar = QFrame()
        bar.setObjectName("bar")
        b = QHBoxLayout(bar)
        b.setContentsMargins(16, 10, 10, 10)
        b.setSpacing(12)
        self.selected_count_label = label("", "h2")
        put(self.selected_count_label, "已選 {n} 話", n=0)
        self.root_label = ElidedLabel("", "muted")
        self.download_btn = button("下載", self._on_download, icon="download", name="primary")
        b.addWidget(self.selected_count_label)
        b.addWidget(self.root_label, 1)
        b.addWidget(button("變更目錄", self._on_change_root))
        b.addWidget(self.download_btn)
        v.addWidget(bar)
        self._show_root()
        return w

    def _on_parse(self):
        url = self.url_input.text().strip()
        if not url:
            return
        # 上一次解析還沒跑完就蓋掉 self._parse_thread，舊 QThread 會在執行中被銷毀，
        # Qt 直接 abort。所以解析中拒絕重入，並把按鈕反灰。
        if self._parse_thread is not None and self._parse_thread.isRunning():
            self._log(tr("上一次解析還在進行中，請等它完成再試"))
            return
        self._pending_url = url
        self._log(tr("開始解析: {url}", url=url))
        t = _ParseThread(self.gw, self.registry, url)
        # 一律接到 bound method + QueuedConnection（不用 lambda）：保證槽在主執行緒跑
        t.done.connect(self._on_parsed, Qt.QueuedConnection)
        t.failed.connect(self._on_parse_failed, Qt.QueuedConnection)
        t.finished.connect(self._on_parse_finished, Qt.QueuedConnection)
        self._parse_thread = t
        self.parse_btn.setEnabled(False)
        put(self.parse_btn, "解析中…")
        t.start()

    def _on_parse_failed(self, msg: str):
        self._log(tr("[解析失敗] {reason}", reason=msg))
        QMessageBox.warning(self, tr("解析失敗"),
                            tr("讀不到這部漫畫的章節。\n\n{reason}", reason=msg[:400]))

    def _on_parse_finished(self):
        self.parse_btn.setEnabled(True)
        put(self.parse_btn, "解析")

    def _on_parsed(self, result, cfg):
        self._current_url = self._pending_url
        self._current_cfg = cfg
        self._current_title = result.comic_title or "untitled"
        self.title_label.setText(self._current_title)
        self.chapter_grid.clear()
        for ch in result.chapters:
            item = QListWidgetItem(ch.title)
            item.setData(Qt.UserRole, ch)
            item.setToolTip(ch.title)
            self.chapter_grid.addItem(item)
        self.chapter_grid.scrollToTop()
        self._update_selected_count()
        self._mark_downloaded()
        self._show_fresh(result.chapters)
        self._refresh_bookmark_btn()
        self._show_cover()
        self._want_cover(self._current_url, self._current_title)
        self.download_stack.setCurrentIndex(1)
        self._log(tr("解析完成: 《{title}》共 {n} 章", title=self._current_title, n=len(result.chapters)))

    def _show_fresh(self, chapters) -> None:
        """打開的是書籤：幫忙選好新的、還沒下載的話，並把目前列出的都記成看過。"""
        if not self._bookmarked(self._current_url):
            return
        fresh = {c.url for c in self.updates.new(self._current_url)}
        self.updates.seen(self._current_url, chapters)
        self.updates.save()
        self._refresh_bookmarks()
        picks = [it for it in self._chapter_items()
                 if it.data(Qt.UserRole).url in fresh and it.data(STATUS_ROLE) != "done"]
        if picks:
            for it in picks:
                it.setSelected(True)
            self.chapter_grid.scrollToItem(picks[0])
            self.info_label.setText(self.info_label.text() + tr("　新的 {n} 話已幫你選好", n=len(picks)))

    def _bookmarked(self, url: str) -> bool:
        return any(b.get("url") == url for b in self.bookmarks.all())

    def _chapter_items(self):
        return [self.chapter_grid.item(i) for i in range(self.chapter_grid.count())]

    def _mark_downloaded(self) -> None:
        """在章節格標出哪些已經下載（只看標記檔，不逐張檢查，所以很快）。"""
        items = self._chapter_items()
        if not items:
            return
        out = self.download_root / self._safe(self._current_title)
        exists = out.is_dir()
        done = some = 0
        for it in items:
            ch = it.data(Qt.UserRole)
            s = chapter_store.quick_status(out, self._safe(ch.title), ch.url) if exists else ""
            it.setData(STATUS_ROLE, s)
            it.setToolTip(ch.title + tr({"done": "　已下載", "some": "　有檔案，尚未核對是否齊全"}.get(s, "")))
            done += s == "done"
            some += s == "some"
        text = tr("{site}　共 {total} 話　已下載 {done} 話", site=self._current_cfg.name, total=len(items), done=done)
        if some:
            text += tr("　待核對 {n} 話", n=some)
        self.info_label.setText(text)

    def _select_new(self) -> None:
        self.chapter_grid.blockSignals(True)
        for it in self._chapter_items():
            it.setSelected(it.data(STATUS_ROLE) != "done")
        self.chapter_grid.blockSignals(False)
        self._update_selected_count()

    def _invert_selection(self):
        self.chapter_grid.blockSignals(True)
        for it in self._chapter_items():
            it.setSelected(not it.isSelected())
        self.chapter_grid.blockSignals(False)
        self._update_selected_count()

    def _update_selected_count(self):
        n = len(self.chapter_grid.selectedItems())
        put(self.selected_count_label, "已選 {n} 話", n=n)
        self.download_btn.setEnabled(n > 0)

    def _on_download(self):
        chapters = [it.data(Qt.UserRole) for it in self._chapter_items() if it.isSelected()]
        if not chapters:
            return
        # 自動用「下載根目錄 / 漫畫名」，不每次彈對話框
        target = self.download_root / self._safe(self._current_title)
        self._log(tr("加入任務：{title}（{n} 章）→ {path}", title=self._current_title, n=len(chapters), path=target))
        task = self.dl.add_task(self._current_cfg, self._current_title, chapters, target,
                                source_url=self._current_url)
        self.dl.start_task(task)
        self.history.add({
            "title": self._current_title,
            "url": self._current_url,
            "site": self._current_cfg.name,
            "site_key": self._current_cfg.key,
            "chapters": len(chapters),
            "path": str(target),
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        }, dedup_key="url")
        self._refresh_history()
        self.chapter_grid.clearSelection()
        self._go(PAGE_TASKS)

    def _show_root(self) -> None:
        put(self.root_label, "存到 {path}", path=self.download_root)

    def _on_change_root(self):
        out = QFileDialog.getExistingDirectory(self, tr("選擇下載根目錄"), str(self.download_root))
        if out:
            self.download_root = Path(out)
            self._show_root()
            self.settings_root_label.set_full(str(self.download_root))
            self._save_settings()
            self._mark_downloaded()
            self._log(tr("下載根目錄已設為: {path}", path=self.download_root))

    def _open_folder(self, folder: Path) -> None:
        folder = Path(folder)
        if not folder.is_dir():
            QMessageBox.information(self, tr("還沒有資料夾"),
                                    tr("這部漫畫還沒下載過，資料夾不存在：\n{path}", path=folder))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ---------- 下載任務頁 ----------
    def _build_tasks_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        head = QHBoxLayout()
        head.addWidget(label("下載任務", "h1"))
        head.addSpacing(8)
        self.tasks_summary = label("", "muted")
        head.addWidget(self.tasks_summary)
        head.addStretch()
        self.log_btn = button("日誌", self._toggle_log, icon="log")
        head.addWidget(self.log_btn)
        head.addWidget(button("清除已結束", self.dl.clear_finished))
        self.start_all_btn = button("全部開始", self.dl.start_all, icon="play", name="primary")
        head.addWidget(self.start_all_btn)
        v.addLayout(head)

        body = QWidget()
        body.setObjectName("scrollBody")
        self.cards_layout = QVBoxLayout(body)
        self.cards_layout.setContentsMargins(0, 0, 6, 0)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        empty = label("目前沒有任務。\n到「下載」頁選好章節，按「下載」就會出現在這裡。", "muted")
        empty.setAlignment(Qt.AlignCenter)
        self.tasks_stack = QStackedWidget()
        self.tasks_stack.addWidget(empty)
        self.tasks_stack.addWidget(scroll)
        v.addWidget(self.tasks_stack, 1)

        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("log")
        self.log_box.setReadOnly(True)
        self.log_box.setFixedHeight(170)
        # 限制畫面日誌最多 500 行，避免長時間下載累積數萬行吃記憶體
        self.log_box.setMaximumBlockCount(500)
        self.log_box.setVisible(bool(self._settings.get("show_log", False)))
        v.addWidget(self.log_box)
        return w

    def _toggle_log(self) -> None:
        show = self.log_box.isHidden()
        self.log_box.setVisible(show)
        self._settings["show_log"] = show
        self._save_settings()

    def _refresh_tasks(self):
        """任務增減或調序時重排卡片；進度變動只更新單張卡（見 _on_task_updated）。"""
        alive = {t.task_id for t in self.dl.tasks}
        for tid in [i for i in self._cards if i not in alive]:
            card = self._cards.pop(tid)
            self.cards_layout.removeWidget(card)
            card.hide()
            card.deleteLater()
        for i, task in enumerate(self.dl.tasks):
            card = self._cards.get(task.task_id)
            if card is None:
                card = TaskCard(task, self.covers)
                card.toggle.connect(self._on_task_toggle)
                card.open_folder.connect(lambda t: self._open_folder(t.out_dir))
                card.move.connect(self.dl.move)
                card.remove.connect(self.dl.remove)
                self._cards[task.task_id] = card
            if self.cards_layout.indexOf(card) != i:
                self.cards_layout.removeWidget(card)
                self.cards_layout.insertWidget(i, card)
            card.refresh()
        self.tasks_stack.setCurrentIndex(1 if self.dl.tasks else 0)
        self._refresh_summary()
        self._refresh_resume()
        self._save_tasks()

    def _save_tasks(self) -> None:
        """清單或狀態有變才寫檔；下載中的進度不寫，免得一直存。"""
        data = task_store.dump(self.dl.tasks) + self._orphan_tasks
        if self._closing or data == self._saved_tasks:
            return
        try:
            safe_json.save(self._tasks_path, data)
            self._saved_tasks = data
        except Exception as exc:  # noqa: BLE001
            self._log(tr("[警告] 儲存任務清單失敗: {reason}", reason=exc))

    # ---------- 上次沒下載完的 ----------
    def _refresh_resume(self) -> None:
        alive = {t.task_id for t in self.dl.tasks}
        self._interrupted = [t for t in self._interrupted
                             if t.task_id in alive and t.state == TaskState.STOPPED and not t._submitted]
        n = len(self._interrupted)
        self.resume_bar.setVisible(n > 0)
        if n:
            put(self.resume_label, "上次有 {n} 個任務還沒下載完" if n > 1 else "上次《{title}》還沒下載完",
                n=n, title=self._interrupted[0].title)

    def _on_resume(self) -> None:
        for t in list(self._interrupted):
            self.dl.start_task(t)
        self._refresh_tasks()
        self._go(PAGE_TASKS)

    def _refresh_summary(self) -> None:
        tasks = self.dl.tasks
        active = sum(1 for t in tasks if t.state == TaskState.RUNNING or t._submitted)
        put(self.tasks_summary, "{active} 個進行中，共 {total} 個" if tasks else "", active=active, total=len(tasks))
        self.start_all_btn.setEnabled(any(
            t.state != TaskState.DONE and t.state != TaskState.RUNNING and not t._submitted for t in tasks))
        if hasattr(self, "nav"):
            self._set_nav(PAGE_TASKS, active)

    def _on_task_toggle(self, task) -> None:
        if task.state == TaskState.RUNNING or task._submitted:
            self.dl.stop_task(task)
        else:
            self.dl.start_task(task)
        self._on_task_updated(task.task_id)

    def _on_task_updated(self, task_id: int):
        card = self._cards.get(task_id)
        if card is None:
            return
        card.refresh()
        self._refresh_summary()
        t = card.task
        if t.state != TaskState.RUNNING or t.done_chapters == 0:       # 只在開始與結束時存，不是每張圖都存
            self._refresh_resume()
            self._save_tasks()
        if t.state not in (TaskState.RUNNING, TaskState.QUEUED):
            # 網站抓不到封面時，下載完就能改用第一頁當封面
            self._want_cover(t.source_url, t.title, str(t.out_dir), again=True)
            if self.pages.currentIndex() == PAGE_DOWNLOAD:
                self._mark_downloaded()

    # ---------- 歷史頁、書籤頁 ----------
    def _build_wall_page(self, title: str, hint: str, empty: str, extra) -> tuple[QWidget, CoverWall]:
        w = QWidget()
        v = QVBoxLayout(w)
        head = QHBoxLayout()
        head.addWidget(label(title, "h1"))
        head.addSpacing(8)
        w.hint = ElidedLabel("", "muted")
        if hint:
            put(w.hint, hint)
        head.addWidget(w.hint, 1)
        wall = CoverWall(self.covers, empty)
        wall.itemActivated.connect(lambda it: self._open_comic(it.data(Qt.UserRole)))
        need_pick = [button("讀取章節", lambda: self._open_comic(wall.current()))]
        head.addWidget(need_pick[0])
        for text, slot, picks in extra(wall):
            b = button(text, slot)
            if picks:
                need_pick.append(b)
            head.addWidget(b)

        def sync():
            for b in need_pick:
                b.setEnabled(wall.current() is not None)
        wall.itemSelectionChanged.connect(sync)
        sync()
        v.addLayout(head)
        v.addWidget(wall, 1)
        return w, wall

    def _build_history_page(self) -> QWidget:
        page, self.history_wall = self._build_wall_page(
            "歷史", "點兩下重新讀取章節", "還沒有下載紀錄。",
            lambda wall: (("開啟資料夾", lambda: self._open_folder(wall.current()["path"]), True),
                          ("清空歷史", self._on_clear_history, False)))
        return page

    def _refresh_history(self):
        records = self.history.all()

        def sub(rec):
            return tr("{date}　{n} 話", date=rec.get("time", "")[:10], n=rec.get("chapters", ""))
        self.history_wall.fill(records, sub)
        self.recent_wall.fill(records[:12], sub)
        self.start_title.setVisible(bool(records))
        self.start_hint.setVisible(bool(records))
        for rec in records[:12]:
            self._want_cover(rec.get("url", ""), rec.get("title", ""), rec.get("path"))

    def _on_clear_history(self):
        if QMessageBox.question(self, tr("清空歷史"), tr("清空所有下載歷史？已下載的檔案不會被刪除。")) == QMessageBox.Yes:
            self.history.clear()
            self._refresh_history()

    def _build_bookmarks_page(self) -> QWidget:
        page, self.bookmarks_wall = self._build_wall_page(
            "書籤", "", "還沒有書籤。\n讀取漫畫後按「加入書籤」，有新的一話就會在這裡標出來。",
            lambda wall: (("移除書籤", self._on_bookmark_delete, True),))
        self.bookmark_hint = page.hint
        self.check_btn = button("檢查更新", self._on_check_clicked, name="primary")
        page.layout().itemAt(0).layout().addWidget(self.check_btn)
        return page

    def _refresh_bookmarks(self):
        """有新話的排前面，其餘維持加入順序。"""
        records = sorted(self.bookmarks.all(), key=lambda r: not self.updates.new(r.get("url", "")))
        self.bookmarks_wall.fill(records, self._bookmark_note, self._bookmark_new)
        self._refresh_bookmark_status()

    def _bookmark_new(self, rec: dict) -> int:
        return len(self.updates.new(rec.get("url", "")))

    def _bookmark_note(self, rec: dict) -> str:
        url = rec.get("url", "")
        fresh = self.updates.new(url)
        if fresh:
            return tr("新：{title}", title=fresh[0].title)
        if self.updates.error(url):
            return tr("上次檢查失敗")
        return tr("沒有新的") if self.updates.checked(url) else tr("{date} 加入", date=rec.get("time", "")[:10])

    def _refresh_bookmark_status(self, step: int = 0, total: int = 0) -> None:
        records = self.bookmarks.all()
        n = sum(1 for r in records if self._bookmark_new(r))
        text = tr("{n} 部有新的一話", n=n) if n else tr("點兩下讀取章節")
        busy = self._checker is not None
        if busy:
            text = tr("正在檢查 {step} / {total}", step=step, total=total) if total else tr("正在檢查…")
        elif records and (last := max(self.updates.checked(r.get("url", "")) for r in records)):
            text += tr("　{time} 檢查過", time=time.strftime("%m-%d %H:%M", time.localtime(last)))
        self.bookmark_hint.set_full(text)
        put(self.check_btn, "停止檢查" if busy else "檢查更新")
        self.check_btn.setEnabled(not self._checker.cancel.is_set() if busy else bool(records))
        if hasattr(self, "nav"):
            self._set_nav(PAGE_BOOKMARKS, n)

    # ---------- 檢查書籤更新 ----------
    def _auto_check(self) -> None:
        if self._settings.get("auto_check", True):
            self._start_check([r["url"] for r in self.bookmarks.all() if r.get("url") and self.updates.due(r["url"])])

    def _on_check_clicked(self) -> None:
        if self._checker is not None:
            self._checker.cancel.set()              # 等手上這一部問完就停
            self._refresh_bookmark_status()
        else:
            self._start_check([r["url"] for r in self.bookmarks.all() if r.get("url")])

    def _start_check(self, urls: list[str]) -> None:
        if not urls or self._checker is not None:
            return
        self._log(tr("檢查書籤更新: {n} 部", n=len(urls)))
        c = UpdateChecker([(u, self.registry.resolve(u)) for u in urls], self.gw.policy, logger=self._log)
        c.result.connect(self._on_check_result, Qt.QueuedConnection)
        c.progress.connect(self._refresh_bookmark_status, Qt.QueuedConnection)
        c.finished.connect(self._on_check_finished, Qt.QueuedConnection)
        self._checker = c
        self._refresh_bookmark_status()
        c.start()

    def _on_check_result(self, url: str, chapters, reason: str) -> None:
        rec = next((r for r in self.bookmarks.all() if r.get("url") == url), None)
        if rec is None:                             # 檢查途中被移除了
            return
        if chapters is None:
            self.updates.fail(url, reason)
            self._log(tr("《{title}》檢查更新失敗: {reason}", title=rec.get("title", ""), reason=reason))
        else:
            fresh = self.updates.record(url, chapters)
            if fresh:
                self._log(tr("《{title}》有 {n} 話新的: {names}", title=rec.get("title", ""), n=len(fresh),
                             names=[c.title for c in fresh[:10]]))
        self.bookmarks_wall.relabel(self._bookmark_note, self._bookmark_new)

    def _on_check_finished(self) -> None:
        self._checker.wait()        # finished 發出時執行緒還在收尾，這時丟掉物件 Qt 會直接 abort
        self._checker = None
        self.updates.save()
        self._refresh_bookmarks()

    def _refresh_bookmark_btn(self) -> None:
        have = self._bookmarked(self._current_url)
        put(self.bookmark_btn, "已加入書籤" if have else "加入書籤")
        self.bookmark_btn.setEnabled(not have)

    def _on_add_bookmark(self):
        if not self._current_url:
            return
        self.bookmarks.add({
            "title": self._current_title,
            "url": self._current_url,
            "site": self._current_cfg.name,
            "site_key": self._current_cfg.key,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        }, dedup_key="url")
        self.updates.seen(self._current_url, [it.data(Qt.UserRole) for it in self._chapter_items()])
        self.updates.save()
        self._refresh_bookmarks()
        self._refresh_bookmark_btn()
        self._log(tr("已加入書籤: {title}", title=self._current_title))

    def _on_bookmark_delete(self):
        rec = self.bookmarks_wall.current()
        if rec:
            self.bookmarks.remove("url", rec.get("url"))
            self.updates.forget(rec.get("url"))
            self.updates.save()
            self._refresh_bookmarks()
            self._refresh_bookmark_btn()

    def _open_comic(self, rec: dict | None) -> None:
        """從封面牆回到下載頁並自動讀取章節。"""
        if rec and rec.get("url"):
            self._go(PAGE_DOWNLOAD)
            self.url_input.setText(rec["url"])
            self._on_parse()

    # ---------- 設定頁 ----------
    def _build_settings_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(label("設定", "h1"))
        body = QWidget()
        body.setObjectName("scrollBody")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        v.addWidget(scroll)
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(14)

        def note(text: str) -> QLabel:
            w = label(text, "muted")
            w.setWordWrap(True)         # 英文比較長；不換行會把整頁撐寬，右邊的按鈕就看不到
            return w

        def card(title: str, hint: str, *widgets) -> None:
            c = QFrame()
            c.setObjectName("card")
            row = QHBoxLayout(c)
            row.setContentsMargins(18, 14, 14, 14)
            row.setSpacing(8)
            text = QVBoxLayout()
            text.setSpacing(3)
            text.addWidget(label(title, "h2"))
            text.addWidget(hint if isinstance(hint, QWidget) else note(hint))
            row.addLayout(text, 1)
            for x in widgets:
                row.addWidget(x)
            v.addWidget(c)

        self.settings_root_label = ElidedLabel(str(self.download_root), "muted")
        card("下載位置", self.settings_root_label,
             button("開啟", lambda: self._open_folder(self.download_root)),
             button("變更", self._on_change_root))

        card("同時下載幾部漫畫", "建議 1–3。",
             *self._stepper(self._concurrent, self._set_concurrent))
        speed = QFrame()
        speed.setObjectName("card")
        box = QVBoxLayout(speed)
        box.setContentsMargins(18, 14, 14, 14)
        box.setSpacing(3)
        box.addWidget(label("各網站的下載速度", "h2"))
        box.addWidget(note(
            "同時抓越多、休息越短，下載越快，但網站的負擔越重，也越容易被暫時封鎖。"
            "數字是整個網站合計，不管同時下載幾部。"))
        box.addSpacing(8)
        self.speed_rows = QVBoxLayout()
        self.speed_rows.setSpacing(14)
        box.addLayout(self.speed_rows)
        v.addWidget(speed)

        card("自動檢查書籤更新", "打開程式時檢查，之後每 6 小時一次。關閉後仍可在書籤頁手動檢查。",
             *self._choices(((True, "開啟（開關）"), (False, "關閉（開關）")),
                            bool(self._settings.get("auto_check", True)), self._set_auto_check))
        card("外觀", "晚上用深色比較不刺眼。",
             *self._choices((("system", "跟隨系統"), ("light", "淺色"), ("dark", "深色")),
                            self._settings.get("theme", "system"), self._set_theme))
        v.addStretch()
        return w

    def _choices(self, options, current, on_pick, name: str = "seg") -> list:
        """一排只能選一個的按鈕。options 是 [(值, 文字)]。"""
        group, buttons = QButtonGroup(self), []
        for value, text in options:
            b = button(text, lambda v=value: on_pick(v), name=name)
            b.setCheckable(True)
            b.setChecked(value == current)
            group.addButton(b)
            buttons.append(b)
        return buttons

    @staticmethod
    def _stepper(value: int, on_change, low: int = 1, high: int = 8) -> tuple:
        """「− 數字 +」三個元件，數值夾在 low～high。"""
        num = label("", "h2")
        num.setAlignment(Qt.AlignCenter)
        num.setFixedWidth(28)

        def show(n: int) -> None:
            num.setText(str(n))
            minus.setEnabled(n > low)
            plus.setEnabled(n < high)

        def step(delta: int) -> None:
            n = max(low, min(high, int(num.text()) + delta))
            show(n)
            on_change(n)
        minus = button("−", lambda: step(-1), tip="減少")
        plus = button("+", lambda: step(1), tip="增加")
        for b in (minus, plus):
            b.setAutoRepeat(True)           # 按住不放就一直加減
            b.setAutoRepeatDelay(400)
            b.setAutoRepeatInterval(90)
        show(value)
        return minus, num, plus

    def _set_concurrent(self, n: int) -> None:
        self._concurrent = n
        self.dl.set_max_concurrent(n)
        self._settings["max_concurrent"] = n
        self._save_settings()
        self._log(tr("同時下載 {n} 部漫畫", n=n))

    def _refresh_speed_rows(self) -> None:
        """依目前啟用的站台重建速度設定，一站一列。"""
        while self.speed_rows.count():
            old = self.speed_rows.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for cfg in self.registry.all_sites():
            if not cfg.enabled:
                continue
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 4, 0)
            h.setSpacing(20)
            h.addWidget(ElidedLabel(cfg.name), 1)
            sp = self.dl.speed_of(cfg.key)
            fields = [("同時抓圖", "images", 1, MAX_IMAGE_WORKERS), ("每話休息（秒）", "rest", 0, MAX_REST)]
            if has_parallel_lookup(cfg):                    # 不是每站都有，放最左邊，其他欄才會上下對齊
                fields.insert(0, ("同時查網址", "lookups", 1, MAX_LOOKUP_WORKERS))
            for text, field, low, high in fields:
                col = QGridLayout()                         # 標題放數字上面，視窗縮到最小才放得下
                col.setHorizontalSpacing(4)
                col.setVerticalSpacing(4)
                title = label(text, "muted")
                title.setAlignment(Qt.AlignCenter)
                title.setMinimumWidth(124)
                col.addWidget(title, 0, 0, 1, 3)
                for i, x in enumerate(self._stepper(
                        getattr(sp, field), lambda n, k=cfg.key, f=field: self._set_speed(k, **{f: n}),
                        low=low, high=high)):
                    col.addWidget(x, 1, i, Qt.AlignCenter)
                h.addLayout(col)
            row.setObjectName(f"speed_{cfg.key}")
            self.speed_rows.addWidget(row)

    def _set_speed(self, key: str, **change) -> None:
        sp = replace(self.dl.speed_of(key), **change)
        self.dl.site_speed[key] = sp        # 下一話開始生效
        self._settings.setdefault("site_speed", {})[key] = asdict(sp)
        self._save_settings()
        self._log(tr("{site}：同時抓圖 {images} 張，同時查網址 {lookups} 個，每話休息 {rest} 秒",
                     site=key, **asdict(sp)))

    def _first_language(self) -> str:
        """還沒選過語言時：全新安裝看系統語言；從舊版升級的維持中文，不要突然變掉。"""
        used = self._settings or (self.base_dir / "history.json").exists() or (self.base_dir / "bookmarks.json").exists()
        return "zh" if used else lang.system_language()

    def _set_language(self, code: str) -> None:
        self._settings["language"] = code
        self._save_settings()
        lang.use(code)
        lang.retranslate(self)
        # 由資料組出來的文字沒有記在元件上，重新算一次
        for page in range(self.pages.count()):
            self._set_nav(page)
        self._set_table_header()
        self._refresh_sites_table()
        self._refresh_history()
        self._refresh_bookmarks()
        self._refresh_tasks()
        self._mark_downloaded()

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

    # ---------- 站台管理頁 ----------
    def _build_sites_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        head = QHBoxLayout()
        head.addWidget(label("站台管理", "h1"))
        head.addStretch()
        for text, slot in (("重新載入", self._on_reload_sites), ("刪除", self._on_delete_site),
                           ("編輯", self._on_edit_site)):
            head.addWidget(button(text, slot))
        head.addWidget(button("新增站台", self._on_add_site, name="primary"))
        v.addLayout(head)
        self.sites_table = QTableWidget(0, 4)
        self._set_table_header()
        self.sites_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.sites_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.sites_table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.sites_table.horizontalHeader().setHighlightSections(False)
        self.sites_table.verticalHeader().hide()
        self.sites_table.setShowGrid(False)
        self.sites_table.verticalHeader().setDefaultSectionSize(44)
        self.sites_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sites_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.sites_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.sites_table.doubleClicked.connect(lambda _i: self._on_edit_site())
        v.addWidget(self.sites_table, 1)
        return w

    def _set_table_header(self) -> None:
        self.sites_table.setHorizontalHeaderLabels([tr(x) for x in ("代號", "名稱", "狀態", "網址規則")])

    def _refresh_sites_table(self):
        self.sites_table.setRowCount(0)
        for cfg in self.registry.all_sites():
            r = self.sites_table.rowCount()
            self.sites_table.insertRow(r)
            self.sites_table.setItem(r, 0, QTableWidgetItem(cfg.key))
            self.sites_table.setItem(r, 1, QTableWidgetItem(cfg.name))
            self.sites_table.setItem(r, 2, QTableWidgetItem(tr("啟用" if cfg.enabled else "停用")))
            self.sites_table.setItem(r, 3, QTableWidgetItem(", ".join(cfg.url_patterns)))
        self._refresh_speed_rows()

    def _selected_site_key(self) -> str | None:
        rows = {i.row() for i in self.sites_table.selectedIndexes()}
        if not rows:
            return None
        return self.sites_table.item(min(rows), 0).text()

    def _on_add_site(self):
        dlg = SiteEditor(parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            if not cfg.key:
                QMessageBox.warning(self, tr("錯誤"), tr("站台代號不可為空"))
                return
            self.registry.sites[cfg.key] = cfg
            self.registry.save(cfg)
            self._refresh_sites_table()

    def _on_edit_site(self):
        key = self._selected_site_key()
        if not key:
            return
        dlg = SiteEditor(self.registry.sites[key], parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            self.registry.sites[cfg.key] = cfg
            self.registry.save(cfg)
            self._refresh_sites_table()

    def _on_delete_site(self):
        key = self._selected_site_key()
        if not key:
            return
        if QMessageBox.question(self, tr("確認"), tr("刪除站台設定「{key}」？", key=key)) == QMessageBox.Yes:
            self.registry.delete(key)
            self._refresh_sites_table()

    def _on_reload_sites(self):
        self.registry.load()
        self._refresh_sites_table()
        self._log(tr("已重新載入站台設定"))

    # ---------- 共用 ----------
    def _log(self, msg: str):
        """
        執行緒安全的日誌入口——任何執行緒都可以呼叫（主執行緒、解析執行緒、下載 worker、plugin）。

        1. 寫檔案：Python logging 本身有鎖，可在呼叫端執行緒直接寫，當機也留得住。
        2. 畫面：絕不在這裡直接碰 log_box；一律 emit 給住在主執行緒的橋接物件，
           由 Qt 排隊交給主執行緒的 _append_log_box 去 appendPlainText。
        """
        try:
            from core.applog import get_logger
            get_logger().info(msg)
        except Exception:  # noqa: BLE001
            pass
        bridge = getattr(self, "_log_bridge", None)
        if bridge is None:
            return
        try:
            bridge.line.emit(msg)
        except RuntimeError:
            # 視窗已關閉、C++ 物件已釋放（例如關窗時 worker 還在收尾）：檔案日誌已寫，忽略即可
            pass

    def _append_log_box(self, msg: str):
        """只會在主執行緒被呼叫（由 _UiLogBridge 的 QueuedConnection 保證）。"""
        if threading.current_thread() is not threading.main_thread():
            # 理論上不可能發生；萬一未來有人改壞連線方式，寧可丟訊息也不要 segfault
            return
        box = getattr(self, "log_box", None)
        if box is not None:
            box.appendPlainText(msg)

    def closeEvent(self, event):
        """
        關窗時先叫所有下載任務停下、等背景執行緒結束，最多等幾秒。
        避免背景執行緒還在跑、主視窗已被銷毀造成的收尾當機。
        網站完全沒回應時等不到，剩下的交給 main.py：見 still_busy()。
        """
        self._check_timer.stop()
        self._save_tasks()                      # 停下來之前先存，才分得出哪些是被關閉打斷的
        self._closing = True
        try:
            if self._checker is not None:
                self._checker.cancel.set()
            for t in list(self.dl.tasks):
                self.dl.stop_task(t)
            self.gw.cancel.set()                # 解析章節如果正在等重試，也一起放棄
            self.covers.cancel()
            self.dl.pool.waitForDone(2000)
            self.covers.pool.waitForDone(500)
            if self._parse_thread is not None and self._parse_thread.isRunning():
                self._parse_thread.wait(500)
            if self._checker is not None:
                self._checker.wait(500)
                self.updates.save()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)

    def still_busy(self) -> bool:
        """關窗後是否還有背景執行緒卡在等網站回應。"""
        return (self.dl.pool.activeThreadCount() > 0 or self.covers.pool.activeThreadCount() > 0
                or any(th is not None and th.isRunning() for th in (self._parse_thread, self._checker)))

    @staticmethod
    def _safe(name: str) -> str:
        for ch in '\\/:*?"<>|':
            name = name.replace(ch, "_")
        return name.strip() or "untitled"
