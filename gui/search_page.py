"""gui/search_page.py — 下載頁的搜尋：在貼網址的那一格直接打漫畫名稱，結果用封面排出來"""

from __future__ import annotations

import re

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from core.hanzi import fold
from core.i18n import tr
from core.search import NOT_ALIKE, Searcher, is_searchable
from core.updates import _key
from gui.covers import CoverStore
from gui.shelf import CoverWall
from gui.widgets import EDGE, ElidedLabel, button, put

_URL = re.compile(r"^(https?://|[\w-]+(\.[\w-]+)+/)", re.IGNORECASE)


def looks_like_url(text: str) -> bool:
    return bool(_URL.match(text.strip()))


def short_name(cfg) -> str:
    """書名下面的位置很小：「動漫屋 DM5」只寫 DM5。"""
    return (cfg.name.split() or [cfg.key])[-1]


class SearchPage:
    """MainWindow 的一部分，只是分檔寫；用到的 self.registry、self.history 等都在 MainWindow。"""

    def _setup_search(self) -> None:
        """在畫面建立之前先準備好。"""
        self.searcher = Searcher(self.gw.policy, self.dl.gate_of, logger=self._log, parent=self)
        self.searcher.changed.connect(self._show_results)
        # 搜尋結果的封面另外放：網站給的是小圖，不能蓋掉書架用的大圖；看過就算了，過幾天清掉
        self.search_covers = CoverStore(self.base_dir / "cache" / "search", self.gw, self.registry, self, self.dl.gate_of)
        self.search_covers.pool.setMaxThreadCount(3)
        self.search_covers.forget_old()
        self._show_all_hits = False

    def _build_results(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, EDGE, 0)
        head.setSpacing(4)
        self.search_title = ElidedLabel("", "h1")
        self.search_hint = ElidedLabel("", "muted")
        self.more_btn = button("", self._toggle_all_hits, name="link")
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.search_title)
        text.addWidget(self.search_hint)
        head.addLayout(text, 1)
        head.addWidget(self.more_btn)
        head.addWidget(button("回到書架", self._leave_search, name="text"))
        v.addLayout(head)
        self.result_wall = CoverWall(self.search_covers, "", folder=False)
        self.result_wall.open_comic.connect(lambda rec: self._parse_url(rec["url"]))
        # 只抓看得到的封面：捲到哪抓到哪，不要一搜就對網站要好幾十張圖
        self._cover_timer = QTimer(self, singleShot=True, interval=120)
        self._cover_timer.timeout.connect(self._want_result_covers)
        for signal in (self.result_wall.verticalScrollBar().valueChanged, self.result_wall.verticalScrollBar().rangeChanged):
            signal.connect(lambda *_: self._cover_timer.start())
        v.addWidget(self.result_wall, 1)
        return w

    # ---------- 動作 ----------
    def _search(self, text: str) -> None:
        if not is_searchable(text):
            return
        self._show_all_hits = False
        self.search_covers.drop_waiting()
        self.searcher.start(text, [c for c in self.registry.all_sites() if c.enabled])
        self._log(tr("搜尋: {text}", text=self.searcher.text))
        self.start_stack.setCurrentIndex(1)
        self.result_wall.scrollToTop()

    def _leave_search(self) -> None:
        self.searcher.stop()
        self.search_covers.drop_waiting()
        self.start_stack.setCurrentIndex(0)
        if not looks_like_url(self.url_input.text()):
            self.url_input.clear()
        self.url_input.setFocus()
        self._refresh_shelf()

    def _toggle_all_hits(self) -> None:
        self._show_all_hits = not self._show_all_hits
        self._show_results()

    # ---------- 顯示 ----------
    def _show_results(self) -> None:
        s = self.searcher
        found = s.results()
        alike = [f for f in found if f.level < NOT_ALIKE]
        others = len(found) - len(alike)
        shown = found if self._show_all_hits else alike

        records = self.history.all() + self.bookmarks.all()
        self._shelf_urls = {_key(r["url"]) for r in records if r.get("url")}
        self._shelf_titles = {fold(r.get("title", "")) for r in records} - {""}
        self.result_wall.fill([{"title": f.hit.title, "url": f.hit.url, "cover": f.hit.cover, "info": f.hit.info,
                                "site": short_name(f.site)} for f in shown],
                              lambda r: " · ".join(t for t in (r["site"], r["info"]) if t), self._shelf_badge)
        names = lambda keys: tr("、").join(short_name(s.sites[k]) for k in s.sites if k in keys)     # noqa: E731
        put(self.search_title, "「{text}」的搜尋結果", text=s.text)
        parts = []
        if s.waiting:
            parts.append(tr("正在搜尋 {sites}…", sites=names(s.waiting)))
        if found and not s.waiting:
            parts.append(tr("找到 {n} 部，簡體和繁體都找過了", n=len(alike)))
        parts += [tr("{site} 這次搜不到：{reason}", site=short_name(s.sites[k]), reason=r) for k, r in s.errors.items()]
        self.search_hint.set_full(" · ".join(parts))
        self.search_hint.setVisible(bool(parts))
        self.more_btn.setVisible(others > 0 and not s.waiting)
        put(self.more_btn, "只看比較像的" if self._show_all_hits else "另有 {n} 部不太像的", **(
            {} if self._show_all_hits else {"n": others}))
        self.result_wall.set_empty(
            "目前沒有開啟可以搜尋的網站。\n到「設定」把網站打開，或直接貼上漫畫網址。" if not s.sites
            else "搜尋中…" if s.waiting
            else "網站沒有回應，晚點再試一次。" if len(s.errors) == len(s.sites)
            else "沒有找到。\n換短一點的名稱試試，或直接貼上漫畫網址。")
        self._cover_timer.start()

    def _shelf_badge(self, rec: dict) -> str:
        """已經有的標出來，免得重複抓。同一部在另一個網站也有時，網址不同但名稱一樣。"""
        if _key(rec["url"]) in self._shelf_urls:
            return tr("已在書架")
        return tr("書架有同名") if fold(rec["title"]) in self._shelf_titles else ""

    def _want_result_covers(self) -> None:
        if not self._closing and self.start_stack.currentIndex() == 1:
            for rec in self.result_wall.in_view():
                self.search_covers.request_image(rec["url"], rec["cover"])
