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
        self.result_wall = CoverWall(self.search_covers, "", self._hit_menu, folder=False)
        self.result_wall.open_comic.connect(self._open_hit)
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
        self._fill_shelf()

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

        records = self.shelf.all()
        self._shelf_urls = {_key(r["url"]): r["url"] for r in records if r.get("url")}
        self._shelf_titles = {fold(r.get("title", "")) for r in records} - {""}
        groups = self._same_comic(shown)
        self.result_wall.fill([self._hit_record(g) for g in groups],
                              lambda r: " · ".join(t for t in (r["site"], r["info"]) if t), self._shelf_badge)
        names = lambda keys: tr("、").join(short_name(s.sites[k]) for k in s.sites if k in keys)     # noqa: E731
        put(self.search_title, "「{text}」的搜尋結果", text=s.text)
        parts = []
        if s.waiting:
            parts.append(tr("正在搜尋 {sites}…", sites=names(s.waiting)))
        if found and not s.waiting:
            parts.append(tr("找到 {n} 部，簡體和繁體都找過了", n=len(self._same_comic(alike))))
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

    @staticmethod
    def _same_comic(found: list) -> list[list]:
        """不同網站上名稱一樣的合成一張封面，排前面的網站當代表。同一個網站有兩部同名的，各自一張。"""
        groups: list[list] = []
        for f in found:
            for g in groups:
                if fold(g[0].hit.title) == fold(f.hit.title) and all(o.site.key != f.site.key for o in g):
                    g.append(f)
                    break
            else:
                groups.append([f])
        return groups

    @staticmethod
    def _hit_record(group: list) -> dict:
        first = group[0]
        site = short_name(first.site)
        return {"title": first.hit.title, "url": first.hit.url, "info": first.hit.info,
                "cover": next((f.hit.cover for f in group if f.hit.cover), ""),
                "site": tr("{site} 等 {n} 站", site=site, n=len(group)) if len(group) > 1 else site,
                "all": [(f.site.key, short_name(f.site), f.hit.url) for f in group]}

    def _open_hit(self, rec: dict) -> None:
        """打開搜尋結果。已經在書架上的，用書架上的那個網站；沒有的，好幾個網站都有時挑一個最適合的。"""
        have = next((self._shelf_urls[_key(u)] for _k, _s, u in rec["all"] if _key(u) in self._shelf_urls), "")
        # 規定要等很久的網站不一起問，不然每次打開都要等它
        others = [] if have else [u for k, _s, u in rec["all"] if not (self.registry.sites.get(k) and self.registry.sites[k].page_interval)]
        self._parse_url(have or (rec["url"] if rec["url"] in others or not others else others[0]), others)

    def _hit_menu(self, rec: dict) -> list:
        """想指定網站時：右鍵選。"""
        if len(rec["all"]) < 2:
            return []
        return [(tr("用 {site} 打開", site=site), lambda u=url: self._parse_url(u)) for _k, site, url in rec["all"]]

    def _shelf_badge(self, rec: dict) -> str:
        """已經有的標出來，免得重複抓。同一部在另一個網站也有時，網址不同但名稱一樣。"""
        if any(_key(u) in self._shelf_urls for _k, _s, u in rec["all"]):
            return tr("已在書架")
        return tr("書架有同名") if fold(rec["title"]) in self._shelf_titles else ""

    def _want_result_covers(self) -> None:
        if not self._closing and self.start_stack.currentIndex() == 1:
            for rec in self.result_wall.in_view():
                self.search_covers.request_image(rec["url"], rec["cover"])
