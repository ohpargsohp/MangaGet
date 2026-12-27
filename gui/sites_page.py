"""
gui/sites_page.py — 主視窗的「網站」頁：左邊選，右邊改

左邊：整體設定、照使用順序排的網站、MangaGet 更新。
右邊：選到那一項的開關、順序、速度、代理。改了馬上生效，沒有「儲存」。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QRadioButton, QSizePolicy, QVBoxLayout, QWidget,
)

from core.download_manager import MAX_CHECKS, MAX_COMICS, MAX_IMAGE_WORKERS, MAX_LOOKUP_WORKERS, MAX_REST, MAX_TOTAL
from core.i18n import tr
from core.parser_engine import has_parallel_lookup
from core.planner import ENOUGH
from core.proxy import GITHUB, NONE, SAME, SYSTEM, Proxy, Route, system_proxy
from core.site_registry import SiteConfig, site_domain
from core.speedtest import TRIES, Result, SpeedTest
from gui.proxy_dialog import ProxyDialog
from gui.site_editor import SiteEditor
from gui.widgets import EDGE, RATES, ElidedLabel, Toggle, button, label, put, rate_label, scroll_area, set_look, stepper

WHOLE = ""              # 左邊第一項：整體設定


def note(text: str = "", /, **args) -> QLabel:
    w = label("", "muted")
    if text:
        put(w, text, **args)
    w.setWordWrap(True)         # 英文比較長；不換行會把整頁撐寬，右邊的按鈕就看不到
    return w


def clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if old := item.widget():
            old.hide()
            old.deleteLater()
        elif inner := item.layout():
            clear(inner)


class SiteRow(QPushButton):
    """左邊清單的一列：第幾個用、名稱、一個小標記。"""

    def __init__(self, key: str, number: str, on_pick):
        super().__init__()
        self.key = key
        self.setObjectName("siteRow")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setMinimumHeight(42)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 12, 0)
        h.setSpacing(8)
        if number:
            n = label("", "muted")
            n.setText(number)
            n.setFixedWidth(16)
            h.addWidget(n)
        self.name = ElidedLabel("")
        self.badge = label("", "muted")
        h.addWidget(self.name, 1)
        h.addWidget(self.badge)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.clicked.connect(lambda _=False: on_pick(key))


class SitesPage:
    """MainWindow 的一部分，只是分檔寫；用到的 self.dl、self.registry、self.proxies 等都在 MainWindow。"""

    # ---------- 版面 ----------
    def _build_sites_page(self) -> QWidget:
        w = QWidget()
        page = QVBoxLayout(w)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, EDGE, 0)
        head.addWidget(label("網站", "h1"))
        head.addStretch()
        head.addWidget(button("重新載入", self._on_reload_sites, name="text", tip="自己改過 sites 資料夾裡的設定檔時用"))
        head.addWidget(button("新增網站", self._on_add_site, name="text"))
        page.addLayout(head)
        both = QHBoxLayout()
        both.setContentsMargins(10, 0, 0, 0)
        both.setSpacing(14)
        left = QFrame()
        left.setObjectName("card")
        left.setFixedWidth(228)
        self.site_rows = QVBoxLayout()
        self.site_rows.setContentsMargins(0, 0, 0, 0)
        self.site_rows.setSpacing(2)
        inner = QVBoxLayout(left)
        inner.setContentsMargins(6, 6, 6, 6)
        inner.addLayout(self.site_rows)
        body = QWidget()
        self.site_detail = QVBoxLayout(body)
        self.site_detail.setContentsMargins(0, 0, 0, 12)
        self.site_detail.setSpacing(14)
        both.addWidget(left, 0, Qt.AlignTop)
        self.site_scroll = scroll_area(body, self.site_detail)
        both.addWidget(self.site_scroll, 1)
        page.addLayout(both, 1)
        self._site_now = WHOLE
        self._speedtest: SpeedTest | None = None
        self._tested: dict[str, Result | None] = {}         # 測速結果；None 是正在測
        return w

    def _refresh_sites(self) -> None:
        self._refresh_site_rows()
        self._refresh_site_detail()

    def _site_switched(self) -> None:
        self._refresh_site_rows()                   # 不重建右邊，否則手上的開關會被換掉

    def _show_site(self, key: str) -> None:
        self._site_now = key
        for r in self.findChildren(SiteRow):
            r.setChecked(r.key == key)
        self._refresh_site_detail()
        self.site_scroll.verticalScrollBar().setValue(0)

    def _later(self) -> None:
        QTimer.singleShot(0, self._refresh_sites)           # 等這個按鈕的事件跑完再換掉它

    # ---------- 左邊 ----------
    def _refresh_site_rows(self) -> None:
        clear(self.site_rows)
        sites = self.registry.all_sites()
        if self._site_now not in (WHOLE, GITHUB) and self._site_now not in self.registry.sites:
            self._site_now = WHOLE
        rows = [(WHOLE, "")] + [(c.key, str(i)) for i, c in enumerate(sites, 1)] + [(GITHUB, "")]
        for key, number in rows:
            r = SiteRow(key, number, self._show_site)
            cfg = self.registry.sites.get(key)
            if cfg:
                r.name.set_full(cfg.name)
                self._put_badge(r.badge, cfg)
                set_look(r.name, "off", "false" if cfg.enabled else "true")
            else:
                put(r.name, "MangaGet 更新" if key else "整體設定")
                self._put_proxy_badge(r.badge, key)
            r.setAccessibleName(f"{r.name.full()} {r.badge.text()}".strip())
            r.setChecked(key == self._site_now)
            self.site_rows.addWidget(r)

    def _put_badge(self, w: QLabel, cfg: SiteConfig) -> None:
        """只放一個最要緊的：關著 → 代理跟別人不一樣 → 快不快。"""
        if not cfg.enabled:
            put(w, "已關閉")
        elif not self._put_proxy_badge(w, cfg.key):
            rate = self.dl.rate_of(cfg.key)
            if rate.level == "told":
                put(w, "隔 {n} 秒", n=f"{rate.seconds:g}")
            elif rate.level != "few":
                word, tone = RATES[rate.level]
                put(w, word)
                set_look(w, "tone", tone)

    def _put_proxy_badge(self, w: QLabel, key: str) -> bool:
        value = self.proxies.choice(key)
        pair = self.proxies.pair(self.proxies.all if value == SAME else value)
        if pair and pair.on_spare:
            put(w, "用備用的")
            set_look(w, "tone", "warn")
            return True
        if p := self.proxies.get(value):
            w.setText(p.name if len(p.name) <= 8 else p.name[:7] + "…")
        elif value == NONE:
            put(w, "直接連")
        return value not in (SAME, SYSTEM)

    # ---------- 右邊 ----------
    def _card(self, title: str = "", *extra) -> QVBoxLayout:
        c = QFrame()
        c.setObjectName("card")
        v = QVBoxLayout(c)
        v.setContentsMargins(18, 14, 16, 14)
        v.setSpacing(8)
        if title:
            h = QHBoxLayout()
            h.addWidget(label(title, "h2"), 1)
            for x in extra:
                h.addWidget(x)
            v.addLayout(h)
        self.site_detail.addWidget(c)
        return v

    @staticmethod
    def _line(into, text: str, widget, hint: QLabel | None = None) -> None:
        h = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(2)
        name = label(text)
        name.setWordWrap(True)
        words.addWidget(name)
        if hint is not None:
            words.addWidget(hint)
        h.addLayout(words, 1)
        h.addSpacing(10)
        h.addWidget(widget, 0, Qt.AlignVCenter)
        into.addLayout(h)

    def _refresh_site_detail(self) -> None:
        clear(self.site_detail)
        self.total_hint = None
        cfg = self.registry.sites.get(self._site_now)
        if cfg:
            self._site_card(cfg)
        elif self._site_now == GITHUB:
            v = self._card("MangaGet 更新")
            v.addWidget(note("連 GitHub 檢查新版、下載新版時走哪條路。漫畫網站不受影響。"))
            self._proxy_card(GITHUB)
        else:
            self._whole_cards()
        self.site_detail.addStretch()           # 用對齊的話，會換行的說明高度會算錯，字被切掉

    def _whole_cards(self) -> None:
        v = self._card()
        self.total_hint = note()
        self._line(v, "全部網站加起來，一次下載幾部", stepper(self.dl.total, self._set_total, low=0, high=MAX_TOTAL, zero="不限"), self.total_hint)
        self._refresh_total_hint()
        v = self._card("先用哪個網站", button("照速度排", self._on_order_by_speed, name="link",
                                         tip="照這台電腦量到的速度重排，快的在前。規定要慢慢抓的網站排最後"))
        v.addWidget(note("左邊的 1、2、3 就是順序，點進網站可以上移、下移。好幾個網站都有同一部時，用排在前面的；"
                         "但前面的話比較舊的話，會改用有最新話的那個。"))
        self._proxy_card(WHOLE)
        self._proxy_list_card()

    def _site_card(self, cfg: SiteConfig) -> None:
        key = cfg.key
        v = self._card()
        name = QVBoxLayout()
        name.setSpacing(1)
        name.addWidget(ElidedLabel(cfg.name, "h3"))
        name.addWidget(ElidedLabel(site_domain(cfg), "muted"))
        head = QHBoxLayout()
        head.addLayout(name, 1)
        switch = Toggle(cfg.enabled, lambda on: self._set_site_enabled(key, on))
        switch.setAccessibleName(cfg.name)
        head.addWidget(switch)
        v.addLayout(head)
        more = QHBoxLayout()
        more.setSpacing(4)
        more.addWidget(rate_label(self.dl.rate_of(key)), 1)
        keys = [c.key for c in self.registry.all_sites()]
        at = keys.index(key)
        for icon, tip, delta, can in (("up", "上移：先用它", -1, at > 0), ("down", "下移：晚一點才用它", 1, at < len(keys) - 1)):
            b = button("", lambda d=delta: self._move_site(key, d), icon=icon, name="flat", tip=tip)
            b.setEnabled(can)
            more.addWidget(b)
        v.addLayout(more)

        body = QWidget()                    # 關掉的網站，下面都收起來
        self.site_detail.addWidget(body)
        outer, self.site_detail = self.site_detail, QVBoxLayout(body)
        self.site_detail.setContentsMargins(0, 0, 0, 0)
        self.site_detail.setSpacing(14)
        self._speed_card(cfg)
        self._proxy_card(key)
        self.site_detail = outer
        body.setVisible(cfg.enabled)
        switch.toggled.connect(body.setVisible)
        foot = QHBoxLayout()
        foot.setSpacing(4)
        foot.addWidget(button("進階…", lambda: self._on_edit_site(key), name="text", tip="怎麼讀這個網站：網址規則、章節清單、圖片外掛"))
        foot.addWidget(button("刪除", lambda: self._on_delete_site(key), name="text"))
        foot.addStretch()
        last = QWidget()
        last.setLayout(foot)
        foot.setContentsMargins(0, 0, 0, 0)
        self.site_detail.addWidget(last)

    def _speed_card(self, cfg: SiteConfig) -> None:
        key, sp = cfg.key, self.dl.speed_of(cfg.key)
        v = self._card("速度")
        v.addWidget(note("同時抓越多、休息越短就越快，但網站的負擔越重，也越容易被暫時封鎖。「同時抓圖」是這個網站全部加起來。"))
        fields = [("同時下載幾部", "comics", 1, MAX_COMICS), ("同時抓圖", "images", 1, MAX_IMAGE_WORKERS), ("每話休息（秒）", "rest", 0, MAX_REST)]
        if has_parallel_lookup(cfg):
            fields.insert(1, ("同時查網址", "lookups", 1, MAX_LOOKUP_WORKERS))
        for text, field, low, high in fields:
            self._line(v, text, stepper(getattr(sp, field), lambda n, f=field: self._set_speed(key, **{f: n}), low=low, high=high))
        v.addSpacing(4)
        v.addWidget(label("檢查新話、重掃來源", "muted"))
        for text, field, low, high in (("一次幾部", "checks", 1, MAX_CHECKS), ("每部間隔（秒）", "check_rest", 1, MAX_REST)):
            self._line(v, text, stepper(getattr(sp, field), lambda n, f=field: self._set_speed(key, **{f: n}), low=low, high=high))
        if cfg.page_interval:
            v.addWidget(note("這個網站規定讀網頁至少隔 {n} 秒。下載每話之間最少會隔這麼久，檢查新話也是一次一部、照這個間隔。", n=round(cfg.page_interval)))
        foot = QHBoxLayout()
        foot.setSpacing(4)
        foot.addWidget(button("套用到其他網站", lambda: self._on_copy_speed(key), name="text", tip="要慢慢來的網站不會套用"))
        foot.addWidget(button("恢復預設", lambda: self._on_reset_speed(key), name="text"))
        foot.addStretch()
        v.addLayout(foot)

    # ---------- 右邊：代理 ----------
    def _proxy_card(self, key: str) -> None:
        v = self._card("代理")
        now = self.proxies.choice(key)
        whole = self.proxies.get(self.proxies.all)
        if key:
            text, args = {SYSTEM: ("跟整體一樣（跟著 Windows）", {}), NONE: ("跟整體一樣（不用代理）", {})}.get(
                self.proxies.all, ("跟整體一樣（{name}）", {"name": whole.name if whole else ""}))
            options = [(SAME, text, args)]
        else:
            there = system_proxy() is not None
            options = [(SYSTEM, "跟著 Windows 的設定（現在有設）" if there else "跟著 Windows 的設定（現在沒有設，就是直接連）", {})]
        options.append((NONE, "不用代理，直接連", {}))
        options += [(p.id, "{name}", {"name": p.name}) for p in self.proxies.list]
        for value, text, args in options:
            r = QRadioButton()
            put(r, text, **args)
            r.setToolTip(r.text())
            r.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)       # 名稱太長時不要把整頁撐寬
            r.setProperty("choice", value)
            r.setChecked(value == now)
            r.setCursor(Qt.PointingHandCursor)
            r.clicked.connect(lambda _=False, x=value: self._on_pick_proxy(key, x))
            v.addWidget(r)
        if key and not self.proxies.list:
            v.addWidget(note("要用別的代理，先到「整體設定」加入。"))
        elif self.proxies.route(key).own:
            pair = self.proxies.route(key).pair
            if pair and pair.on_spare:
                w = note("「{name}」壞了，現在用備用的「{spare}」。它恢復、而且穩定之後，會自己換回來。", name=pair.main.proxy.name, spare=pair.spare.proxy.name)
                set_look(w, "tone", "warn")
                v.addWidget(w)
            elif pair:
                v.addWidget(note("壞了會先改用「{spare}」。兩個都壞就先等著，不會自己改成直接連。", spare=pair.spare.proxy.name))
            else:
                v.addWidget(note("代理沒反應時會先等著，不會自己改成直接連。"))

    def _proxy_list_card(self) -> None:
        busy = self._speedtest is not None
        test = button("停止測速" if busy else "測速", self._on_speedtest, name="link", tip="看每條路多快有人應、穩不穩、各網站連不連得到")
        v = self._card("代理清單", test, button("加入代理", self._on_add_proxy, name="soft"))
        if not self.proxies.list:
            v.addWidget(note("還沒有加入。有用 Clash 之類的軟體時，通常只要讓它設定 Windows 的代理就好，不必在這裡加。"))
        rows = [(p.id, p) for p in self.proxies.list]
        if self._tested or busy:
            rows.insert(0, (NONE, None))                # 直接連也一起測，才有得比
        for pid, p in rows:
            self._proxy_row(v, pid, p)

    def _proxy_row(self, into, pid: str, p: Proxy | None) -> None:
        h = QHBoxLayout()
        h.setSpacing(4)
        words = QVBoxLayout()
        words.setSpacing(2)
        if p:
            words.addWidget(ElidedLabel(p.name, "h2"))
            words.addWidget(ElidedLabel(p.address(), "muted"))
            if pair := self.proxies.pair(pid):
                spare = pair.spare.proxy.name
                line = note("壞了，現在用備用的「{spare}」" if pair.on_spare else "備用：{spare}", spare=spare)
                if pair.on_spare:
                    set_look(line, "tone", "warn")
                words.addWidget(line)
                if pair.on_spare:
                    h2 = QHBoxLayout()
                    h2.addWidget(button("現在換回來", lambda: self._on_proxy_back(pid), name="link"))
                    h2.addStretch()
                    words.addLayout(h2)
            if p.lost:
                lost = note("密碼打不開了（可能換過電腦），按「編輯」重新填。")
                set_look(lost, "tone", "bad")
                words.addWidget(lost)
        else:
            words.addWidget(label("不用代理，直接連", "h2"))
        if pid in self._tested:
            words.addWidget(self._result_note(pid, self._tested[pid]))
        h.addLayout(words, 1)
        if p:
            h.addWidget(button("編輯", lambda: self._on_edit_proxy(pid), name="text"), 0, Qt.AlignTop)
            h.addWidget(button("刪除", lambda: self._on_drop_proxy(pid), name="text"), 0, Qt.AlignTop)
        into.addLayout(h)

    @staticmethod
    def _result_note(pid: str, r: Result | None) -> QLabel:
        if r is None:
            return note("正在測…")
        if r.auth:
            w = note("帳號或密碼不對，按「編輯」改。")
        elif not r.good:
            w = note("不通。看看代理軟體有沒有打開，位址和埠號對不對。" if pid != NONE else "不通。")
        else:
            lost = [name for name, ok in r.sites.items() if not ok]
            args = {"s": f"{r.seconds:.2f}", "good": r.good, "n": TRIES, "names": lost}
            w = note("{s} 秒有人應，{n} 次通 {good} 次。連不到：{names}" if lost else "{s} 秒有人應，{n} 次通 {good} 次。各網站都連得到", **args)
        set_look(w, "tone", "bad" if r.auth or not r.good else "warn" if r.good < TRIES or not all(r.sites.values()) else "ok")
        return w

    def _refresh_total_hint(self) -> None:
        """設了上限，網站之間就會搶位子，先講清楚。"""
        if self.total_hint is not None:
            put(self.total_hint, "位子是共用的，滿了的話，別的網站要等有人抓完才輪得到。想要互不等待就調回不限。" if self.dl.total
                else "每個網站各抓各的，互不等待。一個網站同時幾部，點進那個網站調。")

    # ---------- 順序、速度 ----------
    def _move_site(self, key: str, delta: int) -> None:
        self.registry.move(key, delta)
        self._put_order(self.registry.order)
        self._later()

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
        self._later()
        self.toast.say("已照速度重排，之後的建議會跟著新順序", undo)

    def _change_speeds(self, speeds: dict, text: str, **args) -> None:
        before = self._put_speeds(speeds)

        def undo() -> None:
            self._put_speeds(before)
            self._refresh_sites()
        self._later()
        self.toast.say(text, undo, **args)

    def _on_copy_speed(self, key: str) -> None:
        """規定要隔很久的、設定檔寫了要抓慢一點的，都不動：那是為了不被封。"""
        others = [c for c in self.registry.sites.values() if c.key != key]
        gentle = [c.name for c in others if c.page_interval or c.speed]
        to = {c.key: self.dl.speed_of(key) for c in others if c.name not in gentle}
        if not to:
            self.toast.say("其他網站都要慢慢來，沒有套用")
            return
        self._change_speeds(to, "已套用到 {n} 個網站。要慢慢來的沒有動：{names}" if gentle else "已套用到 {n} 個網站", n=len(to), names=gentle)

    def _on_reset_speed(self, key: str) -> None:
        self._change_speeds({key: None}, "{name} 的速度已恢復預設", name=self.registry.sites[key].name)

    # ---------- 代理 ----------
    def _on_pick_proxy(self, key: str, value: str) -> None:
        self._pick_proxy(key, value)
        self._later()

    def _on_add_proxy(self) -> None:
        dlg = ProxyDialog(others=self.proxies.list, parent=self)
        if dlg.exec() == QDialog.Accepted:
            p = self.proxies.put(**dlg.result_args)
            self._save_proxies()
            self._log(tr("已加入代理：{name}", name=p.name))
            self._later()
            self.toast.say("已加入「{name}」。在上面選它，或點進網站選，才會用到", name=p.name)

    def _on_edit_proxy(self, pid: str) -> None:
        dlg = ProxyDialog(self.proxies.get(pid), [p for p in self.proxies.list if p.id != pid], self)
        if dlg.exec() == QDialog.Accepted:
            self.proxies.put(**dlg.result_args)
            self._tested.pop(pid, None)
            self._save_proxies()
            self._later()

    def _on_proxy_back(self, pid: str) -> None:
        if pair := self.proxies.pair(pid):
            pair.back()
            self._log(tr("代理換回「{name}」", name=pair.main.proxy.name))
            self._later()

    def _on_drop_proxy(self, pid: str) -> None:
        p, used = self.proxies.get(pid), self.proxies.used_by(pid)
        names = [tr("整體設定") if not k else tr("MangaGet 更新") if k == GITHUB else self.registry.sites[k].name
                 for k in used if not k or k == GITHUB or k in self.registry.sites]
        names += [tr("「{name}」的備用", name=x.name) for x in self.proxies.list if x.backup == pid]
        text = tr("刪除代理「{name}」？", name=p.name)
        if names:
            text += "\n\n" + tr("正在用它的：{names}。刪掉後會改成別的路，可能就變成直接連；當備用的，就變成沒有備用。", names=names)
        if QMessageBox.question(self, tr("刪除代理"), text) == QMessageBox.Yes:
            self.proxies.drop(pid)
            self._tested.pop(pid, None)
            self._save_proxies()
            self._later()

    def _on_speedtest(self) -> None:
        if self._speedtest is not None:
            self._speedtest.cancel.set()
            return
        routes = [(NONE, Route(direct=True)), *((p.id, Route(p)) for p in self.proxies.list)]
        self._tested = dict.fromkeys((name for name, _ in routes), None)
        t = SpeedTest(routes, self._site_addresses())
        t.done.connect(self._on_tested, Qt.QueuedConnection)
        t.finished.connect(self._on_speedtest_end, Qt.QueuedConnection)
        self._speedtest = t
        self._later()
        t.start()

    def _on_tested(self, pid: str, result: Result) -> None:
        if pid in self._tested:
            self._tested[pid] = result
            if self._site_now == WHOLE:
                self._refresh_site_detail()

    def _on_speedtest_end(self) -> None:
        self._speedtest.wait()                      # 理由同 _on_check_finished
        self._speedtest = None
        self._tested = {k: v for k, v in self._tested.items() if v is not None}         # 停下來時還沒測到的
        if self._site_now == WHOLE:
            self._refresh_site_detail()

    # ---------- 新增、編輯、刪除網站 ----------
    def _on_add_site(self) -> None:
        dlg = SiteEditor(parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            if not cfg.key:
                QMessageBox.warning(self, tr("錯誤"), tr("站台代號不可為空"))
                return
            self.registry.sites[cfg.key] = cfg
            self.registry.save(cfg)
            self._site_now = cfg.key
            self._later()

    def _on_edit_site(self, key: str) -> None:
        dlg = SiteEditor(self.registry.sites[key], parent=self)
        if dlg.exec():
            cfg = dlg.result_config()
            self.registry.sites[cfg.key] = cfg
            self.registry.save(cfg)
            self._later()

    def _on_delete_site(self, key: str) -> None:
        if QMessageBox.question(self, tr("確認"), tr("刪除站台設定「{key}」？", key=key)) == QMessageBox.Yes:
            self.registry.delete(key)
            self._later()

    def _on_reload_sites(self) -> None:
        self.registry.load()
        self._refresh_sites()
        self._log(tr("已重新載入站台設定"))
