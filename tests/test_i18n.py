"""三種語言的介面：有沒有漏翻、切換後對不對。用本機假網站，不開畫面。"""

import ast
import json
import re
import time
import unittest
from string import Formatter
from unittest import mock

from core import i18n, mcp
from core.download_manager import TaskState
from core.hanzi import simplified
from core.i18n import LANGUAGES, tr
from core.lang_cn import SIMPLIFIED
from core.lang_en import ENGLISH
from core.parser_engine import Chapter
from core.proxy import GITHUB
from core.speedtest import Result
from gui.parse_thread import ParseThread
from tests.helper import ROOT, Case, FakeSite, qt_app

CJK = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")
FILES = [p for d in ("core", "engine", "gui", "plugins") for p in sorted((ROOT / d).glob("*.py"))
         if p.name not in ("i18n.py", "lang_en.py", "lang_cn.py", "hanzi.py", "hanzi_data.py", "chapters.py")]
NOT_SHOWN = {
    "{}話",             # 8comic 沒有話名時的備用名稱，會變成資料夾名稱，不能隨語言改變
    "抓圖", "查網址",    # 執行緒名稱，只出現在日誌檔
    "[（(]\\d+P[）)]", "(\\d+) 章未確認齊全",   # 比對用的規則，不是給人看的
    "連續 {n} 話失敗，網站可能忙線或暫時擋下載。過一陣子再按「全部開始」", "網站要求等 {n} 分鐘，先停下來。時間到再按「全部開始」",   # v18 的舊說明，只拿來比對
    "(暂无|暫無|没有|沒有|無|无)?(內容|内容)?(簡介|简介|介紹|介绍|說明|说明)?[。.…]*",      # 比對用的規則
    "^(欢迎观看|歡迎觀看)[^，。：:！!？?\\n]{0,60}([：:，]\\s*|$)",
    "卷", "单话",       # 比對用
    r"^[^，。]{1,80}漫画\s*，\s*", r"總數[：:]\s*0(?!\d)",     # 比對用的規則（GoDa）
    r"共\s*(\d+)\s*个结果",     # 比對用的規則（漫畫1234）
    "點我完成更新 (Finish update).cmd",     # 檔名，兩種語言都寫在裡面
    "Comment[zh_TW]=漫畫下載器", "Comment[zh_CN]=漫画下载器",     # 應用程式選單的檔案，三種語言都寫在裡面
    "名偵探柯南",        # 檢查網站時搜尋的字
    "漫畫",             # 替代封面上的字，畫在圖裡
    r"第?\s*(\d+(?:\.\d+)?)\s*(?:(?:-|~|–|到|至)\s*(\d+(?:\.\d+)?))?\s*[话話回]?",     # 看懂 AI 說的「第60-68話」
    mcp.OFF,            # 告訴 AI 的話，兩種語言的開關名稱都寫在裡面
}


TAIWAN = ("程式", "软体", "硬碟", "磁碟", "网路", "萤幕", "滑鼠", "档", "预设", "讯息", "资讯", "连结", "介面", "支援", "贴上", "视窗", "位址", "埠", "帐",
          "存取", "回传", "执行绪", "伺服器", "使用者", "外挂", "资源回收", "捷径", "重开机", "忙线", "抓", "清单", "站台", "复原", "排程", "拷贝设", "哪边连")


