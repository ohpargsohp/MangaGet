"""gui/ai_page.py — 主視窗的「AI」頁：開關、接上 AI 程式、三段權限、AI 做過什麼；還有「先問我」的小視窗"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from core import ai_apps
from core.ai_desk import BIG, DAILY, PERMITS, how, rules
from core.i18n import language, tr
from gui import lang
from gui.ai_copy import CopyDialog
from gui.widgets import ElidedLabel, Toggle, button, choices, label, put, scroll_area, set_look

SHOWN = 45, 15              # 紀錄一次畫幾筆：做過的事、看過的。太多會拖慢這一頁
STEPS = ((50, "50"), (200, "200"), (500, "500"), (0, "不限"))
WHAT = {"view": ("查看", "搜尋、看書架和下載進度、檢查新話"),
        "download": ("下載", "加入下載、抓全部新話、核對頁數"),
        "tasks": ("管理任務", "暫停、繼續、調順序、移除"),
        "shelf": ("書架與書籤", "加入、移除、追蹤。不會刪檔案"),
        "cbz": ("轉 CBZ", "開始、停止、切換自動轉"),
        "source": ("換網站", "缺的話改從別的網站抓，一部或整批換過去"),
        "delete": ("刪除檔案", "只丟到資源回收筒，丟不進去就不刪"),
        "settings": ("改設定", "速度、網站順序、存放位置。這一頁除外"),
        "sites": ("管理網站", "開關、新增、修改、刪除網站")}
LEVEL_WORDS = (("off", "不開放"), ("ask", "先問我"), ("do", "直接做"))
STATE_WORDS = {"seen": ("看過", ""), "done": ("完成", "ok"), "waiting": ("等你決定", "warn"), "refused": ("你不允許", ""),
               "expired": ("沒有人按，沒做", ""), "failed": ("沒做成", "bad"), "off": ("沒有開放，沒做", ""), "undone": ("已復原", "")}


def words(text: str, args: dict) -> str:
    """AI 做的事，翻成現在的語言。"""
    return tr(text, **args)


def _plain(w: QLabel) -> QLabel:
    """漫畫名和 AI 程式的名字是別人給的，不能當成 HTML。"""
    w.setTextFormat(Qt.PlainText)
    return w


class AskDialog(QDialog):
    """先問我：一次問一件。不搶鍵盤，也沒有預設按鈕，免得正在打字時不小心按到允許。"""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.now = win, None
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMinimumWidth(460)
        lang.bind(self, "setWindowTitle", "AI 想做一件事")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 16)
        v.setSpacing(10)
        self.title = _plain(label("", "h2"))
        self.title.setWordWrap(True)
        self.lines = _plain(label("", "muted"))
        self.lines.setWordWrap(True)
        self.more = label("", "muted")
        for w in (self.title, self.lines, self.more):
            v.addWidget(w)
        foot = QHBoxLayout()
        foot.addStretch()
        self.no_btn = button("不允許", lambda: self._decide(False))
        self.yes_btn = button("允許這一次", lambda: self._decide(True), name="soft")
        for b in (self.no_btn, self.yes_btn):
            b.setAutoDefault(False)
            foot.addWidget(b)
        v.addSpacing(6)
        v.addLayout(foot)
        # 前一件剛按完，下一件馬上出現在同一個位置，連點兩下會沒看過的也一起決定了
        self._calm = QTimer(self, singleShot=True, interval=600)
        self._calm.timeout.connect(lambda: self._lock(False))

    def next(self) -> None:
        """換成最早的那一件；沒有了就收起來。"""
        todo = self.win.desk.to_show()
        first = todo[0] if todo else None
        if first is None:
            self.now = None
            self.hide()
            return
        if first is not self.now:
            self.now = first
            self._lock(True)
            self._calm.start()
        self.title.setText(tr("{who} 想要：{what}", who=first.who, what=words(first.text, first.args)))
        some = first.words()
        self.lines.setText("\n".join(some))
        self.lines.setVisible(bool(some))
        put(self.more, "後面還有 {n} 件要問你", n=len(todo) - 1)
        self.more.setVisible(len(todo) > 1)
        self.adjustSize()
        if not self.isVisible():
            self.show()
            QApplication.alert(self.win)            # 視窗縮小時，讓工作列閃一下

    def _lock(self, on: bool) -> None:
        self.yes_btn.setEnabled(not on)
        self.no_btn.setEnabled(not on)

    def _decide(self, yes: bool) -> None:
        if self.now is not None:
            self.win.desk.decide(self.now, yes)
        self.next()

    def reject(self) -> None:
        """按 X 或 Esc：當作不允許。"""
        self._decide(False)


class AiPage:
    """MainWindow 的一部分，只是分檔寫；做事的在 gui/ai_tools.py。"""

    def _build_ai_page(self) -> QWidget:
        w = QWidget()
        page = QVBoxLayout(w)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, 0, 0)
        head.addWidget(label("AI", "h1"))
        head.addStretch()
        page.addLayout(head)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(10, 0, 0, 12)
        v.setSpacing(0)
        page.addWidget(scroll_area(body, v), 1)

        def section(title: str, hint: str, *extra) -> QVBoxLayout:
            v.addSpacing(20)
            h = QHBoxLayout()
            h.setSpacing(8)
            h.addWidget(label(title, "h3"))
            h.addStretch()
            for x in extra:
                h.addWidget(x)
            v.addLayout(h)
            v.addSpacing(4)
            v.addWidget(_wrap(label(hint, "muted")))
            v.addSpacing(10)
            card = QFrame()
            card.setObjectName("card")
            box = QVBoxLayout(card)
            box.setContentsMargins(18, 4, 14, 4)
            box.setSpacing(0)
            v.addWidget(card)
            return box

        top = QHBoxLayout()
        top.setContentsMargins(0, 8, 0, 0)
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label("讓 AI 使用 MangaGet", "h2"))
        text.addWidget(_wrap(label("打開後，Claude 這類 AI 程式就能用 MangaGet 幫你找漫畫、看缺哪幾話、排下載。用說的就好。"
                                   "指令版 mangaget-cli 也看這個開關。", "muted")))
        top.addLayout(text, 1)
        self.ai_toggle = Toggle(self._ai_on(), self._set_ai, "讓 AI 使用 MangaGet")
        top.addWidget(self.ai_toggle, 0, Qt.AlignVCenter)
        v.addLayout(top)

        self.app_rows = section("接上 AI 程式", "按一下就幫你把設定加好，原本的設定會先備份。接好後，把那個 AI 程式完全關掉再打開。")
        rows = section("AI 可以做什麼", "「先問我」會先問過你，你允許才做。只有你能改這裡，AI 改不了。",
                       button("日常的直接做", self._ai_allow_daily, name="text"))
        self.level_boxes = {}
        for permit in PERMITS:
            box = choices(LEVEL_WORDS, self.desk.level(permit), lambda how, p=permit: self._set_level(p, how))
            self.level_boxes[permit] = box
            rows.addLayout(_row(label(WHAT[permit][0], "h2"), _wrap(label(WHAT[permit][1], "muted")), box))
            rows.addWidget(_line())
        self.chat_toggle = Toggle(self.desk.in_chat, lambda on: self._ai_save(chat=on), "直接在 AI 程式裡問我")
        rows.addLayout(_row(label("直接在 AI 程式裡問我", "h2"), _wrap(label(
            "支援的 AI 程式會當場問你，不支援的照樣跳出視窗。刪除檔案、管理網站和改存放位置一定跳視窗。", "muted")), self.chat_toggle))
        rows.addWidget(_line())
        self.big_box = choices(STEPS, self.desk.big, self._set_big)
        rows.addLayout(_row(label("一小時超過幾話要先問", "h2"), _wrap(label(
            "設成「直接做」時，加起來太多還是會先問你。刪除檔案、移出書架或書籤超過 5 部，不管怎麼設都會問。", "muted")), self.big_box))
        self.ai_clear_btn = button("清空", self.desk.clear, name="text")
        self.log_rows = section("AI 做過什麼", "最近的在最上面。能復原的會有「復原」，關掉 MangaGet 之後就不能復原了。", self.ai_clear_btn)
        v.addStretch()

        self.ask_box = AskDialog(self)
        self._ai_drawn: list | None = None
        self.desk.asked.connect(lambda _r: self.ask_box.next())
        self.desk.changed.connect(self._ai_changed)
        self._ai_show_apps()
        self._ai_changed()
        return w

    # ---------- 開關與權限 ----------
    def _ai_save(self, **more) -> None:
        self._settings["ai"] = {**self._ai_settings(), **more}
        self._save_settings()
        self._ai_keep()

    def _set_ai(self, on: bool) -> None:
        self._ai_save(on=on)
        self.ai.start() if on else self.ai.stop()

    def _set_level(self, permit: str, how: str) -> None:
        allow = self._ai_settings().get("allow")
        self._ai_save(allow={**(allow if isinstance(allow, dict) else {}), permit: how})

    def _set_big(self, n: int) -> None:
        self._ai_save(big=n)

    def _ai_allow_daily(self) -> None:
        """刪除、換網站、改設定、管理網站不動，要的話自己一個一個開。"""
        before = {p: self.desk.level(p) for p in PERMITS}
        self._ai_put(before | dict.fromkeys(DAILY, "do"), self.desk.big)
        self.toast.say("查看、下載、任務、書架和轉 CBZ，AI 現在都可以直接做", lambda: self._ai_put(before, self.desk.big))

    def _ai_ask_outside(self) -> None:
        """權限在 MangaGet 外面被放寬了：問是不是使用者改的。沒回答之前照比較嚴的來。"""
        if self._ai_held is None:
            return
        now, was = rules(self._settings.get("ai")), self._ai_was
        word = dict(LEVEL_WORDS)
        one = lambda name, old, new: tr("{what}：{old} → {new}", what=tr(name), old=old, new=new)      # noqa: E731
        lines = [one(WHAT[p][0], tr(word[was["allow"][p]]), tr(word[now["allow"][p]])) for p in PERMITS if was["allow"][p] != now["allow"][p]]
        for key, name, show in (("on", "讓 AI 使用 MangaGet", lambda v: tr("開" if v else "關")),
                                ("chat", "直接在 AI 程式裡問我", lambda v: tr("開" if v else "關")),
                                ("big", "一小時超過幾話要先問", lambda v: str(v or tr("不限")))):
            if was[key] != now[key]:
                lines.append(one(name, show(was[key]), show(now[key])))
        box = QMessageBox(QMessageBox.Warning, tr("AI 的權限被改過"), tr(
            "不是在這個視窗改的：\n\n{what}\n\n是你改的嗎？如果不是，可能是哪個能動你檔案的程式或 AI 改的。", what="\n".join(lines)), parent=self)
        back = box.addButton(tr("不是我，改回去"), QMessageBox.RejectRole)
        mine = box.addButton(tr("是我改的"), QMessageBox.AcceptRole)
        box.setDefaultButton(back)
        box.setEscapeButton(back)
        box.setAttribute(Qt.WA_DeleteOnClose)

        def done() -> None:
            if self._ai_held is None:               # 這段時間已經在 AI 頁重新決定過了
                return
            good = now if box.clickedButton() is mine else was
            self._ai_held = None
            self._ai_put(good["allow"], good["big"], on=good["on"], chat=good["chat"])
            self.ai_toggle.setChecked(good["on"])
            self.chat_toggle.setChecked(good["chat"])
            self.ai.start() if good["on"] else self.ai.stop()
        box.finished.connect(done)
        self.outside_box = box, back, mine
        box.open()

    def _ai_put(self, allow: dict, big: int, **more) -> None:
        self._ai_save(allow=allow, big=big, **more)
        for permit, box in self.level_boxes.items():
            box.buttons[[how for how, _w in LEVEL_WORDS].index(allow[permit])].setChecked(True)
        steps = [n for n, _w in STEPS]
        self.big_box.buttons[steps.index(big if big in steps else BIG)].setChecked(True)

    # ---------- 接上 AI 程式 ----------
    def _ai_command(self) -> list[str]:
        return ai_apps.command()

    def _ai_show_apps(self) -> None:
        _empty(self.app_rows)
        command, apps = self._ai_command(), ai_apps.find()
        for app in apps:
            how = ai_apps.state(app, command)
            hint = label({"here": "已接上", "no": "還沒接上", "missing": "這台電腦上沒看到這個程式",
                          "other": "接到別的位置的 MangaGet，按「改接這裡」", "unreadable": "看不懂它的設定檔，沒有動它。可以複製設定自己貼"}[how], "muted")
            set_look(hint, "tone", {"here": "ok", "other": "warn", "unreadable": "warn"}.get(how, ""))
            act = {"no": ("接上", True), "other": ("改接這裡", True), "here": ("拿掉", False)}.get(how)
            btn = button(act[0], lambda a=app, on=act[1]: self._ai_connect(a, on), name="soft" if act[1] else "text") if act else None
            self.app_rows.addLayout(_row(_plain(_named(app.name)), hint, btn))
            self.app_rows.addWidget(_line())
        self.app_rows.addLayout(_row(
            label("會下指令的 AI，例如 Claude Code", "h2"), _wrap(label("把說明貼給它，它就會自己接上。", "muted")),
            button("複製說明", self._ai_copy_guide, name="soft")))
        self.app_rows.addWidget(_line())
        self.app_rows.addLayout(_row(
            label("其他 AI 程式", "h2"), _wrap(label("選那個程式，會給它看得懂的寫法。", "muted")), button("複製設定", self._ai_copy, name="text")))

    def _ai_connect(self, app: ai_apps.App, on: bool) -> None:
        try:
            ai_apps.connect(app, self._ai_command()) if on else ai_apps.disconnect(app)
        except ai_apps.Unreadable as exc:
            self._log(tr("[警告] 沒有改 {name} 的設定: {reason}", name=app.name, reason=exc))
            self.toast.say("{name} 的設定檔改不了，沒有動它。可以複製設定自己貼", name=app.name)
        else:
            if on and not self._ai_on():            # 接上就是要用，不必再找開關
                self.ai_toggle.setChecked(True)
                self._set_ai(True)
            self.toast.say("接上了。把 {name} 完全關掉再打開，就可以問它了" if on else "已經從 {name} 拿掉", name=app.name)
        self._ai_show_apps()

    def _ai_copy(self) -> None:
        self.copy_box = CopyDialog(self, self._ai_command(), self._ai_on())
        self.copy_box.open()

    def _ai_copy_guide(self) -> None:
        QApplication.clipboard().setText(ai_apps.guide(self._ai_command()))
        self.toast.say("複製好了。貼給那個 AI，請它照著做" if self._ai_on() else "複製好了。貼給那個 AI，也記得打開最上面的開關")

    # ---------- 做過什麼 ----------
    def _ai_changed(self) -> None:
        """紀錄有變。這一頁沒打開就先不畫；等你決定的件數標在側欄。"""
        if hasattr(self, "nav"):
            self._set_nav(5, len(self.desk.to_show()))      # PAGE_AI
        if self.ask_box.isVisible():
            self.ask_box.next()                             # 逾時的要收掉
        QTimer.singleShot(0, self._ai_show_log)

    def _ai_show_log(self) -> None:
        rows = self.desk.recent(*SHOWN)
        now = [(id(r), r.get("state"), r.get("times"), r.get("at"), self.desk.can_undo(r), self.desk.can_ask_again(r)) for r in rows] + [language()]
        if now == self._ai_drawn or (self._ai_drawn is not None and hasattr(self, "nav") and self.pages.currentIndex() != 5):
            return
        self._ai_drawn = now
        _empty(self.log_rows)
        self.ai_clear_btn.setVisible(bool(rows))
        if not rows:
            self.log_rows.addLayout(_row(label("還沒有紀錄", "muted")))
        for i, r in enumerate(rows):
            what = ElidedLabel(name="h2")
            what.set_full(words(str(r.get("text", "")), r.get("args") or {}))
            word, tone = STATE_WORDS.get(r.get("state"), ("", ""))
            at = time.strftime("%m-%d %H:%M", time.localtime(r.get("at", 0)))
            state = tr(word) + (f" ×{r['times']}" if r.get("times", 1) > 1 else "")
            state += f" · {way}" if (way := how(r.get("by"), r.get("state"))) else ""
            state += f" · #{r['ref']}" if r.get("ref") and r.get("state") != "seen" else ""       # 跟 mangaget.log 裡的對得起來
            sub = _plain(QLabel(f"{at} · {r.get('who', '')} · {state}"))
            sub.setObjectName("muted")
            set_look(sub, "tone", tone)
            btn = button("復原", lambda row=r: self.desk.undo(row), name="text") if self.desk.can_undo(r) else \
                button("可以再問", lambda row=r: self.desk.ask_again(row), name="text") if self.desk.can_ask_again(r) else None
            names = [str(x) for x in r.get("lines") or []] + ([tr("…還有 {n} 個", n=r["more"])] if r.get("more") else [])
            more = " · ".join(x for x in (tr("、").join(names), str(r.get("error") or "")) if x)
            self.log_rows.addLayout(_row(what, sub, btn, ElidedLabel(more, "muted") if more else None))
            if i < len(rows) - 1:
                self.log_rows.addWidget(_line())


def _named(name: str) -> QLabel:
    w = QLabel(name)                # 程式的名字，兩種語言都一樣
    w.setObjectName("h2")
    return w


def _wrap(w: QLabel) -> QLabel:
    w.setWordWrap(True)
    return w


def _line() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFixedHeight(1)
    return line


def _row(title: QWidget, sub: QWidget | None = None, right: QWidget | None = None, more: QWidget | None = None) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setContentsMargins(0, 10, 0, 10)
    h.setSpacing(12)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(title)
    if sub is not None:
        text.addWidget(sub)
    if more is not None:
        text.addWidget(more)
    h.addLayout(text, 1)
    if right is not None:
        h.addWidget(right, 0, Qt.AlignVCenter)
    return h


def _empty(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if w := item.widget():
            w.hide()
            w.deleteLater()
        elif item.layout():
            _empty(item.layout())
            item.layout().deleteLater()
