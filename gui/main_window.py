"""gui/main_window.py — 主視窗：左側導覽、下載、任務、歷史、書籤。設定在 settings_pages.py，網站在 sites_page.py"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core import chapter_store, net, updater
from core.ai_tools import NOW
from core.chapter_store import safe_name
from core.download_manager import TaskState
from core.i18n import LANGUAGES, language, tr
from core.mcp import ALLOW_FILE
from core.parser_engine import reading_order, typo_urls
from core.proxy import GITHUB
from core.shelf import record_id
from core.version import CHECK_EVERY, DOWNLOAD_PAGE, VERSION, VersionChecker, newer
from engine.ai_manage import AiManage
from engine.ai_tools import AiTools
from engine.base import Engine
from engine.cbz_work import CbzWork
from engine.rescan import RescanPart
from engine.verify_work import VerifyWork
from gui import lang, theme
from gui.ai_page import AiPage
from gui.cbz_page import CbzPage
from gui.covers import CoverStore
from gui.odd_dialog import OddDialog
from gui.parse_thread import ParseThread
from gui.search_page import SearchPage, looks_like_url
from gui.settings_pages import SettingsPages
from gui.shelf import CoverWall, Hero
from gui.shelf_page import GrabDialog, ShelfPage
from gui.sites_page import SitesPage
from gui.task_cards import TaskCard, group_of, make_card
from gui.update_dialog import UpdateDialog
from gui.verify_part import VerifyPart
from gui.widgets import (
    EDGE,
    STATUS_ROLE,
    ChapterGrid,
    ElidedLabel,
    NavButton,
    Toast,
    UrlBar,
    button,
    choices,
    label,
    put,
    scroll_area,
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


class MainWindow(QMainWindow, SettingsPages, SitesPage, SearchPage, ShelfPage, CbzPage, AiPage, VerifyPart,
                 Engine, CbzWork, VerifyWork, RescanPart, AiTools, AiManage):

    def __init__(self, base_dir: Path):
        super().__init__()
        self.setMinimumSize(860, 560)
        room = QGuiApplication.primaryScreen().availableGeometry()      # 筆電放大 150% 時可能只有 1280×680
        self.resize(min(1180, room.width() - 40), min(800, room.height() - 50))

        # 日誌橋接必須最先建立：下面載入站台設定時就會呼叫 _log。
        # 以 self 為 parent，生命週期跟著視窗、住在主執行緒。
        self._log_bridge = _UiLogBridge(self)
        self._log_bridge.line.connect(self._append_log_box, Qt.QueuedConnection)
        self._parse_thread: ParseThread | None = None
        self._current_url = ""
        self._current_title = ""
        self._current_cfg = None
        self._why: tuple[str, dict] | None = None

        # 語言要最先決定，後面載入站台時的日誌才會是對的語言
        self._open_settings(base_dir)
        lang.use(self._settings.get("language") or self._first_language())
        self._settings["language"] = language()     # 下次存設定時一起記下來：指令版和無頭版沒有畫面，不會自己看系統語言
        lang.bind(self, "setWindowTitle", "MangaGet — 漫畫下載器")
        self._setup_cbz_page()
        self._open_engine()                         # 書架、下載、CBZ、AI：做事的都在 engine/
        self.saved.changed.connect(self._refresh_shelf)
        self.covers = CoverStore(base_dir / "cache" / "covers", self.gw, self.registry, self, self.dl.gate_of)
        self.covers.ready.connect(self._on_cover_ready)
        self._setup_search()
        self._setup_intros()
        self._version_checker: VersionChecker | None = None
        theme.apply(QApplication.instance(), self._settings.get("theme", "system"))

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
        self._check_timer.timeout.connect(self._proxy_day)
        QTimer.singleShot(60_000, self._proxy_day)
        self._check_timer.timeout.connect(self._site_week)
        QTimer.singleShot(90_000, self._site_week)
        self._check_timer.start(30 * 60 * 1000)
        if not (self.base_dir / ALLOW_FILE).exists():
            self._ai_keep()
        if self._ai_on():
            self.ai.start()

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
        pm = theme.logo(56, 28)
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
        # 每種語言都用自己的寫法，看不懂目前語言的人也找得到
        langs = choices(LANGUAGES.items(), language(), self._set_language, name="sideTray")
        self.lang_buttons = langs.buttons
        v.addWidget(langs)
        ver = label(f"v{VERSION}", "muted")
        ver.setAlignment(Qt.AlignCenter)
        v.addWidget(ver)
        return side

    def _set_nav(self, page: int, n: int = 0) -> None:
        """側欄文字；n 大於 0 時在右邊標數量。"""
        self.nav.button(page).show_text(tr(("書架", "下載任務", "歷史", "書籤", "CBZ", "AI", "網站", "設定")[page]), n)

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
        if page == PAGE_SITES:
            self._refresh_sites()                   # 速度會隨著下載變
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
        c = VersionChecker(self.gw.policy, lambda: self.proxies.route(GITHUB))
        c.found.connect(self._on_version_found, Qt.QueuedConnection)
        c.finished.connect(self._on_version_checked, Qt.QueuedConnection)
        self._version_checker = c
        self._refresh_version()
        c.start()

    def _latest(self) -> str:
        """上次問到的最新版。1.0.0 以前存在 latest_version，是整數；換了名字，退回舊版時它才不會看不懂。"""
        return str(self._settings.get("newest") or "")

    def _on_version_found(self, latest: str) -> None:
        self._version_failed = not latest
        if latest:                                  # 問不到就下次再問，保留原本知道的
            if newer(latest) and newer(latest, self._latest()):
                self._log(tr("MangaGet 有新版 v{n}", n=latest))
            self._settings.update(newest=latest, version_checked=time.time())
            self._save_settings()

    def _on_version_checked(self) -> None:
        self._version_checker.wait()                # 理由同 _on_check_finished
        self._version_checker = None
        self._refresh_version()

    def _refresh_version(self) -> None:
        """側欄的新版提醒，和設定頁那一行。"""
        latest = self._latest()
        has_new = newer(latest)
        self.new_version_btn.setVisible(has_new)
        if has_new:
            put(self.new_version_btn, "更新到 v{n}", n=latest)
        busy = self._version_checker is not None
        text = "目前是 v{n}。"
        if busy:
            text = "目前是 v{n}。正在檢查…"
        elif has_new:
            text = ("目前是 v{n}，最新是 v{latest}。按「更新」就會自己下載、換成新版，書籤和設定都會留著。" if self._self_updating()
                    else "目前是 v{n}，最新是 v{latest}。按「更新」會打開下載頁面，換新版的步驟寫在使用說明。")
        elif getattr(self, "_version_failed", False):
            text = "目前是 v{n}。這次問不到 GitHub，晚點再試。"
        elif latest:
            text = "目前是 v{n}，已經是最新版。"
        put(self.version_hint, text, n=VERSION, latest=latest)
        put(self.version_btn, "更新" if has_new else "檢查新版")
        self.version_btn.setEnabled(not busy)

    def _on_version_clicked(self) -> None:
        if newer(self._latest()):
            self._update_now()
        else:
            self._check_version()

    @staticmethod
    def _self_updating() -> bool:
        """打包好的才會自己換成新版。用原始碼跑的要自己 git pull。"""
        return getattr(sys, "frozen", False) and (sys.platform == "win32" or sys.platform.startswith("linux"))

    def _can_update(self) -> bool:
        """會自己更新的那一種，而且資料夾寫得進去。"""
        if not self._self_updating():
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
        self._log(tr("開始更新到 v{n}", n=self._latest()))
        d = UpdateDialog(self, self._latest())
        ok = d.exec()
        why = d.why
        d.deleteLater()
        if ok:
            self._note_running()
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
            self.toast.say("已經更新到 v{n}" if not self._ai_on() else "已經更新到 v{n}，AI 程式不用重開" if self._settings.get("ai_face") == NOW
                           else "已經更新到 v{n}。AI 的功能有變，請把接上的 AI 程式完全關掉再打開", n=VERSION)
        if self._settings.get("ai_face") != NOW:            # 下次更新時比得出來，AI 看到的有沒有變
            self._settings["ai_face"] = NOW
            self._save_settings()
        if updater.leftovers(self.base_dir):
            QTimer.singleShot(12000, lambda: updater.clean_up(self.base_dir))
        self._carry_on()
        self._ai_ask_outside()

    @staticmethod
    def _open_download_page() -> None:
        QDesktopServices.openUrl(QUrl(DOWNLOAD_PAGE))

    # ---------- 封面 ----------
    def _current_folder(self) -> Path:
        """正在看的這部漫畫放在哪。"""
        return self._folder_of({"title": self._current_title, "url": self._current_url})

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
        held = len(self.updates.held(self._current_url))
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
        if held:
            self.info_label.setText(self.info_label.text() + tr("　突然多出來的 {n} 話沒有幫你選，要抓的話自己點", n=held))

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

    def _current_record(self) -> dict:
        return self._new_record(self._current_title, self._current_url, self._current_cfg)

    def _show_root(self) -> None:
        """在書架上的已經有固定的資料夾，改下載根目錄對它沒有作用，按鈕就不顯示。"""
        shelved = self.shelf.get(self._current_url) is not None
        put(self.root_label, "存到 {path}", path=self._current_folder() if shelved else self.download_root)
        self.change_root_btn.setVisible(not shelved)

    def _on_change_root(self):
        out = QFileDialog.getExistingDirectory(self, tr("選擇下載根目錄"), str(self.download_root))
        if out:
            self._set_root(Path(out))

    def _root_changed(self) -> None:
        self._show_root()
        self.settings_root_label.set_full(str(self.download_root))
        self._mark_downloaded()

    def _watching(self) -> bool:
        return self.isActiveWindow() and not self.isMinimized()

    def _show_me(self) -> dict:
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        QApplication.alert(self)                # Windows 不一定准我們搶到最前面，至少讓工作列閃一下
        return super()._show_me()

    def _tell(self, text: str, undo=None, **args) -> None:
        self.toast.say(text, undo, **args)

    def _mark_changed(self) -> None:
        self.bookmarks_wall.relabel()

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
                card = make_card(task, self.covers, self.dl.seconds_left)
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
            self._clear_history()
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
            lambda rec: [*([("看突然多出來的話…", lambda: self._on_look_odd(rec["url"]))] if self.updates.held(rec["url"]) else []),
                         ("移除書籤", self._on_bookmark_delete), ("換網站追…", lambda: self._switch_source(rec))])
        self.scan_btn = button("重掃來源", lambda: self._rescan([self.shelf.get(b["url"]) or b for b in self.bookmarks.all()]),
                               name="text")
        self.check_btn = button("檢查更新", self._on_check_clicked)
        self.grab_btn = button("抓全部新話", self._on_grab_new, name="primary")
        page, self.bookmark_hint = self._build_wall_page(
            "書籤", self.bookmarks_wall, self.scan_btn, self.check_btn, self.grab_btn)
        self.odd_bar = QFrame()
        self.odd_bar.setObjectName("card")
        h = QHBoxLayout(self.odd_bar)
        h.setContentsMargins(18, 6, 8, 6)
        self.odd_label = ElidedLabel("")
        h.addWidget(self.odd_label, 1)
        h.addWidget(button("看一下", self._on_look_odd, name="soft"))
        self.odd_bar.hide()
        wrap = QHBoxLayout()
        wrap.setContentsMargins(10, 0, EDGE, 0)
        wrap.addWidget(self.odd_bar)
        page.layout().insertLayout(1, wrap)
        return page

    def _refresh_bookmarks(self):
        """要使用者看一下的最前面，再來是有新話的，其餘維持加入順序。"""
        records = sorted(self.bookmarks.all(), key=lambda r: (not self.updates.held(r.get("url", "")), not self.updates.new(r.get("url", ""))))
        self.bookmarks_wall.fill(records, self._bookmark_note, self._bookmark_new, self._shelf_progress)
        held = self._held_books()
        self.odd_bar.setVisible(bool(held))
        if held:
            put(self.odd_label, "{n} 部突然多了很多話，看起來不對勁，先沒有抓", n=len(held))
        self._refresh_shelf()
        self._refresh_bookmark_status()

    def _bookmark_new(self, rec: dict) -> int:
        return len(self.updates.new(rec.get("url", "")))

    def _bookmark_note(self, rec: dict) -> str:
        url = rec.get("url", "")
        fresh = self.updates.new(url)
        if fresh:
            return tr("新：{title}", title=fresh[0].title)
        if held := self.updates.held(url):
            return tr("多出 {n} 話，先沒有抓", n=len(held))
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
            text = tr("網路斷了，回來會接著檢查") if net.down.is_set() else \
                tr("正在檢查 {step} / {total}", step=step, total=total) if total else tr("正在檢查…")
        elif records and (last := max(self.updates.checked(r.get("url", "")) for r in records)):
            text += tr("　{time} 檢查過", time=time.strftime("%m-%d %H:%M", time.localtime(last)))
        self.bookmark_hint.set_full(text)
        self.grab_btn.setEnabled(n > 0)
        self.scan_btn.setEnabled(bool(records))
        put(self.check_btn, "停止檢查" if busy else "檢查更新")
        self.check_btn.setEnabled(not self._checker.cancel.is_set() if busy else bool(records))
        if hasattr(self, "nav"):
            self._set_nav(PAGE_BOOKMARKS, sum(1 for r in records if self._bookmark_new(r) or self.updates.held(r.get("url", ""))))

    # ---------- 檢查書籤更新 ----------
    def _on_check_clicked(self) -> None:
        if self._checker is not None:
            self._checker.cancel.set()              # 等手上這一部問完就停
            self._refresh_bookmark_status()
        else:
            self._start_check([r["url"] for r in self.bookmarks.all() if r.get("url")])

    # ---------- 突然多出來的話 ----------
    def _on_look_odd(self, url: str = "") -> None:
        dlg = OddDialog(self, self._held_books(), url)
        if dlg.exec():
            urls = [b[2] for b in dlg.chosen()]
            if dlg.answer == "take":
                self._take_held(urls)
                self._go(PAGE_TASKS)
            else:
                self._tell("已略過 {n} 部突然多出來的話", self._drop_held(urls), n=len(urls))
        dlg.deleteLater()

    # ---------- 抓全部新話 ----------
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
        """還沒選過語言時：全新安裝看系統語言；從舊版升級的維持中文，不要突然變掉。簡體的 Windows 就換成簡體。"""
        used = self._settings or (self.base_dir / "history.json").exists() or (self.base_dir / "bookmarks.json").exists()
        here = lang.system_language()
        return "zh" if used and here == "en" else here

    def _set_language(self, code: str) -> None:
        self._settings["language"] = code
        self._save_settings()
        lang.use(code)
        self._apply_theme()                         # 簡體和繁體用的字體不一樣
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
        for cancel in (self._version_checker, self._intro_finder, self._speedtest):
            if cancel is not None:
                cancel.cancel.set()
        self.searcher.stop()
        self.covers.cancel()
        self.search_covers.cancel()
        self._shut_engine()
        try:
            self.covers.pool.waitForDone(500)
            if self._parse_thread is not None and self._parse_thread.isRunning():
                self._parse_thread.wait(500)
            for t in (self._version_checker, self._finder, self._intro_finder, self._speedtest):
                if t is not None:
                    t.wait(300)
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)

    def still_busy(self) -> bool:
        """關窗後是否還有背景執行緒卡在等網站回應。"""
        return (self._engine_busy() or any(p.activeThreadCount() > 0 for p in (
                    self.covers.pool, self.search_covers.pool, self.searcher.pool))
                or any(th is not None and th.isRunning()
                       for th in (self._parse_thread, self._version_checker, self._finder, self._intro_finder, self._speedtest)))
