"""
gui/proxies_tab.py — 「網站」頁的「代理」分頁，和每一站的代理順序

代理分頁：清單（加入、匯入、編輯、刪除）、測速的表（每個代理連每個漫畫網站要幾秒）、每天自動測的開關（engine/proxy_watch.py）。
每一站自己選：跟整體一樣、不用代理，或照順序用清單裡的。改了馬上生效。
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.i18n import tr
from core.proxy import GITHUB, MOST, NONE, OWN, SAME, SYSTEM, Proxy, Route, system_proxy
from core.proxy_diary import STEADY
from core.site_registry import short_name
from core.speedtest import TRIES, Result, SpeedTest
from gui.proxy_dialog import ProxyDialog
from gui.proxy_import import ProxyImport
from gui.widgets import ElidedLabel, Toggle, button, label, note, put, scroll_area, set_look

SLOWLY = 5.0            # 自動測的不趕，同一個網站隔久一點才換下一個代理


class ProxiesTab:
    """MainWindow 的一部分，只是分檔寫。"""

    # ---------- 每一站的選擇和順序 ----------
    def _proxy_card(self, key: str) -> None:
        v = self._card("代理")
        now, book = self.proxies.choice(key), self.proxies
        if key:
            options = [(SAME, *self._same_as_whole())]
        else:
            there = system_proxy() is not None
            options = [(SYSTEM, "跟著 Windows 的設定（現在有設）" if there else "跟著 Windows 的設定（現在沒有設，就是直接連）", {})]
        options += [(NONE, "不用代理，直接連", {}), (OWN, "照順序用清單裡的代理", {})]
        group = QButtonGroup(v.parentWidget())
        for value, text, args in options:
            r = QRadioButton()
            put(r, text, **args)
            r.setToolTip(r.text())
            r.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)       # 名稱太長時不要把整頁撐寬
            r.setProperty("choice", value)
            r.setChecked(value == now)
            r.setCursor(Qt.PointingHandCursor)
            group.addButton(r)
            r.clicked.connect(lambda _=False, x=value: self._on_pick_proxy(key, x))
            v.addWidget(r)
        line = book.line(key)
        for at, pid in enumerate(line):
            v.addLayout(self._line_row(key, line, at, book.get(pid)))
        if line:
            foot = QHBoxLayout()
            foot.setContentsMargins(24, 0, 0, 0)
            more = button("加一個 ▾", lambda: self._add_to_line(key, more), name="text", tip="加到這一站的順序，排在最後面")
            foot.addWidget(more)
            foot.addStretch()
            v.addLayout(foot)
            if key in book.tuned:
                v.addWidget(note("這個順序自動調整過。你自己動了就照你的，今天不會再調。"))
            v.addWidget(note("第一個是主要的，壞了照順序換下一個，恢復後會自己換回來。全部都壞就先等著，不會自己改成直接連。"))
        elif key in book.tuned:
            v.addWidget(note("這一站的順序自動調整過，現在是：{names}", names=[book.get(i).name for i in book.using(key)]))

    def _same_as_whole(self) -> tuple[str, dict]:
        mode, line = self.proxies.choice(), self.proxies.line()
        if mode != OWN:
            return ("跟整體一樣（不用代理）" if mode == NONE else "跟整體一樣（跟著 Windows）"), {}
        first = self.proxies.get(line[0]).name
        if len(line) == 1:
            return "跟整體一樣（{name}）", {"name": first}
        return "跟整體一樣（{name}，後面還有 {n} 個備援）", {"name": first, "n": len(line) - 1}

    def _line_row(self, key: str, line: list[str], at: int, p: Proxy) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setContentsMargins(24, 0, 0, 0)
        h.setSpacing(2)
        n = label("", "muted")
        n.setText(f"{at + 1}.")
        n.setFixedWidth(22)
        h.addWidget(n)
        h.addWidget(ElidedLabel(p.name), 1)
        if self.proxies.down(p.id):
            tag = label("壞了", "muted")
            set_look(tag, "tone", "warn")
            h.addWidget(tag)
        elif at == 0:
            h.addWidget(label("主要", "muted"))

        def swap(d: int) -> None:
            new = list(line)
            new[at], new[at + d] = new[at + d], new[at]
            self._on_pick_proxy(key, new)
        for icon, tip, go, can in (("up", "上移：先用它", lambda: swap(-1), at > 0), ("down", "下移：晚一點才用它", lambda: swap(1), at < len(line) - 1),
                                   ("close", "從這一站拿掉", lambda: self._on_pick_proxy(key, [i for i in line if i != p.id]), len(line) > 1)):
            b = button("", go, icon=icon, name="flat", tip=tip)
            b.setEnabled(can)
            h.addWidget(b)
        return h

    def _on_pick_proxy(self, key: str, value) -> None:
        if value == OWN and not self.proxies.list and not self._on_add_proxy():
            self._later()                       # 沒有加，把選項點回原本的
            return
        self._pick_proxy(key, value)
        self._later()

    def _add_to_line(self, key: str, at) -> None:
        line, menu = self.proxies.line(key), QMenu(self)
        for p in self.proxies.list:
            if p.id not in line:
                menu.addAction(p.name.replace("&", "&&")).setData(p.id)
        if menu.actions():
            menu.addSeparator()
        menu.addAction(tr("新的代理…")).setData("")
        chosen = menu.exec(at.mapToGlobal(at.rect().bottomLeft()))
        if chosen is None:
            return
        if pid := chosen.data() or self._on_add_proxy():
            self._pick_proxy(key, list(dict.fromkeys([*self.proxies.line(key), pid])))
            self._later()

    # ---------- 代理分頁 ----------
    def _build_proxies_tab(self) -> QWidget:
        body = QWidget()
        self.proxy_body = QVBoxLayout(body)
        self.proxy_body.setContentsMargins(10, 0, 0, 12)
        self.proxy_body.setSpacing(14)
        self.proxy_scroll = scroll_area(body, self.proxy_body)
        self._speedtest: SpeedTest | None = None
        self._tested: dict[str, Result | None] = {}         # 每個代理本身好不好；None 是正在測
        self._took: dict[str, dict[str, float | None]] = {}     # {網站: {代理: 連上要幾秒，連不上是 None}}
        self._cells: dict[tuple[str, str], QLabel] = {}
        good, took = self.diary.latest()                    # 上次測的，打開就看得到
        if good:
            self._tested, self._took = {p: Result(good=n) for p, n in good.items()}, took
        return self.proxy_scroll

    def _refresh_proxies_tab(self) -> None:
        self._clear(self.proxy_body)
        self._cells = {}
        self._proxy_list_card()
        if self.proxies.list:
            self._speed_table_card()
        self.proxy_body.addStretch()

    def _proxy_list_card(self) -> None:
        full = len(self.proxies.list) >= MOST
        v = self._card("代理清單", button("匯入…", self._on_import_proxies, name="link", tip="一次貼上很多個，或選一個檔案"),
                       button("加入代理", self._on_add_proxy, name="soft"), into=self.proxy_body)
        if not self.proxies.list:
            v.addWidget(note("還沒有加入。有用 Clash 之類的軟體時，通常只要讓它設定 Windows 的代理就好，不必在這裡加。"))
        else:
            v.addWidget(note("哪個網站用哪幾個、先用誰，到「網站」分頁的「整體設定」選；也可以點進網站另外排。"))
        for p in self.proxies.list:
            v.addLayout(self._proxy_row(p))
        if full:
            v.addWidget(note("清單最多 {n} 個，已經滿了。", n=MOST))

    def _proxy_row(self, p: Proxy) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(4)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(ElidedLabel(p.name, "h2"))
        words.addWidget(ElidedLabel(p.address(), "muted"))
        where = [tr("{site}（第 {n}）", site=self._proxy_place(k), n=n) for k, n in self.proxies.used_by(p.id)
                 if not k or k == GITHUB or k in self.registry.sites]
        words.addWidget(note("用在：{names}", names=where) if where else note("還沒有網站用它"))
        if p.lost:
            lost = note("密碼打不開了（可能換過電腦），按「編輯」重新填。")
            set_look(lost, "tone", "bad")
            words.addWidget(lost)
        if self.proxies.down(p.id):
            bad = note("壞了，用它的網站先換下一個。恢復、而且穩定之後，會自己換回來。")
            set_look(bad, "tone", "warn")
            words.addWidget(bad)
        h.addLayout(words, 1)
        if self.proxies.down(p.id):
            h.addWidget(button("現在換回來", lambda: self._on_proxy_back(p.id), name="link"), 0, Qt.AlignTop)
        h.addWidget(button("編輯", lambda: self._on_edit_proxy(p.id), name="text"), 0, Qt.AlignTop)
        h.addWidget(button("刪除", lambda: self._on_drop_proxy(p.id), name="text"), 0, Qt.AlignTop)
        return h

    # ---------- 測速的表 ----------
    def _speed_table_card(self) -> None:
        busy = self._speedtest is not None
        sort = button("照測速結果排", self._on_rank_proxies, name="link", tip="每一站各自把最快的排第一，連不上的排最後")
        sort.setEnabled(not busy and bool(self._took))
        v = self._card("測速", sort, button("停止" if busy else "開始測速", self._on_speedtest, name="soft"), into=self.proxy_body)
        v.addWidget(note("看每個代理連每個漫畫網站要幾秒。只連上打個招呼，不讀網頁、不抓圖；同一個網站會隔一下才換下一個。"))
        self._auto_lines(v)
        if not self._tested:
            return
        sites = [c for c in self.registry.all_sites() if c.enabled]
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(0, 2)
        for x, c in enumerate(sites, 1):
            t = ElidedLabel(short_name(c), "muted")
            t.setAlignment(Qt.AlignCenter)
            grid.addWidget(t, 0, x)
            grid.setColumnStretch(x, 1)
        for y, (pid, p) in enumerate([*([(NONE, None)] if NONE in self._tested else []), *((p.id, p) for p in self.proxies.list if p.id in self._tested)], 1):
            words = QVBoxLayout()
            words.setSpacing(0)
            name = ElidedLabel("")
            put(name, "{name}" if p else "直接連", **({"name": p.name} if p else {}))
            words.addWidget(name)
            self._cells[pid, ""] = state = ElidedLabel("", "muted")
            words.addWidget(state)
            grid.addLayout(words, y, 0)
            for x, c in enumerate(sites, 1):
                self._cells[pid, c.key] = cell = label("", "muted")
                cell.setAlignment(Qt.AlignCenter)
                cell.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                grid.addWidget(cell, y, x)
        v.addLayout(grid)
        self._fill_table()

    def _fill_table(self) -> None:
        """只改字，不重建：測的時候一秒會進來好幾個結果。"""
        busy = self._speedtest is not None
        for (pid, key), w in self._cells.items():
            r = self._tested.get(pid)
            if not key:
                text, tone, args = ("正在測…", "", {}) if r is None else ("帳號或密碼太長", "bad", {}) if r.long else (
                    "帳號或密碼不對", "bad", {}) if r.auth else ("不通", "bad", {}) if not r.good else (
                    "{n} 次通 {good} 次", "ok" if r.good == TRIES else "warn", {"n": TRIES, "good": r.good})
                put(w, text, **args)
                set_look(w, "tone", tone)
                continue
            took = self._took.get(key, {})
            fastest = min((s for i, s in took.items() if i != NONE and s is not None), default=None)
            if pid in took:
                s = took[pid]
                put(w, "連不上") if s is None else w.setText(f"{s:.2f}")
                set_look(w, "tone", "bad" if s is None else "ok" if pid != NONE and s == fastest else "")
            else:
                w.setText("…" if busy and not (r and not r.good) else "—")
                set_look(w, "tone", "")

    def _on_speedtest(self) -> None:
        if self._speedtest is not None:
            self._speedtest.cancel.set()
            return
        routes = [(NONE, Route(direct=True)), *((p.id, Route(p)) for p in self.proxies.list)]
        self._tested, self._took = {}, {}
        self._start_speedtest(routes, self._site_addresses())

    def _testing_proxies(self) -> bool:
        return self._speedtest is not None

    def _test_proxies(self, ids: list[str], sites: list[tuple[str, str, int]]) -> None:
        """自動測的：不測直接連那條，沒有測到的格子留著上次的。"""
        self._start_speedtest([(i, Route(self.proxies.get(i))) for i in ids], sites, SLOWLY)

    def _start_speedtest(self, routes: list, sites: list, gap: float | None = None) -> None:
        self._tested.update(dict.fromkeys(name for name, _ in routes))
        for took in self._took.values():
            for name, _ in routes:
                took.pop(name, None)
        t = SpeedTest(routes, sites, gap)
        t.done.connect(self._on_tested, Qt.QueuedConnection)
        t.reached.connect(self._on_reached, Qt.QueuedConnection)
        t.finished.connect(self._on_speedtest_end, Qt.QueuedConnection)
        self._speedtest = t
        self._later()
        t.start()

    def _on_tested(self, pid: str, result: Result) -> None:
        if pid in self._tested:
            self._tested[pid] = result
            self._fill_table()

    def _on_reached(self, pid: str, key: str, seconds: float | None) -> None:
        self._took.setdefault(key, {})[pid] = seconds
        self._fill_table()

    def _on_speedtest_end(self) -> None:
        self._speedtest.wait()                      # 理由同 _on_check_finished
        t, self._speedtest = self._speedtest, None
        ids = {p.id for p in self.proxies.list}
        if t.cancel.is_set():                       # 只測到一半的不能拿來排
            self._took = {}
            if t.gap is not None and not self._closing:         # 使用者把自動測的停掉：今天不要再測
                self.diary.last = time.time()
                self.diary.save()
        elif not self._closing:
            tried = {name for name, _ in t.routes} & ids
            self.diary.add({i: self._tested[i].good for i in tried if self._tested.get(i)},
                           {key: {i: s for i, s in self._took.get(key, {}).items() if i in tried} for key, _h, _p in t.sites}, tried == ids)
            self.diary.save()
        self._tested = {k: v for k, v in self._tested.items() if v is not None}
        self._refresh_proxies_tab()
        if not t.cancel.is_set():
            self._tune_proxies()

    # ---------- 每天自動測 ----------
    def _auto_lines(self, v: QVBoxLayout) -> None:
        on = self._proxy_auto()
        about = note("先比穩不穩，再比快不快，快三成以上才換。網站喊過忙或擋過我們的，一天內不測也不換。")
        self._line(v, "每天自動測一次，並調整每個網站的順序", Toggle(on, self._on_proxy_auto, "每天自動測一次，並調整每個網站的順序"), about)
        if not on:
            return
        if not self._proxy_sites():
            warn = note("還沒有網站用清單裡的代理，所以不會測。到「網站」分頁選「照順序用清單裡的代理」。")
            set_look(warn, "tone", "warn")
            v.addWidget(warn)
        elif self.diary.last:
            v.addWidget(note("上次測完：{when}", when=time.strftime("%m/%d %H:%M", time.localtime(self.diary.last))))
        for m in self.diary.moves[:-4:-1]:
            if (p := self.proxies.get(m["first"])) and m["site"] in self.registry.sites:
                v.addWidget(note("{when}　{site} 改成先用「{name}」：{why}", when=time.strftime("%m/%d", time.localtime(m["at"])),
                                 site=self._proxy_place(m["site"]), name=p.name, why=tr("比較穩" if m["why"] == STEADY else "比較快")))

    def _on_proxy_auto(self, on: bool) -> None:
        if not on and self._speedtest is not None and self._speedtest.gap is not None:
            self._speedtest.cancel.set()
        self._set_proxy_auto(on)
        self._later()

    def _on_rank_proxies(self) -> None:
        before = self.proxies.choices()
        n = self._rank_proxies(self._took)
        if not n:
            self.toast.say("沒有可以排的網站：都選了不用代理，或是都連不上")
            return

        def undo() -> None:
            self._put_proxy_choices(before)
            self._refresh_sites()
        self._later()
        self.toast.say("{n} 站各自排好了，最快的在第一個。選了不用代理的沒有動", undo, n=n)

    # ---------- 加入、匯入、編輯、刪除 ----------
    def _on_add_proxy(self) -> str:
        """回傳新的代理的 id；沒有加是空字串。"""
        if len(self.proxies.list) >= MOST:
            self.toast.say("清單最多 {n} 個，已經滿了。", n=MOST)
            return ""
        dlg = ProxyDialog(parent=self)
        if dlg.exec() != QDialog.Accepted:
            return ""
        p = self.proxies.put(**dlg.result_args)
        self._save_proxies()
        self._log(tr("已加入代理：{name}", name=p.name))
        self._later()
        self._say_how_to_use(1)
        QTimer.singleShot(3000, self._proxy_day)            # 新加入的先測一次
        return p.id

    def _on_import_proxies(self) -> None:
        dlg = ProxyImport(self.proxies, self)
        if dlg.exec() == QDialog.Accepted and (n := self.proxies.add_many(dlg.items)):
            self._save_proxies()
            self._log(tr("已匯入 {n} 個代理", n=n))
            self._later()
            self._say_how_to_use(n)
            QTimer.singleShot(3000, self._proxy_day)

    def _say_how_to_use(self, n: int) -> None:
        self.toast.say("已加入 {n} 個，排在整體順序的最後面當備援" if self.proxies.line() else
                       "已加入 {n} 個。到「網站」分頁的「整體設定」選「照順序用清單裡的代理」，才會用到", n=n)

    def _on_edit_proxy(self, pid: str) -> None:
        old = self.proxies.get(pid)
        dlg = ProxyDialog(old, self)
        if dlg.exec() == QDialog.Accepted:
            new = self.proxies.put(**dlg.result_args)
            self._log(tr("已修改代理：{name}", name=new.name))
            if new.url() != old.url():              # 只改名稱的，測過的還算數
                self._forget_test(pid)
                QTimer.singleShot(3000, self._proxy_day)
            self._save_proxies()
            self._later()

    def _on_proxy_back(self, pid: str) -> None:
        self.proxies.back(pid)
        self._log(tr("代理換回「{name}」", name=self.proxies.get(pid).name))
        self._later()

    def _on_drop_proxy(self, pid: str) -> None:
        p = self.proxies.get(pid)
        alone = [self._proxy_place(k) for k, _n in self.proxies.used_by(pid) if len(self.proxies.line(k)) == 1
                 and (not k or k == GITHUB or k in self.registry.sites)]
        text = tr("刪除代理「{name}」？", name=p.name)
        if alone:
            text += "\n\n" + tr("{names} 只排了它一個，刪掉後會改成別的路，可能就變成直接連。", names=alone)
        if QMessageBox.question(self, tr("刪除代理"), text) == QMessageBox.Yes:
            self.proxies.drop(pid)
            self._forget_test(pid)
            self._save_proxies()
            self._log(tr("已刪除代理：{name}", name=p.name))
            self._later()

    def _forget_test(self, pid: str) -> None:
        self._tested.pop(pid, None)
        self.diary.forget(pid)
        self.diary.save()
        for took in self._took.values():
            took.pop(pid, None)
