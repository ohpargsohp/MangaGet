"""gui/main_window.py — 主視窗：左側導覽、下載、任務、歷史、書籤。設定與站台管理在 settings_pages.py"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget,
)

from core import chapter_store, safe_json, task_store, updater
from core.chapter_store import safe_name
from core.download_manager import DownloadManager, DownloadTask, SiteSpeed, TaskState
from core.http_gateway import HttpGateway, HttpPolicy
from core.i18n import LANGUAGES, language, tr
from core.json_store import JsonListStore
from core.parser_engine import reading_order, typo_urls
from core.planner import Pace
from core.shelf import Shelf, record_id
from core.site_registry import SiteRegistry
from core.sources import SourceBook
from core.updates import UpdateBook, UpdateChecker
from core.version import CHECK_EVERY, DOWNLOAD_PAGE, VERSION, VersionChecker
from gui.ai_manage import AiManage
from gui.ai_page import AiPage
from gui.ai_tools import AiTools
from gui import lang, theme
from gui.cbz_page import CbzPage
from gui.covers import CoverStore
from gui.parse_thread import ParseThread
from gui.saved import SavedCounts
from gui.search_page import SearchPage, looks_like_url
from gui.settings_pages import SettingsPages
from gui.shelf import CoverWall, Hero
from gui.shelf_page import GrabDialog, ShelfPage
from gui.task_cards import TaskCard, group_of, make_card
from gui.update_dialog import UpdateDialog
from gui.verify_part import VerifyPart
from gui.widgets import (
    EDGE, STATUS_ROLE, ChapterGrid, ElidedLabel, NavButton, Toast, UrlBar, button, choices, label, put, scroll_area,
)

PAGE_DOWNLOAD, PAGE_TASKS, PAGE_HISTORY, PAGE_BOOKMARKS, PAGE_CBZ, PAGE_AI, PAGE_SITES, PAGE_SETTINGS = range(8)
MARGINS = (22, 22, 8, 0)          # 每頁的邊界；標題列和封面自己再往內縮 10，左邊才會對齊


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


class MainWindow(QMainWindow, SettingsPages, SearchPage, ShelfPage, CbzPage, AiPage, VerifyPart, AiTools, AiManage):

    def __init__(self, base_dir: Path):
        super().__init__()
        self.base_dir = base_dir
        self.setMinimumSize(860, 560)
        room = QGuiApplication.primaryScreen().availableGeometry()      # 筆電放大 150% 時可能只有 1280×680
        self.resize(min(1180, room.width() - 40), min(800, room.height() - 50))

        # 日誌橋接必須最先建立：下面的 registry.load() 就會呼叫 _log。
        # 以 self 為 parent，生命週期跟著視窗、住在主執行緒。
        self._log_bridge = _UiLogBridge(self)
        self._log_bridge.line.connect(self._append_log_box, Qt.QueuedConnection)
        self._parse_thread: ParseThread | None = None
        self._current_url = ""
        self._current_title = ""
        self._current_cfg = None
        self._why: tuple[str, dict] | None = None

        # 語言要最先決定，後面載入站台時的日誌才會是對的語言
        self._settings_path = base_dir / "settings.json"
        self._settings = self._load_settings()
        lang.use(self._settings.get("language") or self._first_language())
        lang.bind(self, "setWindowTitle", "MangaGet — 漫畫下載器")

        self.registry = SiteRegistry(base_dir / "sites", logger=self._log)
        self.registry.load()
        if isinstance(order := self._settings.get("site_order"), list):
            self.registry.order = [str(k) for k in order]
        self.gw = HttpGateway(HttpPolicy(), logger=self._log)
        self.dl = DownloadManager(self.gw)
        self.dl.page_interval = lambda key: float(getattr(self.registry.sites.get(key), "page_interval", 0) or 0)
        # 顯式用 QueuedConnection：下載 worker 在背景執行緒 emit 這些 signal，
        # 佇列連接強制槽函式一定在「主執行緒的事件迴圈」執行。這是 PySide6 的鐵律——
        # 若讓槽在 worker 執行緒碰 UI，會直接 C 層 segfault、視窗瞬間消失且沒有任何
        # Python 錯誤。（signal 之外還有「直接函式呼叫」這條路，見 _UiLogBridge 與 _log。）
        self.dl.signals.task_updated.connect(self._on_task_updated, Qt.QueuedConnection)
        self.dl.signals.task_list_changed.connect(self._refresh_tasks, Qt.QueuedConnection)
        self.dl.signals.log.connect(self._log, Qt.QueuedConnection)
        self.dl.signals.chapter_ready.connect(self._cbz_chapter_ready, Qt.QueuedConnection)

        # 歷史與書籤：共用 JSON 清單持久化，存在 exe 旁邊
        self.history = JsonListStore(base_dir / "history.json", logger=self._log)
        self.bookmarks = JsonListStore(base_dir / "bookmarks.json", logger=self._log)
        self.shelf = Shelf(base_dir / "shelf.json", logger=self._log)
        self.updates = UpdateBook(base_dir / "updates.json", logger=self._log)
        self.sources = SourceBook(base_dir / "cache" / "sources.json", logger=self._log)
        self._checker: UpdateChecker | None = None
        self.covers = CoverStore(base_dir / "cache" / "covers", self.gw, self.registry, self, self.dl.gate_of)
        self.covers.ready.connect(self._on_cover_ready)
        self._setup_search()
        self.saved = SavedCounts(self)
        self.saved.changed.connect(self._refresh_shelf)
        self._version_checker: VersionChecker | None = None

        self.download_root = Path(self._settings.get("download_root") or (base_dir / "Comic"))
        if self.shelf.first_time:                   # v21 以前書架是借用歷史，第一次用 v22 時搬過來
            self.shelf.move_in(self.history.all(), self.bookmarks.all(), self._folder_of)
        self._setup_intros()
        self._setup_cbz()
        self._setup_verify()
        self._setup_ai()
        # v12-v13 只有一個全域張數：當作各站的起始值，之後各站分開調整
        self.dl.default_speed = SiteSpeed(images=self._settings.get("image_workers", 4)).clamped()
        self.dl.pace = Pace(base_dir / "cache" / "pace.json")
        if isinstance(total := self._settings.get("total_comics"), int):
            self.dl.set_total(total)
        self._settings.pop("level_sites", None)      # v26 的「放慢快的網站」，v27 拿掉了
        for key, sp in self._settings.get("site_speed", {}).items():
            self.dl.site_speed[key] = replace(self.dl.speed_of(key), **{     # v24 以前沒有 comics，用這個網站的預設
                k: sp[k] for k in ("comics", "images", "lookups", "rest") if k in sp}).clamped()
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
                      self._build_bookmarks_page, self._build_cbz_page, self._build_ai_page, self._build_sites_page, self._build_settings_page):
            page = build()
            page.setObjectName("page")
            if build != self._build_download_page:          # 下載頁自己管邊界：漫畫頁的橫幅要貼齊視窗
                page.layout().setContentsMargins(*MARGINS)
                page.layout().setSpacing(14)
            self.pages.addWidget(page)
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_side())
        h.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.toast = Toast(root)
        self._leftovers: list = []                  # 視窗已經不需要、但還在等網站回應的執行緒

        self._refresh_sites()
        self._refresh_lists()
        self._refresh_tasks()
        self._refresh_version()
        self._go(PAGE_DOWNLOAD)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme)
        # 開啟後先讓畫面出來再檢查；程式一直開著時，每半小時看看有沒有到期的
        QTimer.singleShot(3000, self._auto_check)
        QTimer.singleShot(5000, self._auto_check_version)
        self._check_timer = QTimer(self)
        self._check_timer.timeout.connect(self._auto_check)
        self._check_timer.timeout.connect(self._auto_check_version)
        self._check_timer.start(30 * 60 * 1000)
        if self._ai_on():
            self.ai.start()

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
        side.setFixedWidth(196)
        v = QVBoxLayout(side)
        v.setContentsMargins(14, 22, 14, 16)
        v.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        pm = theme.logo(56)
        pm.setDevicePixelRatio(2)
        logo.setPixmap(pm)
        brand.addSpacing(8)
        brand.addWidget(logo)
        brand.addWidget(label("MangaGet", "brand"), 1)
        v.addLayout(brand)
        v.addSpacing(16)
        self.nav = QButtonGroup(self)
        for i, icon in enumerate(("shelf", "tasks", "history", "bookmark", "cbz", "ai", "sites", "settings")):
            b = NavButton(icon)
            self.nav.addButton(b, i)
            if i == PAGE_SITES:
                v.addStretch()
            v.addWidget(b)
            self._set_nav(i)
        self.nav.idClicked.connect(self._go)
        v.addSpacing(10)
        self.new_version_btn = button("", self._on_version_clicked, name="soft", tip="下載、換成新版，再重新打開")
        v.addWidget(self.new_version_btn)
        v.addSpacing(4)
        # 兩種語言都用自己的寫法，看不懂目前語言的人也找得到
        langs = choices(LANGUAGES.items(), language(), self._set_language, name="sideTray")
        self.lang_buttons = langs.buttons
        v.addWidget(langs)
        ver = label(f"v{VERSION}", "muted")
        ver.setAlignment(Qt.AlignCenter)
        v.addWidget(ver)
        return side

    def _set_nav(self, page: int, n: int = 0) -> None:
        """側欄文字；n 大於 0 時在右邊標數量。"""
        self.nav.button(page).show_text(tr(("書架", "下載任務", "歷史", "書籤", "CBZ", "AI", "站台管理", "設定")[page]), n)

    def _go(self, page: int) -> None:
        self.nav.button(page).setChecked(True)
        self.pages.setCurrentIndex(page)
        if page == PAGE_DOWNLOAD:
            (self.chapter_grid if self.download_stack.currentIndex() else self.url_input).setFocus()
            self._mark_downloaded()
        else:
            {PAGE_HISTORY: self.history_wall, PAGE_BOOKMARKS: self.bookmarks_wall}.get(page, self.pages).setFocus()
        self._refresh_shelf()
        if page == PAGE_CBZ:
            self._cbz_look()
        if page == PAGE_AI:
            self._ai_show_apps()                    # 可能剛裝了別的 AI 程式，或自己改過設定檔
            self._ai_show_log()
        if page in (PAGE_DOWNLOAD, PAGE_HISTORY):
            self._count_saved()                     # 使用者可能自己在檔案總管搬過、刪過
        if page in (PAGE_HISTORY, PAGE_BOOKMARKS):
            # 打開這頁才去補封面，平常啟動不多連網
            for rec in (self.history if page == PAGE_HISTORY else self.bookmarks).all():
                self._want_cover(rec.get("url", ""), rec.get("title", ""), rec.get("path"))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "hero"):
            self.hero.fit(self.height(), self.width())
        if hasattr(self, "toast"):
            self.toast.place()

    # ---------- 新版 ----------
    def _auto_check_version(self) -> None:
        since = time.time() - self._settings.get("version_checked", 0)
        if not self._closing and self._settings.get("version_check", True) and not 0 <= since < CHECK_EVERY:
            self._check_version()

    def _check_version(self) -> None:
        if self._version_checker is not None:
            return
        c = VersionChecker(self.gw.policy)
        c.found.connect(self._on_version_found, Qt.QueuedConnection)
        c.finished.connect(self._on_version_checked, Qt.QueuedConnection)
        self._version_checker = c
        self._refresh_version()
        c.start()

    def _on_version_found(self, latest: int) -> None:
        self._version_failed = not latest
        if latest:                                  # 問不到就下次再問，保留原本知道的
            if latest > max(VERSION, self._settings.get("latest_version", 0)):
                self._log(tr("MangaGet 有新版 v{n}", n=latest))
            self._settings.update(latest_version=latest, version_checked=time.time())
            self._save_settings()

    def _on_version_checked(self) -> None:
        self._version_checker.wait()                # 理由同 _on_check_finished
        self._version_checker = None
        self._refresh_version()

    def _refresh_version(self) -> None:
        """側欄的新版提醒，和設定頁那一行。"""
        latest = self._settings.get("latest_version", 0)
        newer = latest > VERSION
        self.new_version_btn.setVisible(newer)
        if newer:
            put(self.new_version_btn, "更新到 v{n}", n=latest)
        busy = self._version_checker is not None
        text = "目前是 v{n}。"
        if busy:
            text = "目前是 v{n}。正在檢查…"
        elif newer:
            text = "目前是 v{n}，最新是 v{latest}。按「更新」就會自己下載、換成新版，書籤和設定都會留著。"
        elif getattr(self, "_version_failed", False):
            text = "目前是 v{n}。這次問不到 GitHub，晚點再試。"
        elif latest:
            text = "目前是 v{n}，已經是最新版。"
        put(self.version_hint, text, n=VERSION, latest=latest)
        put(self.version_btn, "更新" if newer else "檢查新版")
        self.version_btn.setEnabled(not busy)

    def _on_version_clicked(self) -> None:
        if self._settings.get("latest_version", 0) > VERSION:
            self._update_now()
        else:
            self._check_version()

    def _can_update(self) -> bool:
        """打包好的 Windows 版、而且資料夾寫得進去，才能自己更新。"""
        if not getattr(sys, "frozen", False) or sys.platform != "win32":
            return False
        try:
            (test := self.base_dir / ".write-test").touch()
            test.unlink()
            return True
        except OSError:
            return False

    def _update_now(self) -> None:
        """一鍵更新：下載 → 關掉自己 → helper 換成新版 → 重新打開。不能自己更新的，改開下載頁。"""
        if not self._can_update():
            self.toast.say("這裡不能自動更新，已經幫你打開下載頁面")
            self._open_download_page()
            return
        self._log(tr("開始更新到 v{n}", n=self._settings.get("latest_version", 0)))
        d = UpdateDialog(self, self._settings.get("latest_version", 0))
        ok = d.exec()
        why = d.why
        d.deleteLater()
        if ok:
            self._settings["resume"] = [t.source_url for t in self.dl.tasks if t._submitted or t.state == TaskState.RUNNING]
            self._save_settings()
            self.close()
        elif why:
            self._log(tr("更新沒有完成：{reason}", reason=why))
            box = QMessageBox(QMessageBox.Warning, tr("更新沒有完成"),
                              tr("{reason}\n\n現在的版本沒有動到，可以繼續用。也可以自己到下載頁面抓新版。", reason=why), parent=self)
            page = box.addButton(tr("開啟下載頁面"), QMessageBox.ActionRole)
            box.addButton(tr("關閉"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is page:
                self._open_download_page()

    def after_start(self, updated: bool) -> None:
        """視窗出現之後做的事：告訴 helper 新版開好了、清掉更新的暫存檔、更新前正在抓的接著抓。"""
        QTimer.singleShot(500, lambda: updater.say_ok(self.base_dir))
        why = updater.why_failed(self.base_dir)
        if why:
            self._log(tr("更新沒有完成：{reason}", reason=why))
            self.toast.say("更新沒有成功，已經換回 v{n}。{reason}", n=VERSION, reason=why)
        elif updated:
            self.toast.say("已經更新到 v{n}", n=VERSION)
        self._cbz_resume()
        if updater.home(self.base_dir).exists():
            QTimer.singleShot(12000, lambda: updater.clean_up(self.base_dir))
        if urls := self._settings.pop("resume", None):
            self._save_settings()
            with self.dl.batch():                   # 只接更新前正在抓的；原本就停著的照舊等使用者按
                for t in [t for t in self._interrupted if t.source_url in urls]:
                    self.dl.start_task(t)
            self._refresh_tasks()

    @staticmethod
    def _open_download_page() -> None:
        QDesktopServices.openUrl(QUrl(DOWNLOAD_PAGE))

    # ---------- 封面 ----------
    def _folder_of(self, rec: dict) -> Path:
        """這部漫畫放在哪。書架上記的為準；記的那個磁碟或上層資料夾不見了，才照名稱放到下載根目錄。"""
        path = rec.get("path") or (self.shelf.get(rec.get("url", "")) or {}).get("path")
        if path and Path(path).parent.is_dir():
            return Path(path)
        return self.download_root / safe_name(rec.get("title", ""))

    def _current_folder(self) -> Path:
        """正在看的這部漫畫放在哪。"""
        return self._folder_of({"title": self._current_title, "url": self._current_url})

    def _count_saved(self) -> None:
        self.saved.count(self._folder_of(r) for r in self.shelf.all())

    def _want_cover(self, url: str, title: str, path: str | None = None, *, again: bool = False, image: str = "") -> None:
        self.covers.request(url, self._folder_of({"path": path, "title": title, "url": url}), again=again, image=image)

    def _on_cover_ready(self, url: str) -> None:
        if url == self._current_url:
            self._show_cover()
        for card in self._cards.values():
            if card.task.source_url == url:
                card.refresh_cover()

    def _show_cover(self) -> None:
        self.hero.show_cover()

    # ---------- 下載頁 ----------
    def _build_download_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.download_stack = QStackedWidget()
        self.download_stack.addWidget(self._build_download_start())
        self.download_stack.addWidget(self._build_comic_view())
        v.addWidget(self.download_stack)
        return w

    def _build_download_start(self) -> QWidget:
        """還沒讀取任何漫畫時的畫面：貼網址、打名稱搜尋，或從書架挑一本。"""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(*MARGINS)
        v.setSpacing(0)
        self.parse_btn = button("搜尋", self._on_parse, name="primary")
        self.parse_btn.setMinimumWidth(92)              # 「搜尋」「解析」「解析中…」換來換去時不要忽大忽小
        bar = UrlBar(self.parse_btn)
        self.url_input = bar.edit
        lang.bind(self.url_input, "setPlaceholderText", "輸入漫畫名稱，簡體繁體都可以；或貼上漫畫網址")
        self.url_input.textChanged.connect(self._on_input_changed)
        self.url_input.returnPressed.connect(self._on_parse)
        top = QHBoxLayout()
        top.setContentsMargins(10, 0, EDGE, 0)
        top.addWidget(bar)
        v.addLayout(top)
        v.addSpacing(18)

        self.start_stack = QStackedWidget()
        self.start_stack.addWidget(self._build_shelf())
        self.start_stack.addWidget(self._build_results())
        v.addWidget(self.start_stack, 1)
        return w

    def _wall(self, empty: str, menu=()) -> CoverWall:
        wall = CoverWall(self.covers, empty, menu)
        wall.open_comic.connect(self._open_comic)
        wall.open_folder.connect(lambda rec: self._open_folder(self._folder_of(rec)))
        return wall

    def _build_comic_view(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.hero = Hero(self.covers, self._on_add_bookmark,
                         lambda: self._open_folder(self._current_folder()), self._close_comic,
                         lambda: self._switch_source({"title": self._current_title, "url": self._current_url}),
                         lambda: self._show_intro({"title": self._current_title, "url": self._current_url}))
        self.title_label, self.info_label, self.bookmark_btn = self.hero.title, self.hero.info, self.hero.bookmark_btn
        v.addWidget(self.hero)

        tools = QHBoxLayout()
        tools.setContentsMargins(32, 10, 20, 6)
        tools.setSpacing(2)
        tools.addWidget(label("章節", "h3"))
        tools.addSpacing(12)
        tip = ElidedLabel("", "muted")
        put(tip, "按住拖曳可以連選，Shift 選一段，Ctrl 加選")
        tools.addWidget(tip, 1)
        self.chapter_grid = ChapterGrid()
        for text, slot, name in (("選未下載", self._select_new, "link"), ("全選", self.chapter_grid.selectAll, "text"),
                                 ("反選", self._invert_selection, "text"),
                                 ("清除", self.chapter_grid.clearSelection, "text")):
            tools.addWidget(button(text, slot, name=name))
        v.addLayout(tools)
        self.chapter_grid.itemSelectionChanged.connect(self._update_selected_count)
        grid = QHBoxLayout()
        grid.setContentsMargins(28, 0, 12, 0)
        grid.addWidget(self.chapter_grid)
        v.addLayout(grid, 1)

        footer = QFrame()
        footer.setObjectName("footer")
        b = QHBoxLayout(footer)
        b.setContentsMargins(32, 10, 26, 10)
        b.setSpacing(14)
        self.selected_count_label = label("", "h2")
        put(self.selected_count_label, "已選 {n} 話", n=0)
        self.root_label = ElidedLabel("", "muted")
        self.download_btn = button("下載", self._on_download, name="primary")
        b.addWidget(self.selected_count_label)
        b.addWidget(self.root_label, 1)
        self.change_root_btn = button("變更目錄", self._on_change_root, name="text")
        self.borrow_btn = button("換一站抓", self._borrow, name="text", tip="選好的幾話，改抓另一個網站的版本")
        b.addWidget(self.change_root_btn)
        b.addWidget(self.borrow_btn)
        b.addWidget(self.download_btn)
        v.addWidget(footer)
        return w

    def _leave_comic(self, url: str) -> None:
        """這部漫畫換了網站或移除了，還開著的話就關掉。"""
        if self._current_url == url and self.download_stack.currentIndex() == 1:
            self._close_comic()

    def _close_comic(self) -> None:
        self.download_stack.setCurrentIndex(0)
        self._go(PAGE_DOWNLOAD)

    def _is_url(self, text: str) -> bool:
        return looks_like_url(text) or self.registry.resolve(text) is not None

    def _on_input_changed(self, text: str) -> None:
        self._refresh_go()
        if not text and self.start_stack.currentIndex() == 1:       # 按叉叉清空：回到書架
            self._leave_search()
        elif self.start_stack.currentIndex() == 0:
            self._fill_shelf()

    def _refresh_go(self) -> None:
        """按鈕寫清楚按下去會做什麼。"""
        if self._parse_thread is None or not self._parse_thread.isRunning():
            put(self.parse_btn, "解析" if self._is_url(self.url_input.text().strip()) else "搜尋")

    def _on_parse(self):
        """按下按鈕或 Enter：是網址就讀章節，不是就搜尋。"""
        text = self.url_input.text().strip()
        if self._is_url(text):
            self._parse_url(text)
        elif text:
            self._search(text)

    def _parse_url(self, url: str, others=()) -> None:
        """others 是其他網站上同名的這一部，一起讀，由規則挑一個。"""
        # 上一次解析還沒跑完就蓋掉 self._parse_thread，舊 QThread 會在執行中被銷毀，
        # Qt 直接 abort。所以解析中拒絕重入，並把按鈕反灰。
        if self._parse_thread is not None and self._parse_thread.isRunning():
            self._log(tr("上一次解析還在進行中，請等它完成再試"))
            return
        self._log(tr("開始解析: {url}", url=url))
        t = ParseThread(self.gw, self.registry, url, self.dl.gate_of, others)
        # 一律接到 bound method + QueuedConnection（不用 lambda）：保證槽在主執行緒跑
        t.done.connect(self._on_parsed, Qt.QueuedConnection)
        t.failed.connect(self._on_parse_failed, Qt.QueuedConnection)
        t.finished.connect(self._on_parse_finished, Qt.QueuedConnection)
        self._parse_thread = t
        self.parse_btn.setEnabled(False)
        put(self.parse_btn, "解析中…")
        t.start()
        cfg = self.registry.resolve(url)
        if cfg and (wait := self.dl.gate_of(cfg.key).page_wait()) > 2:
            self.toast.say("{site} 規定讀網頁要隔 {gap} 秒，大約再等 {n} 秒", site=cfg.name, gap=round(cfg.page_interval or 0), n=round(wait))

    def _on_parse_failed(self, msg: str):
        self._log(tr("[解析失敗] {reason}", reason=msg))
        QMessageBox.warning(self, tr("解析失敗"),
                            tr("讀不到這部漫畫的章節。\n\n{reason}", reason=msg[:400]))

    def _on_parse_finished(self):
        self.parse_btn.setEnabled(True)
        self._parse_thread.wait()                   # finished 發出時執行緒還在收尾，isRunning 可能還是 True
        self._refresh_go()

    def _on_parsed(self, result, cfg):
        self._current_url, self._why = self._parse_thread.url, self._parse_thread.why
        self._current_cfg = cfg
        # 在書架上的用書架的名稱：那就是資料夾名，換過網站後新網站寫的名稱可能不一樣
        self._current_title = (self.shelf.get(self._current_url) or {}).get("title") or result.comic_title or "untitled"
        self._show_root()
        self.hero.set_comic(self._current_url, self._current_title)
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
        about = result.about
        self._want_cover(self._current_url, self._current_title, image=about.cover if about else "")
        self._intro_opened(cfg, about.intro if about else "")
        self.download_stack.setCurrentIndex(1)
        if self.pages.currentIndex() == PAGE_DOWNLOAD:
            self.chapter_grid.setFocus()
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
                 if it.data(Qt.UserRole).url in fresh and it.data(STATUS_ROLE) not in ("done", "typo")]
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
        out = self._current_folder()
        exists = out.is_dir()
        index = chapter_store.FolderIndex(out)
        odd = typo_urls([it.data(Qt.UserRole) for it in items])
        done = some = typo = 0
        for it in items:
            ch = it.data(Qt.UserRole)
            s = chapter_store.quick_status(out, safe_name(ch.title), ch.url, index) if exists else ""
            if s != "done" and ch.url in odd:
                s = "typo"
            it.setData(STATUS_ROLE, s)
            it.setToolTip(ch.title + tr({"done": "　已下載", "some": "　有檔案，尚未核對是否齊全",
                                         "typo": "　網站可能打錯號碼，不會自動選。想抓的話自己點"}.get(s, "")))
            done += s == "done"
            some += s == "some"
            typo += s == "typo"
        info = tr("{site}，共 {total} 話", site=self._current_cfg.name, total=len(items))
        if self._why:                               # 好幾個網站都有時，說明為什麼用這個
            info += " · " + tr(self._why[0], **self._why[1])
        self.info_label.setText(info)
        left = len(items) - done - typo
        text = tr("全部 {n} 話都抓好了", n=done) if not left else tr("已抓 {done} 話，還有 {left} 話", done=done, left=left)
        if some:
            text += tr("　其中 {n} 話待核對", n=some)
        if typo:
            text += tr("　另有 {n} 話網站可能打錯", n=typo)
        self.hero.progress.set_full(text)
        self.hero.bar.setValue(1000 * done // max(1, len(items) - typo))

    def _select_new(self) -> None:
        self.chapter_grid.blockSignals(True)
        for it in self._chapter_items():
            it.setSelected(it.data(STATUS_ROLE) not in ("done", "typo"))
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
        put(self.download_btn, "下載 {n} 話" if n else "下載", **({"n": n} if n else {}))
        self.download_btn.setEnabled(n > 0)
        self.borrow_btn.setEnabled(n > 0)

    def _on_download(self):
        picked = {id(it.data(Qt.UserRole)) for it in self._chapter_items() if it.isSelected()}
        if not picked:
            return
        chapters = [it.data(Qt.UserRole) for it in self._chapter_items()]
        if self._settings.get("oldest_first", True):
            chapters = reading_order(chapters)      # 看整份清單才知道哪一頭是第 1 話，所以先排再挑
        chapters = [c for c in chapters if id(c) in picked]
        self._queue(self._current_cfg, chapters, self._current_folder())     # 自動決定位置，不每次彈對話框

    def _queue(self, cfg, chapters: list, target: Path) -> None:
        self._enqueue(cfg, self._current_record(), chapters, target)
        self._refresh_lists()
        self.chapter_grid.clearSelection()
        self._go(PAGE_TASKS)

    def _enqueue(self, cfg, rec: dict, chapters: list, target: Path) -> DownloadTask:
        self._log(tr("加入任務：{title}（{n} 章）→ {path}", title=rec["title"], n=len(chapters), path=target))
        task = self.dl.add_task(cfg, rec["title"], chapters, target, source_url=rec["url"])
        self.dl.start_task(task)
        rec = rec | {"path": str(target)}
        self.shelf.add(rec)
        self.history.add(rec | {"chapters": len(chapters)}, dedup_key="url")
        return task

    def _current_record(self) -> dict:
        return self._new_record(self._current_title, self._current_url, self._current_cfg)

    @staticmethod
    def _new_record(title: str, url: str, cfg) -> dict:
        return {"title": title, "url": url, "site": cfg.name, "site_key": cfg.key, "time": time.strftime("%Y-%m-%d %H:%M:%S")}

    def _show_root(self) -> None:
        """在書架上的已經有固定的資料夾，改下載根目錄對它沒有作用，按鈕就不顯示。"""
        shelved = self.shelf.get(self._current_url) is not None
        put(self.root_label, "存到 {path}", path=self._current_folder() if shelved else self.download_root)
        self.change_root_btn.setVisible(not shelved)

    def _on_change_root(self):
        out = QFileDialog.getExistingDirectory(self, tr("選擇下載根目錄"), str(self.download_root))
        if out:
            self._set_root(Path(out))

    def _set_root(self, path: Path) -> None:
        self.download_root = path
        self._show_root()
        self.settings_root_label.set_full(str(path))
        self._save_settings()
        self._mark_downloaded()
        self._log(tr("下載根目錄已設為: {path}", path=path))

    def _rebuild_settings(self) -> None:
        """設定被 AI 改過：整頁重建，畫面上的開關和數字才會跟著對。"""
        old, here = self.pages.widget(PAGE_SETTINGS), self.pages.currentIndex()
        page = self._build_settings_page()
        page.setObjectName("page")
        page.layout().setContentsMargins(*MARGINS)
        page.layout().setSpacing(14)
        self.pages.insertWidget(PAGE_SETTINGS, page)
        self.pages.removeWidget(old)
        old.hide()
        old.deleteLater()
        self.pages.setCurrentIndex(here)
        self._refresh_sites()
        self._refresh_version()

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
        head.setContentsMargins(10, 0, EDGE, 0)
        head.setSpacing(4)
        head.addWidget(label("下載任務", "h1"))
        head.addSpacing(10)
        self.tasks_summary = ElidedLabel("", "muted")
        head.addWidget(self.tasks_summary, 1)
        head.addWidget(button("日誌", self._toggle_log, name="text"))
        head.addWidget(button("清除已結束", self.dl.clear_finished, name="text"))
        head.addSpacing(6)
        self.start_all_btn = button("全部開始", self.dl.start_all, name="primary")
        head.addWidget(self.start_all_btn)
        v.addLayout(head)

        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(10, 0, 0, 12)
        col.setSpacing(0)
        self._groups: dict[str, tuple[QWidget, QVBoxLayout]] = {}
        for key, title, gap in (("run", "", 12), ("wait", "排隊中", 2), ("end", "已結束", 2)):
            box = QWidget()
            g = QVBoxLayout(box)
            g.setContentsMargins(0, 0, 0, 14)
            g.setSpacing(gap)
            if title:
                t = label(title, "section")
                t.setContentsMargins(10, 0, 0, 2)
                g.addWidget(t)
            cards = QVBoxLayout()
            cards.setSpacing(gap)
            g.addLayout(cards)
            col.addWidget(box)
            self._groups[key] = (box, cards)
        col.addStretch(1)                       # 多出來的高度全放最下面，不要撐開各區
        empty = label("目前沒有任務。\n到「下載」頁選好章節，按「下載」就會出現在這裡。", "muted")
        empty.setAlignment(Qt.AlignCenter)
        self.tasks_stack = QStackedWidget()
        self.tasks_stack.addWidget(empty)
        self.tasks_stack.addWidget(scroll_area(body, col))
        v.addWidget(self.tasks_stack, 1)

        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("log")
        self.log_box.setReadOnly(True)
        self.log_box.setFixedHeight(150)
        # 限制畫面日誌最多 500 行，避免長時間下載累積數萬行吃記憶體
        self.log_box.setMaximumBlockCount(500)
        self.log_wrap = QWidget()
        log = QVBoxLayout(self.log_wrap)
        log.setContentsMargins(10, 0, EDGE, 14)
        log.addWidget(self.log_box)
        self.log_wrap.setVisible(bool(self._settings.get("show_log", False)))
        v.addWidget(self.log_wrap)
        return w

    def _toggle_log(self) -> None:
        show = self.log_wrap.isHidden()
        self.log_wrap.setVisible(show)
        self._settings["show_log"] = show
        self._save_settings()

    def _refresh_tasks(self):
        """任務增減、調序或換區時重排卡片；進度變動只更新單張卡（見 _on_task_updated）。"""
        want = {t.task_id: group_of(t) for t in self.dl.tasks}
        for tid, card in list(self._cards.items()):
            if want.get(tid) != card.group:
                del self._cards[tid]
                self._groups[card.group][1].removeWidget(card)
                card.hide()
                card.deleteLater()
        seen = dict.fromkeys(self._groups, 0)
        for task in self.dl.tasks:
            card = self._cards.get(task.task_id)
            if card is None:
                card = make_card(task, self.covers)
                card.toggle.connect(self._on_task_toggle)
                card.open_folder.connect(lambda t: self._open_folder(t.out_dir))
                card.move.connect(self._on_task_move)
                card.remove.connect(self.dl.remove)
                self._cards[task.task_id] = card
            cards = self._groups[card.group][1]
            if cards.indexOf(card) != seen[card.group]:
                cards.removeWidget(card)
                cards.insertWidget(seen[card.group], card)
            seen[card.group] += 1
            card.refresh()
        for key, (box, _cards) in self._groups.items():
            box.setVisible(seen[key] > 0)
        self.tasks_stack.setCurrentIndex(1 if self.dl.tasks else 0)
        self._refresh_summary()
        self._refresh_resume()
        self._refresh_shelf()
        self._save_tasks()

    def _on_task_move(self, task, delta: int) -> bool:
        """跟同一區的上一個或下一個對調；中間隔著別區的任務也沒關係。回傳有沒有動。"""
        same = [t for t in self.dl.tasks if group_of(t) == group_of(task)]
        i = same.index(task) + delta
        if 0 <= i < len(same):
            self.dl.swap(task, same[i])
        return 0 <= i < len(same)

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
            put(self.resume_label, "{n} 部還沒抓完", n=n)

    def _on_resume(self) -> None:
        with self.dl.batch():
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
        if card.group != group_of(card.task):       # 開始、結束：搬到另一區
            self._refresh_tasks()
            card = self._cards[task_id]
        card.refresh()
        self._refresh_summary()
        self._refresh_shelf()
        t = card.task
        if t.state != TaskState.RUNNING or t.done_chapters == 0:       # 只在開始與結束時存，不是每張圖都存
            self._refresh_resume()
            self._save_tasks()
        if t.state not in (TaskState.RUNNING, TaskState.QUEUED):
            # 網站抓不到封面時，下載完就能改用第一頁當封面
            self._want_cover(t.source_url, t.title, str(t.out_dir), again=True)
            self.saved.count([t.out_dir])
            if self.pages.currentIndex() == PAGE_DOWNLOAD:
                self._mark_downloaded()

    # ---------- 歷史頁、書籤頁 ----------
    def _build_wall_page(self, title: str, wall: CoverWall, *extra) -> tuple[QWidget, ElidedLabel]:
        w = QWidget()
        v = QVBoxLayout(w)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, EDGE, 0)
        head.setSpacing(4)
        head.addWidget(label(title, "h1"))
        head.addSpacing(10)
        hint = ElidedLabel("", "muted")
        head.addWidget(hint, 1)
        for b in extra:
            head.addWidget(b)
        v.addLayout(head)
        v.addWidget(wall, 1)
        return w, hint

    def _build_history_page(self) -> QWidget:
        self.history_wall = self._wall("還沒有下載紀錄。", lambda rec: [("", None), ("從歷史移除", lambda: self._forget_history(rec))])
        page, hint = self._build_wall_page(
            "歷史", self.history_wall, button("清空歷史", self._on_clear_history, name="text"))
        put(hint, "什麼時候抓了什麼。清掉不影響書架和檔案")
        return page

    def _task_for(self, rec: dict):
        """這部漫畫最近的一個任務（沒有就 None）。"""
        return next((t for t in reversed(self.dl.tasks) if t.source_url and t.source_url == rec.get("url")), None)

    def _shelf_note(self, rec: dict) -> str:
        t = self._task_for(rec)
        if t is not None and t.state != TaskState.DONE:
            group = group_of(t)
            if group == "run":
                return tr("正在抓 {done} / {total} 話", done=t.done_chapters, total=t.total_chapters)
            if group == "wait":
                return tr("排隊中")
            return tr("還差 {n} 話", n=t.total_chapters - t.ok_chapters)
        if not rec.get("url"):
            n = sum(self.saved.get(self._folder_of(rec)) or (0, 0))
            return tr("{n} 話，還不知道是哪個網站", n=n)
        date = rec.get("time", "")[:10]
        saved = self.saved.get(self._folder_of(rec))
        if saved is None:                           # 還在數，通常不到一秒
            return date
        done, other = saved
        if done and other:                          # 兩個數字比日期重要，位置讓給它們
            return tr("{n} 話，{more} 話待核對", n=done, more=other)
        if done:
            return tr("{date}　{n} 話", date=date, n=done)
        return tr("{date}　{n} 話待核對", date=date, n=other) if other else tr("還沒下載")

    def _history_note(self, rec: dict) -> str:
        """歷史只說當時的事：哪天、抓了幾話。"""
        return tr("{date}　抓了 {n} 話", date=rec.get("time", "")[:16], n=rec.get("chapters", 1))

    def _shelf_progress(self, rec: dict) -> float | None:
        t = self._task_for(rec)
        if t is None or t.state == TaskState.DONE:
            return None
        done = t.done_chapters if t.state == TaskState.RUNNING else t.ok_chapters
        return done / max(1, t.total_chapters)

    def _refresh_shelf(self) -> None:
        """任務有進度時更新書架上的小字和進度條；只更新正在看的那一面牆。"""
        if not hasattr(self, "nav"):
            return
        page = self.pages.currentIndex()
        if page == PAGE_HISTORY:
            self.history_wall.relabel()
        elif page == PAGE_BOOKMARKS:
            self.bookmarks_wall.relabel()
        elif page == PAGE_DOWNLOAD and self.download_stack.currentIndex() == 0 and not self.start_stack.currentIndex():
            if self._shelf_only == "all":
                self.shelf_wall.relabel()
            else:                                   # 篩選中：抓完了要從「沒抓齊」裡消失
                self._fill_shelf()

    def _refresh_history(self):
        self.history_wall.fill(self.history.all(), self._history_note)

    def _refresh_lists(self) -> None:
        """書架、歷史、書籤有任何一個變了，三個都重畫。"""
        self._count_saved()
        self._refresh_history()
        self._refresh_bookmarks()
        self._fill_shelf()
        self._intro_timer.start()                   # 新上架的，等一下去找說明
        if self._current_cfg is not None:
            self._refresh_bookmark_btn()
            self._show_root()

    def _on_clear_history(self):
        if QMessageBox.question(self, tr("清空歷史"), tr("清空所有下載歷史？書架和已下載的檔案都不受影響。")) == QMessageBox.Yes:
            before = self.history.all()
            self.history.clear()
            self._log(tr("已清空歷史，共 {n} 筆", n=len(before)))
            self._undo_history("已清空歷史", before)

    def _forget_history(self, rec: dict) -> None:
        before = self.history.all()
        self.history.set_all([r for r in before if r is not rec and record_id(r) != record_id(rec)])
        self._undo_history("已從歷史移除", before)

    def _undo_history(self, text: str, before: list[dict]) -> None:
        def undo() -> None:
            here = {record_id(r) for r in self.history.all()}
            self.history.set_all(self.history.all() + [r for r in before if record_id(r) not in here])
            self._refresh_history()
        self._refresh_history()
        self.toast.say(text, undo)

    def _build_bookmarks_page(self) -> QWidget:
        self.bookmarks_wall = self._wall(
            "還沒有書籤。\n讀取漫畫後按「加入書籤」，有新的一話就會在這裡標出來。",
            lambda rec: [("移除書籤", self._on_bookmark_delete), ("換網站追…", lambda: self._switch_source(rec))])
        self.scan_btn = button("重掃來源", lambda: self._rescan([self.shelf.get(b["url"]) or b for b in self.bookmarks.all()]),
                               name="text")
        self.check_btn = button("檢查更新", self._on_check_clicked)
        self.grab_btn = button("抓全部新話", self._on_grab_new, name="primary")
        page, self.bookmark_hint = self._build_wall_page(
            "書籤", self.bookmarks_wall, self.scan_btn, self.check_btn, self.grab_btn)
        return page

    def _refresh_bookmarks(self):
        """有新話的排前面，其餘維持加入順序。"""
        records = sorted(self.bookmarks.all(), key=lambda r: not self.updates.new(r.get("url", "")))
        self.bookmarks_wall.fill(records, self._bookmark_note, self._bookmark_new, self._shelf_progress)
        self._refresh_shelf()
        self._refresh_bookmark_status()

    def _bookmark_new(self, rec: dict) -> int:
        return len(self.updates.new(rec.get("url", "")))

    def _bookmark_note(self, rec: dict) -> str:
        url = rec.get("url", "")
        fresh = self.updates.new(url)
        if fresh:
            return tr("新：{title}", title=fresh[0].title)
        if self.updates.error(url):
            n = self.updates.fails(url)
            return tr("連續 {n} 次檢查失敗，可以換網站", n=n) if n >= 3 else tr("上次檢查失敗")
        return tr("沒有新的") if self.updates.checked(url) else tr("{date} 加入", date=rec.get("time", "")[:10])

    def _refresh_bookmark_status(self, step: int = 0, total: int = 0) -> None:
        records = self.bookmarks.all()
        n = sum(1 for r in records if self._bookmark_new(r))
        text = tr("{n} 部有新的一話", n=n) if n else tr("點兩下讀取章節")
        busy = self._checker is not None
        self._check_step = (step, total) if busy else (0, 0)
        if busy:
            text = tr("正在檢查 {step} / {total}", step=step, total=total) if total else tr("正在檢查…")
        elif records and (last := max(self.updates.checked(r.get("url", "")) for r in records)):
            text += tr("　{time} 檢查過", time=time.strftime("%m-%d %H:%M", time.localtime(last)))
        self.bookmark_hint.set_full(text)
        self.grab_btn.setEnabled(n > 0)
        self.scan_btn.setEnabled(bool(records))
        put(self.check_btn, "停止檢查" if busy else "檢查更新")
        self.check_btn.setEnabled(not self._checker.cancel.is_set() if busy else bool(records))
        if hasattr(self, "nav"):
            self._set_nav(PAGE_BOOKMARKS, n)

    # ---------- 檢查書籤更新 ----------
    def _auto_check(self) -> None:
        if not self._closing and self._settings.get("auto_check", True):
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
        c = UpdateChecker([(u, self.registry.resolve(u)) for u in urls], self.gw.policy, logger=self._log,
                          gate_of=self.dl.gate_of)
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
        self.bookmarks_wall.relabel()

    def _on_check_finished(self) -> None:
        self._checker.wait()        # finished 發出時執行緒還在收尾，這時丟掉物件 Qt 會直接 abort
        self._checker = None
        self.updates.save()
        self._refresh_bookmarks()

    # ---------- 抓全部新話 ----------
    def _new_jobs(self) -> list[tuple]:
        """有新話的書籤：[(名稱, 還沒下載的新話, 網址, 站台設定, 資料夾)]。"""
        jobs = []
        for mark in self.bookmarks.all():
            url = mark.get("url", "")
            fresh, cfg = self.updates.new(url), self.registry.resolve(url)
            if not fresh or cfg is None:            # 網站被關掉的先不管，打開後還會在
                continue
            rec = self.shelf.get(url) or mark
            folder = self._folder_of(rec)
            index = chapter_store.FolderIndex(folder)
            left = [c for c in fresh if chapter_store.quick_status(folder, safe_name(c.title), c.url, index) != "done"]
            if left:
                jobs.append((rec["title"], left, url, cfg, folder))
            else:
                self.updates.seen(url, fresh)       # 已經用別的方式抓好了，不用再提醒
        return jobs

    def _on_grab_new(self) -> None:
        jobs = self._new_jobs()
        if jobs:
            dlg = GrabDialog(self, jobs)
            if dlg.exec():
                self._grab(dlg.chosen())
                self._go(PAGE_TASKS)
            dlg.deleteLater()
        else:
            self.toast.say("新的話都已經抓好了")
            self.updates.save()
            self._refresh_bookmarks()

    def _grab(self, jobs: list[tuple]) -> list[DownloadTask]:
        tasks = []
        with self.dl.batch():
            for title, chapters, url, cfg, folder in jobs:
                self.updates.seen(url, self.updates.new(url))
                if self._settings.get("oldest_first", True):
                    chapters = reading_order(chapters)
                tasks.append(self._enqueue(cfg, self._new_record(title, url, cfg), chapters, folder))
        self.updates.save()
        self._refresh_lists()
        return tasks

    def _refresh_bookmark_btn(self) -> None:
        have = self._bookmarked(self._current_url)
        put(self.bookmark_btn, "已加入書籤" if have else "加入書籤")
        self.bookmark_btn.setEnabled(not have)

    def _on_add_bookmark(self):
        if not self._current_url:
            return
        rec = self._current_record()
        self.bookmarks.add(rec, dedup_key="url")
        self.shelf.add(rec | {"path": str(self._current_folder())})        # 在追的一定在書架上
        self.updates.seen(self._current_url, [it.data(Qt.UserRole) for it in self._chapter_items()])
        self.updates.save()
        self._refresh_lists()
        self._log(tr("已加入書籤: {title}", title=self._current_title))

    def _set_followed(self, rec: dict, on: bool) -> None:
        """從書架加入或移除書籤。加入時還沒讀過章節，第一次檢查會先記住目前有哪些話。"""
        if on:
            self.bookmarks.add({k: rec.get(k, "") for k in ("title", "url", "site", "site_key")}
                               | {"time": time.strftime("%Y-%m-%d %H:%M:%S")}, dedup_key="url")
            self._start_check([rec["url"]])
        else:
            self.bookmarks.remove("url", rec["url"])
            self.updates.forget(rec["url"])
            self.updates.save()
        self._refresh_lists()

    def _on_bookmark_delete(self):
        rec = self.bookmarks_wall.current()
        if rec:
            self.bookmarks.remove("url", rec.get("url"))
            self.updates.forget(rec.get("url"))
            self.updates.save()
            self._refresh_lists()

    def _open_comic(self, rec: dict | None) -> None:
        """從封面牆回到下載頁並自動讀取章節。"""
        if rec and not rec.get("url"):              # 從硬碟加入、還沒找到網址：先配對，配好了直接打開
            self._switch_source(rec)
            rec = self.shelf.by_folder(self._folder_of(rec))
        if rec and rec.get("url"):
            self.download_stack.setCurrentIndex(0)      # 讀取中看得到「解析中…」，不會停在上一部漫畫
            self._go(PAGE_DOWNLOAD)
            self.url_input.setText(rec["url"])
            if self.start_stack.currentIndex() == 1:    # 從書架開的，搜尋結果就收起來
                self._leave_search()
            self._parse_url(rec["url"])

    # ---------- 語言 ----------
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
        self._refresh_sites()
        self._refresh_lists()
        self._refresh_tasks()
        self._cbz_show()
        self._ai_show_log()
        self.ask_box.next()
        self._mark_downloaded()
        if self.searcher.text:
            self._show_results()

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

    def _keep_until_done(self, thread: QThread) -> None:
        """視窗已經不要結果了，但執行緒還卡在等網站：留著參考等它自己結束，中途銷毀 Qt 會直接 abort。"""
        self._leftovers = [t for t in self._leftovers if not t.isFinished()] + [thread]

    def closeEvent(self, event):
        """
        關窗時先叫所有下載任務停下、等背景執行緒結束，最多等幾秒。
        避免背景執行緒還在跑、主視窗已被銷毀造成的收尾當機。
        網站完全沒回應時等不到，剩下的交給 main.py：見 still_busy()。
        """
        self._check_timer.stop()
        self.ai.stop()
        self.desk.close()
        self._save_tasks()                      # 停下來之前先存，才分得出哪些是被關閉打斷的
        self._cbz_close()
        self._closing = True
        try:
            if self._checker is not None:
                self._checker.cancel.set()
            if self._version_checker is not None:
                self._version_checker.cancel.set()
            for t in list(self.dl.tasks):
                self.dl.stop_task(t)
            self.gw.cancel.set()                # 解析章節如果正在等重試，也一起放棄
            self.searcher.stop()
            self.covers.cancel()
            self.search_covers.cancel()
            self.dl.pool.waitForDone(2000)
            self.covers.pool.waitForDone(500)
            if self._parse_thread is not None and self._parse_thread.isRunning():
                self._parse_thread.wait(500)
            if self._checker is not None:
                self._checker.wait(500)
                self.updates.save()
            if self._version_checker is not None:
                self._version_checker.wait(300)
            if self._finder is not None:
                self._finder.wait(300)
            self._verify_shutdown()
            if self._intro_finder is not None:
                self._intro_finder.cancel.set()
                self._intro_finder.wait(300)
            for t in self._leftovers:           # 已經叫停的，通常幾毫秒就結束
                t.wait(300)
            self.saved.pool.waitForDone(300)
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)

    def still_busy(self) -> bool:
        """關窗後是否還有背景執行緒卡在等網站回應。"""
        return (any(p.activeThreadCount() > 0 for p in (
                    self.dl.pool, self.covers.pool, self.saved.pool, self.search_covers.pool, self.searcher.pool))
                or any(th is not None and th.isRunning()
                       for th in (self._parse_thread, self._checker, self._version_checker, self._finder, self._intro_finder,
                                  *self._verifiers, *self._leftovers)))