def shown_texts(path):
    """程式裡會給人看的中文（略過說明文字，以及只寫進日誌檔的 log.info(...) 之類）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            skip.add(id(n.value))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and ast.unparse(n.func.value) in ("log", "logger", "self.log") \
                and n.func.attr in ("debug", "info", "warning", "critical", "exception"):
            skip.update(map(id, ast.walk(n)))
        if isinstance(n, ast.JoinedStr):
            skip.update(map(id, n.values))
    for n in ast.walk(tree):
        if id(n) in skip or path.name == "applog.py":
            continue
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and CJK.search(n.value):
            yield n.lineno, n.value
        elif isinstance(n, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
            if CJK.search(text):
                yield n.lineno, text


def fields(text):
    return {f for _, f, _, _ in Formatter().parse(text) if f} if "{" in text else set()


class TableTest(unittest.TestCase):
    def test_every_text_has_english(self):
        missing = [f"{p.name}:{line} {text!r}" for p in FILES for line, text in shown_texts(p)
                   if text not in ENGLISH and text not in NOT_SHOWN]
        self.assertEqual(missing, [], "把這些加進 core/lang_en.py（要用 tr()，不能用 f-string）")

    def test_table_is_tidy(self):
        used = {text for p in FILES for _, text in shown_texts(p)} | {"、", *i18n._ELSEWHERE.values()}
        self.assertEqual(sorted(ENGLISH.keys() - used), [], "程式裡已經沒有用到")
        for zh, en in ENGLISH.items():
            one, many = en if isinstance(en, tuple) else (en, en)
            with self.subTest(zh):
                self.assertFalse(CJK.search(one + many))
                if "{" in zh and "缺少" not in zh:
                    self.assertEqual(fields(many), fields(zh))
                    self.assertLessEqual(fields(zh) - fields(one), {"n"}, "單數可以省略 n，其他不行")

    def test_simplified_is_complete(self):
        self.assertEqual(sorted(ENGLISH.keys() ^ SIMPLIFIED.keys()), [], "英文和簡體兩張表要一樣，少的補進 core/lang_cn.py")
        for zh, cn in SIMPLIFIED.items():
            with self.subTest(zh):
                self.assertEqual(simplified(cn), cn, "混進繁體字了")
                self.assertEqual([w for w in TAIWAN if w in cn], [], "對岸不這樣說")
                self.assertFalse(set("「」『』") & set(cn), "引號用 “ ”")
                if "{" in zh and "缺少" not in zh:
                    self.assertEqual(fields(cn), fields(zh))
                self.assertEqual((cn[:1].isspace(), cn.count("\n")), (zh[:1].isspace(), zh.count("\n")))
                for name in re.findall("「(.+?)」", zh):            # 叫使用者去按的按鈕，要跟畫面上寫的一樣
                    if name in SIMPLIFIED and "{" not in name:
                        self.assertIn(f"“{SIMPLIFIED[name]}”", cn)

    def test_other_systems_do_not_say_windows(self):
        """Linux 上代理看的是環境變數，刪掉的東西在垃圾桶：照 Windows 的說法會找不到。"""
        self.assertEqual(sorted(i18n._ELSEWHERE.keys() - ENGLISH.keys()), [], "原文改了，這裡也要改")
        self.assertEqual(sorted({*i18n._ELSEWHERE.values()} - ENGLISH.keys()), [])
        self.addCleanup(i18n.use, "zh")
        for code, trash in (("zh", "3 部已丟到垃圾桶"), ("cn", "3 部已移到回收站"), ("en", "Moved 3 manga to the trash")):
            i18n.use(code)
            with mock.patch.object(i18n, "WINDOWS", False):
                self.assertEqual(tr("{n} 部已丟到資源回收筒", n=3), trash)
                said = [t for t in (tr(text) for text in ENGLISH) if "Windows" in t]
            self.assertEqual([t for t in said if "hermes" not in t], [], code)
            self.assertIn("Windows", tr("跟著 Windows 的設定"))

    def test_system_language(self):
        from gui.lang import pick
        for tag, code in {"zh-Hant-TW": "zh", "zh-TW": "zh", "zh-HK": "zh", "zh_Hant_MO": "zh", "zh-Hans-CN": "cn", "zh-CN": "cn",
                          "zh-SG": "cn", "zh": "cn", "zh-Hans-HK": "cn", "en-TW": "en", "ja-JP": "en"}.items():
            self.assertEqual(pick(tag), code, tag)

    def test_plural_and_lists(self):
        self.addCleanup(i18n.use, "zh")
        for code, one, two, pages in (("zh", "已選 1 話", "已選 2 話", "甲 第 3、5 張"),
                                      ("cn", "已选 1 话", "已选 2 话", "甲 第 3、5 张"),
                                      ("en", "1 chapter selected", "2 chapters selected", "甲, page 3, 5")):
            i18n.use(code)
            self.assertEqual((tr("已選 {n} 話", n=1), tr("已選 {n} 話", n=2)), (one, two))
            self.assertEqual(tr("{title} 第 {pages} 張", title="甲", pages=[3, 5]), pages)
        self.assertEqual(tr("網站來的 {怪} 字串"), "網站來的 {怪} 字串")


class SwitchTest(Case):
    """站名、書名、話名都用英文，畫面上只要出現中文就是漏翻。"""

    def setUp(self):
        super().setUp()
        self.app = qt_app()
        self.site = FakeSite()
        self.addCleanup(self.site.close)
        self.addCleanup(i18n.use, "zh")
        (self.dir / "sites").mkdir()
        (self.dir / "sites" / "fake.yaml").write_text("name: Fake\nurl_patterns: ['127']\n", encoding="utf-8")
        for name, value in (("core.updates.CHECK_EVERY", 1e9),):
            patch = mock.patch(name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def open(self, language=None):
        from gui.main_window import MainWindow
        if language:
            (self.dir / "settings.json").write_text(json.dumps(
                {"language": language, "auto_check": False, "version_check": False, "site_speed": {"fake": {"rest": 0}}}), encoding="utf-8")
        w = MainWindow(self.dir)
        w.gw.policy.backoff_base = 0.01
        w.show()
        self.app.processEvents()
        return w

    def pump(self, done, seconds=15):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "等太久")
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()

    def fill(self, w):
        """讓每一頁都有東西，各種狀態都出現一次。"""
        from core.parser_engine import ParseResult
        url = self.site.url
        for i in range(4):
            w.bookmarks.add({"title": f"B{i}", "url": f"{url}/m/{i}", "time": "2026-12-01 10:00:00"})
        w.history.add({"title": "H", "url": f"{url}/m/9", "chapters": 3, "path": str(self.dir / "x"), "time": "2026-12-01 10:00:00"})
        w.shelf.add({"title": "H", "url": f"{url}/m/9", "path": str(self.dir / "x"), "time": "2026-12-01 10:00:00"})
        w.shelf.add({"title": "I", "url": "", "path": str(self.dir / "y"), "time": "2026-12-01 10:00:00"})
        old, new = Chapter("Ch1", "/c/1"), Chapter("Ch2", "/c/2")
        for i in (0, 1):
            w.updates.record(f"{url}/m/{i}", [old])
        w.updates.record(f"{url}/m/0", [new, old])
        w.updates.fail(f"{url}/m/2", "HTTP 500")
        w._refresh_lists()
        self.pump(lambda: w.saved.get(self.dir / "x"))      # 話數是背景數的，等它數完再比文字
        w._refresh_lists()
        cfg = w.registry.sites["fake"]
        w._parse_thread = ParseThread(w.gw, w.registry, f"{url}/m/7", w.dl.gate_of)
        w._on_parsed(ParseResult("Title 7", [new, old], {}), cfg)
        w.chapter_grid.item(0).setSelected(True)
        for state in TaskState:
            t = w.dl.add_task(cfg, state.name, [old, new], self.dir / "x", f"{url}/m/8")
            t.state = state
            t.cur_chapter_title, t.cur_done, t.cur_total = "Ch1", 1, 5
        t.say("{n} 章未確認齊全，按「全部開始」可再補", n=1)
        self.app.processEvents()
        w._refresh_tasks()

    def texts(self, w):
        """畫面上所有看得到的字，連提示框、表頭、封面下的小字都算。"""
        from PySide6.QtCore import QCoreApplication, QEvent, Qt
        from PySide6.QtWidgets import QListWidget, QTableWidget, QWidget
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)      # 清掉已換下、等著刪除的元件
        out = [w.windowTitle()]
        for x in w.findChildren(QWidget):
            if x is w.log_box or x.objectName().startswith("qt_"):
                continue
            full = [x.full()] if hasattr(x, "full") else [x.text()] if hasattr(x, "text") else []
            if hasattr(x, "placeholderText"):
                full.append(x.placeholderText())
            if hasattr(x, "_empty"):
                full.append(tr(x._empty))
            if isinstance(x, QListWidget):
                for i in range(x.count()):
                    full += [str(x.item(i).data(r)) for r in (Qt.DisplayRole, Qt.ToolTipRole, Qt.UserRole + 2)]
            if isinstance(x, QTableWidget):
                full += [x.horizontalHeaderItem(c).text() for c in range(x.columnCount())]
                full += [x.item(r, c).text() for r in range(x.rowCount()) for c in range(x.columnCount())]
            out += [*full, x.toolTip(), x.accessibleName()]
        # 「幾點幾分檢查過」：測試剛好跨過整分鐘時會不同，不比
        return sorted(re.sub(r"\d\d-\d\d \d\d:\d\d", "MM-DD hh:mm", t) for t in out if t)

    def test_switching_equals_opening_in_that_language(self):
        seen = {}
        for code in LANGUAGES:
            w = self.open(code)
            self.fill(w)
            seen[code] = self.texts(w)
            w.dl.tasks.clear()
            w.close()
            for name in ("bookmarks", "history", "updates", "tasks"):
                for f in self.dir.glob(f"{name}.json*"):        # .bak 也要刪，不然會被救回來
                    f.unlink()
        self.assertEqual([t for t in seen["en"] if CJK.search(t) and t not in LANGUAGES.values()], [])
        self.assertEqual([t for t in seen["cn"] if simplified(t) != t and t != LANGUAGES["zh"]], [])
        self.assertGreater(len(seen["en"]), 100)

        w = self.open("zh")
        self.fill(w)
        for code in ("en", "cn", "zh", "cn", "en", "zh"):
            w._set_language(code)
            self.app.processEvents()
            self.assertEqual(self.texts(w), seen[code], f"切到 {code} 後和直接用 {code} 開啟不一樣")
        self.assertEqual(w.title_label.text(), "Title 7", "讀到一半的漫畫要留著")
        self.assertEqual([i.text() for i in w.chapter_grid.selectedItems()], ["Ch2"], "選好的話要留著")
        w.dl.tasks.clear()
        w.close()

    def test_switch_while_downloading_and_log_in_english(self):
        """下載途中切換：下載不中斷，之後的日誌與結果都是英文。各種失敗訊息也一起跑過。"""
        self.site.rules = {(1, 1): "hang", (2, 2): 404, (3, 1): ("cut", 1), (4, 1): 500, (4, 2): 500}
        w = self.open("zh")
        t = w.dl.add_task(w.registry.sites["fake"], "T", [Chapter(f"Ch{n}", f"{self.site.url}/c/{n}") for n in (1, 2, 3, 4)],
                          self.dir / "out", f"{self.site.url}/m/1")
        w.dl.start_task(t)
        self.pump(lambda: (1, 1) in self.site.hits)
        w._set_language("en")
        self.app.processEvents()
        w.log_box.clear()
        self.site.rules.pop((1, 1))
        self.site.release.set()
        self.pump(lambda: t.state not in (TaskState.QUEUED, TaskState.RUNNING), 30)
        self.pump(lambda: "not confirmed complete" in w.log_box.toPlainText())
        # 切換那一刻正在抓的 Ch1 第 1 張，名稱在切換前就組好了，不算
        lines = [x for x in w.log_box.toPlainText().splitlines() if not x.startswith("Ch1 第1張")]
        self.assertEqual([x for x in lines if CJK.search(x)], [])
        self.assertIn("Retrying in", "\n".join(lines))
        self.assertEqual((t.state, t.done_chapters), (TaskState.PARTIAL, 4))
        self.assertEqual(w._cards[t.task_id].detail.full(), "1 chapter isn't confirmed complete. Click Start all to try again.")
        w.close()

        w = self.open()                         # 重開：語言記住了，任務說明也能再換回中文
        self.assertEqual(i18n.language(), "en")
        self.assertIn("1 chapter isn't", w.dl.tasks[0].text())
        w._set_language("zh")
        self.assertIn("1 章未確認齊全", w._cards[w.dl.tasks[0].task_id].detail.full())
        w.close()

    def test_every_page_fits_the_smallest_window(self):
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtWidgets import QLabel, QScrollArea

        from gui.main_window import PAGE_SITES
        if not QFontDatabase.families():
            self.skipTest("沒有字型，量出來的寬度不準（Windows 的 offscreen 模式就是這樣）。"
                          "想在 Windows 上量，先設 QT_QPA_PLATFORM=windows")
        (self.dir / "sites" / "wide.yaml").write_text(       # 能同時查網址的站，設定頁多一個數字，最寬
            "name: A site with quite a long name\nurl_patterns: ['x']\nimage_plugin: dm5\n", encoding="utf-8")
        for code in LANGUAGES:
            w = self.open(code)
            self.fill(w)
            w.resize(w.minimumSize())
            for page in range(w.pages.count()):
                with self.subTest(language=code, page=page):
                    w._go(page)
                    self.app.processEvents()
                    self.assertLessEqual(w.pages.widget(page).minimumSizeHint().width(), w.pages.width())
                    for area in w.pages.widget(page).findChildren(QScrollArea):
                        self.assertEqual(area.horizontalScrollBar().maximum(), 0, "右邊被切掉了")
            p = w.proxies.put("A proxy with quite a long name", "socks5", "a.very.long.host.name.example.com", 65535, "me", "x")
            w._pick_proxy("", [p.id])
            w._tested = {"none": Result(0.12, 5), p.id: Result(0.12, 4)}
            w._took = {k: {"none": 0.1, p.id: None} for k in ("fake", "wide")}
            w._go(PAGE_SITES)
            for key in ("", "wide", GITHUB, "代理"):
                with self.subTest(language=code, site=key):
                    w._show_tab("proxies" if key == "代理" else "sites")
                    if key != "代理":
                        w._show_site(key)
                    for _ in range(4):
                        self.app.processEvents()
                    area = w.site_scroll if key != "代理" else w.proxy_scroll
                    self.assertEqual(area.horizontalScrollBar().maximum(), 0, "右邊被切掉了")
                    for x in area.widget().findChildren(QLabel):
                        if x.isVisible() and x.wordWrap():
                            self.assertGreaterEqual(x.height(), x.heightForWidth(x.width()), f"字被切掉了：{x.text()}")
            w.dl.tasks.clear()
            w.close()

    def test_simplified_windows(self):
        from PySide6.QtWidgets import QMessageBox
        with mock.patch("gui.lang.system_language", return_value="cn"):
            (self.dir / "bookmarks.json").write_text("[]", encoding="utf-8")
            w = self.open()
            self.assertEqual((i18n.language(), w.nav.button(0).text().strip()), ("cn", "书架"), "從舊版升級，簡體的 Windows 也換成簡體")
            self.assertIn("YaHei", self.app.styleSheet())
            box = QMessageBox(QMessageBox.Question, "", "", QMessageBox.Yes | QMessageBox.Cancel, w)
            self.assertEqual(box.button(QMessageBox.Cancel).text(), "取消")
            w._set_notify(True)
            self.assertEqual(json.loads((self.dir / "settings.json").read_text("utf-8"))["language"], "cn", "指令版也要知道")
            w._set_language("zh")
            self.assertIn("JhengHei", self.app.styleSheet())
            w.close()

    def test_first_language(self):
        with mock.patch("gui.lang.system_language", return_value="en"):
            w = self.open()
            self.assertEqual(i18n.language(), "en", "全新安裝跟著系統")
            w.close()
            (self.dir / "bookmarks.json").write_text("[]", encoding="utf-8")
            w = self.open()
            self.assertEqual(i18n.language(), "zh", "舊版升級維持中文")
            w.close()
            for bad in ("xx", 5, ["en"]):
                (self.dir / "settings.json").write_text(json.dumps({"language": bad}), encoding="utf-8")
                self.open().close()
                self.assertEqual(i18n.language(), "zh")

    def test_v16_task_message_is_translated(self):
        (self.dir / "tasks.json").write_text(json.dumps([{
            "site": "fake", "title": "T", "path": "x", "chapters": [["Ch1", "u"]], "state": "PARTIAL",
            "message": "2 章未確認齊全，按「全部開始」可再補"}]), encoding="utf-8")
        w = self.open("en")
        self.assertEqual(w.dl.tasks[0].text(), "2 chapters aren't confirmed complete. Click Start all to try again.")
        w.close()

    def test_v18_task_message_is_translated(self):
        (self.dir / "tasks.json").write_text(json.dumps([{
            "site": "fake", "title": "T", "path": "x", "chapters": [["Ch1", "u"]], "state": "PARTIAL", "args": {"n": 3},
            "message": "連續 {n} 話失敗，網站可能忙線或暫時擋下載。過一陣子再按「全部開始」"}]), encoding="utf-8")
        w = self.open("en")
        self.assertIn("3 chapters in a row failed", w.dl.tasks[0].text())
        w.close()

    def test_dialogs(self):
        """站台編輯視窗與 Qt 自己的按鈕。"""
        from PySide6.QtWidgets import QDialogButtonBox

        from gui.site_editor import SiteEditor
        w = self.open("en")
        for cfg in (None, w.registry.sites["fake"]):
            d = SiteEditor(cfg, w)
            self.assertEqual([t for t in self.texts_of(d) if CJK.search(t)], [])
        w._set_language("zh")
        d = SiteEditor(None, w)
        self.assertEqual(d.findChild(QDialogButtonBox).button(QDialogButtonBox.Cancel).text(), "取消")
        w._set_language("en")
        d = SiteEditor(None, w)
        self.assertIn("Cancel", d.findChild(QDialogButtonBox).button(QDialogButtonBox.Cancel).text())
        w.close()

    @staticmethod
    def texts_of(d):
        from PySide6.QtWidgets import QWidget
        out = [d.windowTitle()]
        for x in d.findChildren(QWidget):
            out += [getattr(x, a)() for a in ("text", "placeholderText", "toolTip") if hasattr(x, a)]
        return out


if __name__ == "__main__":
    unittest.main()
