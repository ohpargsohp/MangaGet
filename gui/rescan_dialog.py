"""
gui/rescan_dialog.py — 重掃來源：一次看好幾部漫畫在各網站的狀況，大量選要用哪個

掃描一個網站一條執行緒，邊掃邊填；還沒掃完就可以先選、先換。
規定要等很久的網站（拷貝漫畫）最後才掃，而且只掃其他網站都沒有的，除非使用者說要全部掃。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QRect, Qt, QThread, Signal
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QStyledItemDelegate, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from core import chapter_store
from core.download_manager import TaskState
from core.i18n import tr
from core.parser_engine import can_search, typo_urls
from core.planner import Load, estimate, share
from core.shelf import record_id
from core.sources import Offer, SourceScanner, Wanted, behind, choose, split_move
from core.updates import _key
from gui import lang, theme
from gui.search_page import short_name
from gui.widgets import ElidedLabel, button, choices, label, put, restyle

WAIT, SILENT = "wait", "silent"         # 這一格還沒掃到／網站沒回應
STOP_WAIT = 20                          # 換網站前，等正在抓的任務停下來，最多等幾秒


@dataclass
class Row:
    rec: dict
    title: str
    folder: Path
    key: str                            # 現在用的網站；"" 是還不知道
    marked: bool                        # 有沒有書籤
    pinned: bool                        # 使用者指定過，不要自己改掉
    offers: dict = field(default_factory=dict)      # 站台代號 → Offer／None（沒有）／SILENT；還沒掃到的不在裡面
    pick: str = ""                      # 要用哪個網站
    best: str = ""                      # 建議用哪個
    touched: bool = False               # 使用者自己選過了，之後掃到別的也不要改
    plan: str = "best"                  # 沒有自己選的話照什麼決定："best" 建議的、"spread" 分流


class ApplyThread(QThread):
    """按下確定後：在每一話的標記裡記下新網址，再把還沒抓完的任務分好。圖完全不動。"""

    def __init__(self, links: list[tuple], moves: list[tuple]):
        super().__init__()
        self.links, self.moves = links, moves
        self.plans: list[tuple] = []        # (任務, Offer, 改到新網站抓的話, 留在原本網站的話, 原本有沒有在抓)

    def run(self) -> None:
        for folder, url in self.links:
            try:
                chapter_store.link(folder, url)
            except OSError:                 # 唯讀或被佔住：那話之後會當成沒抓過，不影響其他話
                pass
        end = time.monotonic() + STOP_WAIT
        for task, offer, going, odd in self.moves:
            while task._claimed and time.monotonic() < end:
                time.sleep(0.05)
            self.plans.append((task, offer, *split_move(task.chapters, task.out_dir, task.title, offer, odd), going))


class _Cells(QStyledItemDelegate):
    """網站那幾欄：上面是最新到第幾話，下面說明；選到的整格上色。"""

    def paint(self, p: QPainter, opt, index):
        view: SourceTable = self.parent()
        t = theme.color
        if index.column() == 0:
            r = opt.rect.adjusted(10, 0, -10, 0)
            title, sub = view.words(index.row())
            p.save()
            self._lines(p, r, opt.font, title, sub, t("ink"), t("muted"), Qt.AlignLeft)
            p.restore()
            return
        top, sub, tone, state = view.cell(index.row(), index.column())
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(3, 3, -3, -3)
        if state != "none":
            picked, hot = state == "picked", view.hot == (index.row(), index.column())
            focus = view.hasFocus() and view.currentIndex() == index
            p.setPen(QPen(t("accent" if picked or hot or focus else "cell_line"), 2 if picked else 1))
            p.setBrush(t("accent_soft" if picked else "cell"))
            p.drawRoundedRect(r, 8, 8)
            ink = t("accent_ink" if picked else "ink")
            self._lines(p, r.adjusted(6, 0, -6, 0), opt.font, top, sub, ink, t("warn") if tone else ink if picked else t("muted"), Qt.AlignHCenter)
        else:
            p.setPen(t("muted"))
            p.drawText(r, Qt.AlignCenter, top)
        p.restore()

    @staticmethod
    def _lines(p, r: QRect, font: QFont, top: str, sub: str, ink, ink2, align) -> None:
        bold, small = QFont(font), QFont(font)
        bold.setBold(True)
        small.setPixelSize(12)
        gap = 2 if sub else 0
        p.setFont(small)
        h2 = p.fontMetrics().height() if sub else 0
        p.setFont(bold)
        h1 = p.fontMetrics().height()
        y = r.top() + (r.height() - h1 - gap - h2) // 2
        p.setPen(ink)
        p.drawText(QRect(r.left(), y, r.width(), h1), align | Qt.AlignVCenter, p.fontMetrics().elidedText(top, Qt.ElideRight, r.width()))
        if sub:
            p.setFont(small)
            p.setPen(ink2)
            p.drawText(QRect(r.left(), y + h1 + gap, r.width(), h2), align | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(sub, Qt.ElideRight, r.width()))


def _minutes(seconds: float) -> int:
    return max(1, round(seconds / 60))


class SourceTable(QTableWidget):
    """一列一部漫畫，一欄一個網站。滑鼠點格子，或用方向鍵移動、按空白鍵選。"""
    chose = Signal(int, int)

    def __init__(self, sites: list, words, cell, width: int):
        super().__init__(0, len(sites) + 1)
        self.words, self.cell = words, cell         # 每一格要寫什麼，由視窗決定
        self.hot = (-1, -1)
        self.setObjectName("sources")
        self.setItemDelegate(_Cells(self))
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setShowGrid(False)
        self.setMouseTracking(True)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(58)
        head = self.horizontalHeader()
        head.setSectionsClickable(False)
        head.setHighlightSections(False)
        head.setFixedHeight(38)
        head.setSectionResizeMode(QHeaderView.Fixed)
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        self.setHorizontalHeaderItem(0, QTableWidgetItem(tr("漫畫名稱")))
        self.horizontalHeaderItem(0).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i, cfg in enumerate(sites, 1):
            self.setHorizontalHeaderItem(i, QTableWidgetItem(short_name(cfg)))
            self.setColumnWidth(i, width)
        self.cellClicked.connect(self.chose)

    def fresh(self, row: int) -> None:
        for c in range(self.columnCount()):
            self.update(self.model().index(row, c))

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        i = self.indexAt(e.position().toPoint())
        self._set_hot((i.row(), i.column()))

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._set_hot((-1, -1))

    def _set_hot(self, hot: tuple[int, int]) -> None:
        if hot != self.hot:
            self.hot = hot
            can = hot[1] > 0 and self.cell(*hot)[3] != "none"
            self.viewport().setCursor(Qt.PointingHandCursor if can else Qt.ArrowCursor)
            self.viewport().update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and self.currentRow() >= 0:
            self.chose.emit(self.currentRow(), self.currentColumn())
        else:
            super().keyPressEvent(e)


class RescanDialog(QDialog):
    """
    按下確定後：
      picked   [(書架記錄, Offer, 是不是使用者自己指定的)]
      plans    還沒抓完的任務要怎麼分（見 ApplyThread）
      looked   每個網站都回答了、卻沒有選的書架代號（只給不知道是哪個網站的用，之後不再提醒）
    """

    def __init__(self, win, recs: list[dict], title: str = "重掃來源", follow: bool = False):
        super().__init__(win)
        self.win = win
        self.picked: list[tuple] = []
        self.plans: list[tuple] = []
        self.looked: set[str] = set()
        self.sites = [c for c in win.registry.all_sites() if c.enabled and (
            can_search(c) or any(r.get("site_key") == c.key for r in recs))]
        self.rows = [Row(r, r["title"], win._folder_of(r), self._key_of(r), win._bookmarked(r.get("url", "")), bool(r.get("pin")),
                         pick=self._key_of(r), plan="spread" if win._settings.get("source_plan") == "spread" else "best") for r in recs]
        self._by_id = {record_id(row.rec): i for i, row in enumerate(self.rows)}
        self._urls = {_key(r["url"]): record_id(r) for r in win.shelf.all() if r.get("url")}
        self._show = "all"
        self._scanners: list[SourceScanner] = []
        self._slow_done = False
        self._applier: ApplyThread | None = None
        self.resize(min(1040, win.width() - 40), min(720, win.height() - 40))
        lang.bind(self, "setWindowTitle", title)

        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 14)
        v.setSpacing(10)
        note = label("去各個網站找每一部，先看誰有最新話，再照你排的網站順序建議。按「換上」之前不會改任何東西，圖也不會動。", "muted")
        note.setWordWrap(True)
        v.addWidget(note)
        head = QHBoxLayout()
        self.where = ElidedLabel("", "h2")
        head.addWidget(self.where, 1)
        self.again_btn = button("全部重問一次", self._again, name="link", tip="一天內掃過的不會重問；按這裡就全部重問")
        head.addWidget(self.again_btn)
        head.addWidget(choices((("all", "全部"), ("mark", "有書籤的"), ("diff", "要換的")), "all", self._set_show))
        v.addLayout(head)
        self.table = SourceTable(self.sites, self._words, self._cell, 124 if self.width() >= 900 else 104)
        self.table.setRowCount(len(self.rows))
        self.table.chose.connect(self._choose)
        v.addWidget(self.table, 1)

        bulk = QHBoxLayout()
        bulk.setSpacing(6)
        bulk.addWidget(label("整批選", "muted"))
        bulk.addSpacing(4)
        self.plan_btns = {"best": button("建議的", lambda: self._bulk("best"), tip="先看誰有最新話，再照你排的網站順序"),
                          "spread": button("分流", lambda: self._bulk("spread"),
                                           tip="一樣新的網站一起分擔還沒抓完的話，快的網站多抓一點；已經抓完的不換")}
        for b in self.plan_btns.values():
            bulk.addWidget(b)
        for c in self.sites:
            b = button("", lambda k=c.key: self._bulk(k))
            b.setText(short_name(c))
            bulk.addWidget(b)
        bulk.addWidget(button("都不換", lambda: self._bulk("")))
        bulk.addStretch()
        v.addLayout(bulk)

        self.follow = QCheckBox()
        lang.bind(self.follow, "setText", "還沒加書籤的也加進書籤")
        self.follow.setChecked(follow)
        self.slow = QCheckBox()
        self.slow_sites = [c for c in self.sites if c.page_interval]
        put(self.slow, "{site} 也全部掃（每一頁要等 {n} 秒）", site=[short_name(c) for c in self.slow_sites],
            n=round(max((c.page_interval for c in self.slow_sites), default=0)))
        self.slow.setVisible(bool(self.slow_sites))
        self.slow.toggled.connect(self._start_slow)
        checks = QHBoxLayout()
        checks.setSpacing(20)
        checks.addWidget(self.follow)
        checks.addWidget(self.slow)
        checks.addStretch()
        v.addLayout(checks)

        foot = QHBoxLayout()
        self.load, self.hint = ElidedLabel("", "muted"), ElidedLabel("", "muted")
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.load)
        words.addWidget(self.hint)
        foot.addLayout(words, 1)
        foot.addWidget(button("取消", self.reject))
        self.ok_btn = button("換上", self.accept, name="primary")
        self.ok_btn.setDefault(True)
        foot.addWidget(self.ok_btn)
        v.addLayout(foot)
        self.table.setFocus()
        self._start()

    def _key_of(self, rec: dict) -> str:
        if not rec.get("url"):
            return ""
        cfg = self.win.registry.resolve(rec["url"])
        return cfg.key if cfg else rec.get("site_key", "")

    # ---------- 掃描 ----------
    def _start(self) -> None:
        self._slow_done = False
        fast = [c for c in self.sites if not c.page_interval]
        for cfg in fast:
            self._scan(cfg, self.rows)
        if not fast:
            self._start_slow()
        self._refresh()

    def _scan(self, cfg, rows: list[Row]) -> None:
        todo = [Wanted(record_id(r.rec), r.title, r.folder, r.rec["url"] if r.key == cfg.key else "") for r in rows]
        if not todo:
            return
        s = SourceScanner(cfg, todo, self.win.sources, self.win.gw.policy, self.win.dl.gate_of, self.win._log)
        s.offered.connect(self._offered, Qt.QueuedConnection)
        s.finished.connect(self._scanned, Qt.QueuedConnection)
        self._scanners.append(s)
        s.start()

    def _start_slow(self, *_) -> None:
        """慢的網站：只掃別的網站都沒有（或對不齊）的，和現在就在用它的；勾了就全部掃。"""
        for cfg in self.slow_sites:
            busy = {w.rid for s in self._scanners if s.cfg is cfg for w in s.todo}
            self._scan(cfg, [r for r in self.rows if cfg.key not in r.offers and record_id(r.rec) not in busy and (
                self.slow.isChecked() or r.key == cfg.key or not any(isinstance(o, Offer) and o.sure for o in r.offers.values()))])
        self._refresh()

    def _scanned(self) -> None:
        for s in [s for s in self._scanners if s.isFinished()]:
            s.wait()
            self._scanners.remove(s)
        if not self._scanners and not self._slow_done:
            self._slow_done = True
            self._start_slow()
        self._refresh()

    def _again(self) -> None:
        self._stop()
        self.win.sources.forget()
        for r in self.rows:
            r.offers.clear()
        self._start()
        self.table.viewport().update()

    def _offered(self, rid: str, key: str, offer: Offer | None, answered: bool) -> None:
        i = self._by_id[rid]
        self.rows[i].offers[key] = offer if offer or answered else SILENT
        self._suggest(self.rows[i])
        self.table.fresh(i)
        self._refresh()

    # ---------- 建議 ----------
    def _usable(self, row: Row) -> list[Offer]:
        """找到的，照網站順序；已經是書架上另一部的不算。"""
        return [o for c in self.sites if isinstance(o := row.offers.get(c.key), Offer) and not self._taken(row, o)]

    def _taken(self, row: Row, offer: Offer) -> bool:
        mine = record_id(row.rec)
        if self._urls.get(_key(offer.url), mine) != mine:
            return True
        return any(r is not row and r.pick == offer.cfg.key and isinstance(o := r.offers.get(r.pick), Offer)
                   and _key(o.url) == _key(offer.url) for r in self.rows)

    def _suggest(self, row: Row) -> None:
        usable = self._usable(row)
        # 現在用的網站沒回應：不知道它是不是比較新，先不要建議換掉
        best = None if row.offers.get(row.key) == SILENT else choose(usable)[0]
        row.best = best.cfg.key if best else ""
        if not row.touched and row.plan == "best":
            row.pick = row.key if row.pinned or not row.best else row.best

    def _spread(self) -> None:
        """
        分流：還沒抓完的，在一樣新的網站之間照速度分。每一頁要等很久的網站不參加。
        已經抓完的不換，除非現在的網站話比較舊。使用者指定過的都不動。
        """
        rows = [r for r in self.rows if r.plan == "spread" and not r.touched]
        for r in rows:
            r.pick = r.key
        slow = {c.key for c in self.slow_sites}
        loads = []
        for r in rows:
            if r.pinned or r.offers.get(r.key) == SILENT:
                continue
            good = [o for o in self._usable(r) if o.sure]
            newest = [o.cfg.key for o in good if not behind(o, good)]
            options = tuple(k for k in newest if k not in slow)
            if options and (left := sum(t.left for t in self._tasks_of(r))):
                loads.append((r, Load(record_id(r.rec), left, options, r.key)))
            elif r.best and r.key not in newest:
                r.pick = r.best
        if not loads:
            return
        mine = {id(t) for r, _ in loads for t in self._tasks_of(r)}
        fixed = [(k, n) for t, k, n in self._queue_after() if id(t) not in mine]
        lanes = self._lanes({k for k, _ in fixed} | {k for _, x in loads for k in x.options})
        where = share([x for _, x in loads], fixed, lanes, self.win.dl.total)
        for r, x in loads:
            r.pick = where[x.id]
            if self._taken(r, r.offers[r.pick]):        # 書架上簡繁各一部，剛好分到同一個網頁
                r.pick = r.key

    # ---------- 還沒抓完的 ----------
    def _queue_after(self, change: bool = True) -> list[tuple]:
        """換好之後 [(任務, 在哪個網站抓, 還有幾話)]，照排隊順序。change=False 是不換的話。"""
        site = {id(t): r.pick for r in self._changes() for t in self._tasks_of(r)} if change else {}
        return [(t, site.get(id(t), t.cfg.key), t.left) for t in self.win.dl.tasks if t.left]

    def _lanes(self, keys) -> dict:
        return {k: self.win.dl.lane_of(k) for k in keys}

    def _show_load(self) -> None:
        after, before = ([(k, n) for _, k, n in self._queue_after(change)] for change in (True, False))
        if not after:
            put(self.load, "")
            return
        count: dict[str, int] = {}
        for k, n in after:
            count[k] = count.get(k, 0) + n
        names = {c.key: short_name(c) for c in self.win.registry.all_sites()}
        parts = [tr("{site} {n} 話", site=names.get(k, k), n=count[k]) for k in sorted(count, key=lambda k: -count[k])]
        now, then = (_minutes(estimate(q, self._lanes({k for k, _ in q}), self.win.dl.total)) for q in (after, before))
        put(self.load, "還沒抓完的：{parts}，大約 {n} 分鐘" if now == then else "還沒抓完的：{parts}，大約 {n} 分鐘（不換約 {old} 分鐘）",
            parts=parts, n=now, **({} if now == then else {"old": then}))

    # ---------- 畫面上的字 ----------
    def _words(self, i: int) -> tuple[str, str]:
        row = self.rows[i]
        if not row.key:
            return row.title, tr("還不知道是哪個網站")
        cfg = self.win.registry.sites.get(row.key)
        site = short_name(cfg) if cfg else row.key
        return row.title, tr("現在用 {site}，你指定的" if row.pinned else "現在用 {site}", site=site)

    def _cell(self, i: int, column: int) -> tuple[str, str, bool, str]:
        """（上面那行, 下面那行, 是不是要提醒的, "picked"／"can"／"none" 不能選）"""
        row, cfg = self.rows[i], self.sites[column - 1]
        got = row.offers.get(cfg.key, WAIT)
        if got == WAIT:
            busy = any(s.cfg is cfg for s in self._scanners) or (cfg.page_interval and not self._slow_done)
            return ("…" if busy else tr("沒掃")), "", False, "none"
        if got == SILENT:
            return tr("沒回應"), "", False, "none"
        if got is None:
            return tr("沒有"), "", False, "none"
        if self._taken(row, got):
            return tr("書架上已有"), "", False, "none"
        top = tr("第 {n} 話", n=got.latest) if got.latest >= 0 else tr("{n} 話", n=len(got.chapters))
        short = behind(got, self._usable(row))
        warn = True
        if got.have < 0:
            sub = tr("沒辦法對照")
        elif not got.sure:
            sub = tr("對得上 {n} / {have}", n=len(got.pairs), have=got.have)
        elif short:
            sub = tr("少 {n} 話", n=short)
        else:
            warn, sub = False, tr("建議") if row.best == cfg.key else tr("分流") if (
                row.pick == cfg.key != row.key and row.plan == "spread" and not row.touched) else ""
        return top, sub, warn, "picked" if row.pick == cfg.key else "can"

    def _changes(self) -> list[Row]:
        return [r for r in self.rows if r.pick != r.key and isinstance(r.offers.get(r.pick), Offer)]

    def _refresh(self) -> None:
        fast = [c.key for c in self.sites if not c.page_interval]
        done = sum(all(k in r.offers for k in fast) for r in self.rows)
        if self._scanners and done < len(self.rows):
            put(self.where, "正在掃 {i} / {total} 部", i=done, total=len(self.rows))
        elif self._scanners:
            put(self.where, "正在掃比較慢的網站")
        else:
            put(self.where, "掃完了，共 {total} 部", total=len(self.rows))
        self.again_btn.setVisible(not self._scanners)
        self._spread()
        self._show_load()
        plans = {r.plan for r in self.rows if not r.touched}
        for name, b in self.plan_btns.items():
            restyle(b, "soft" if name in plans else "")
        changes = self._changes()
        n = len(changes)
        put(self.ok_btn, "換上 {n} 部" if n else "換上", **({"n": n} if n else {}))
        self.ok_btn.setEnabled(n > 0 and self._applier is None)
        self.load.setVisible(bool(self.load.full()))
        waiting = sum(bool(self._tasks_of(r)) for r in changes)
        if self._applier is not None:
            put(self.hint, "正在換…")
        elif waiting:
            put(self.hint, "其中 {n} 部還沒抓完，剩下的話會改到新網站抓。", n=waiting)
        elif n and self._scanners:
            put(self.hint, "可以先換上已經選好的，其他的下次再掃。")
        else:
            put(self.hint, "")
        self._filter()

    def _filter(self) -> None:
        for i, r in enumerate(self.rows):
            show = self._show == "all" or (r.marked if self._show == "mark" else r.pick != r.key or r.best not in ("", r.key))
            self.table.setRowHidden(i, not show)

    def _set_show(self, which: str) -> None:
        self._show = which
        self._filter()

    # ---------- 選 ----------
    def _choose(self, i: int, column: int) -> None:
        if column > 0 and self._cell(i, column)[3] != "none":
            row, key = self.rows[i], self.sites[column - 1].key
            row.pick = row.key if row.pick == key and key != row.key else key       # 再點一次就取消
            row.touched = True
            self.table.viewport().update()
            self._refresh()

    def _bulk(self, what: str) -> None:
        """整批選，只動目前列出來的。選某個網站時，對不齊的、比現在用的還舊的不選，免得一次換掉反而少了話。"""
        if what in self.plan_btns:
            self.win._settings["source_plan"] = what        # 下次打開先照這個
            self.win._save_settings()
        for i, row in enumerate(self.rows):
            if self.table.isRowHidden(i):
                continue
            if what in self.plan_btns:
                row.touched, row.plan = False, what
                self._suggest(row)
                continue
            if not what:
                row.pick, row.touched = row.key, True
                continue
            offer, now = row.offers.get(what), row.offers.get(row.key)
            if isinstance(offer, Offer) and offer.sure and not self._taken(row, offer) and not (
                    isinstance(now, Offer) and behind(offer, [now, offer])):
                row.pick, row.touched = what, True
        self.table.viewport().update()
        self._refresh()

    # ---------- 確定 ----------
    def _tasks_of(self, row: Row) -> list:
        return [t for t in self.win.dl.tasks if t.state != TaskState.DONE and (
            t.out_dir == row.folder or (t.source_url and t.source_url == row.rec.get("url")))]

    def accept(self) -> None:
        changes = self._changes()
        if self._applier is not None or not changes:
            return
        self._stop()
        links, moves = [], []
        for r in changes:
            offer = r.offers[r.pick]
            self.picked.append((r.rec, offer, r.touched and r.pick != r.best))      # 分流分到的不算使用者指定
            links += [(folder, ch.url) for folder, ch in offer.pairs]
            now = r.offers.get(r.key)
            odd = typo_urls(now.chapters) if isinstance(now, Offer) else set()
            for t in self._tasks_of(r):
                going = t._submitted
                self.win.dl.stop_task(t)
                moves.append((t, offer, going, odd))
        self.looked = {record_id(r.rec) for r in self.rows if not r.key and r.pick == r.key
                       and all(r.offers.get(c.key, SILENT) != SILENT for c in self.sites if not c.page_interval)}
        self._applier = ApplyThread(links, moves)
        self._applier.finished.connect(self._applied, Qt.QueuedConnection)
        self._refresh()
        self._applier.start()

    def _applied(self) -> None:
        self._applier.wait()
        self.plans, self._applier = self._applier.plans, None
        super().accept()

    def reject(self) -> None:
        if self._applier is None:               # 正在寫標記時先寫完，很快
            super().reject()

    def _stop(self) -> None:
        for s in self._scanners:
            s.cancel.set()
            s.offered.disconnect()
            s.finished.disconnect()
            self.win._keep_until_done(s)        # 可能還在等網站，執行緒不能中途銷毀
        self._scanners = []

    def done(self, code: int) -> None:
        self._stop()
        self.win.sources.save()
        super().done(code)
