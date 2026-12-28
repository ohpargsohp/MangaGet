"""用名稱搜尋：簡繁轉換、兩種寫法都問、排序、兩個網站的搜尋頁、畫面（v21）。"""

import hashlib
import os
import textwrap
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import main
from core import parser_engine
from core.hanzi import fold, simplified, spellings, traditional
from core.http_gateway import HttpGateway, HttpPolicy, SiteGate
from core.parser_engine import SearchHit
from core.search import NOT_ALIKE, alikeness, ask_site
from core.site_registry import SiteConfig
from gui.search_page import looks_like_url
from plugins import dm5, eightcomic
from tests.helper import Case, FakeSite, qt_app


class HanziTest(unittest.TestCase):
    PAIRS = (("龍珠超", "龙珠超"), ("鬼滅之刃", "鬼灭之刃"), ("鬥破蒼穹", "斗破苍穹"), ("鍊金術師", "炼金术师"),
             ("後宮", "后宫"), ("劍聖", "剑圣"), ("范馬刃牙", "范马刃牙"), ("乾物妹", "干物妹"),
             ("在地下城尋求邂逅", "在地下城寻求邂逅"), ("這個台灣", "这个台湾"))

    def test_either_script_asks_the_same_things(self):
        for trad, simp in self.PAIRS:
            with self.subTest(trad):
                self.assertEqual(spellings(trad), spellings(simp))
                self.assertIn(simp, spellings(trad))
                self.assertIn(trad, spellings(simp))
                self.assertEqual(fold(trad), fold(simp))
                self.assertLessEqual(len(spellings(trad)), 3)

    def test_odd_traditional_choice_still_matches(self):
        """「迴戰」是書名特有的寫法，換不回來；但兩種打法問的一樣，比對時也算同一部。"""
        self.assertEqual(spellings("咒術迴戰"), spellings("咒术回战"))
        self.assertEqual(fold("咒術迴戰"), fold("咒術回戰"))

    def test_same_in_both_scripts_is_asked_once(self):
        for text in ("刃牙", "one piece", "ドラゴン", "123"):
            self.assertEqual(spellings(text), [text])

    def test_words_that_break_letter_by_letter(self):
        self.assertEqual([traditional(t) for t in ("头发", "发现", "皇后", "以后", "面包")], ["頭髮", "發現", "皇后", "以後", "麵包"])
        self.assertEqual([simplified(t) for t in ("乾坤", "乾燥", "頭髮", "發現")], ["乾坤", "干燥", "头发", "发现"])

    def test_variants_in_titles(self):
        self.assertEqual(set(spellings("煉金術師")), set(spellings("鍊金術師")))
        self.assertEqual(fold("裡、裏、臺、台"), "里里台台")

    def test_fold_ignores_width_case_and_marks(self):
        self.assertEqual(fold("ＯＮＥ　Piece!"), fold("one-piece"))
        self.assertEqual(fold("鬼滅之刃 Ⅱ"), fold("鬼灭之刃II"))


class AlikeTest(unittest.TestCase):
    def level(self, text, title, sure=False):
        return alikeness(text, SearchHit(title, "u", sure=sure))

    def test_order(self):
        titles = ("龙珠超", "龍珠超次元亂戰", "七龍珠超", "龙珠新希望")
        levels = [self.level("龍珠超", t) for t in titles]
        self.assertEqual(levels[:3], [0, 1, 2])
        self.assertGreater(levels[3], 2)

    def test_padding_is_not_alike_but_alias_is(self):
        self.assertEqual(self.level("斗破苍穹", "漫步苍穹的人"), NOT_ALIKE)
        self.assertLess(self.level("灌籃高手", "男兒當入樽", sure=True), NOT_ALIKE)

    def test_typo_and_two_words(self):
        self.assertLess(self.level("鬼滅之刀", "鬼灭之刃"), NOT_ALIKE)
        self.assertLess(self.level("異世界 劍聖", "剑圣想在异世界悠闲生活"), NOT_ALIKE)


class PageTest(unittest.TestCase):
    """照著 2026-12 的真實網頁結構寫的假資料。"""

    def test_dm5(self):
        hits = dm5.parse_search("""
            <div class="banner_detail_form"><div class="cover"><img src="https://img/a.jpg"></div>
              <p class="title"><a href="/manhua-aaa/" title="甲">甲</a><span class="right">8.0分</span></p></div>
            <ul class="mh-list col7"><li><div class="mh-item"><p class="mh-cover" style="background-image: url(https://img/b.jpg)"></p>
              <h2 class="title"><a href="/manhua-bbb/" title="乙">乙</a></h2>
              <p class="chapter"><span>最新</span><a href="/m1/">第7话 </a></p></div></li></ul>""")
        self.assertEqual([(h.title, h.url, h.cover) for h in hits], [
            ("甲", "https://www.dm5.com/manhua-aaa/", "https://img/a.jpg"),
            ("乙", "https://www.dm5.com/manhua-bbb/", "https://img/b.jpg")])
        self.assertIn("第7话", hits[1].info)
        self.assertFalse(hits[0].sure)
        self.assertEqual(dm5.parse_search('<ul class="mh-list"></ul>'), [])
        with self.assertRaises(OSError):
            dm5.parse_search("<html>改版了</html>")

    def test_8comic(self):
        hits = eightcomic.parse_search("""<main class="comic-search-results"><div class="cu-grid">
            <a class="cu-card" href="/html/123.html"><span class="cu-cover"><img src="/images/placeholder.jpg" data-cc-src="/pics/0/123.jpg">
              <span class="cu-range">104集</span><span class="cu-end">完</span></span>
              <span class="cu-info"><span class="cu-title"><font color=red>甲</font> 超</span></span></a></div></main>""")
        self.assertEqual([(h.title, h.url, h.cover, h.info, h.sure) for h in hits], [
            ("甲 超", "https://www.8comic.com/html/123.html", "https://www.8comic.com/pics/0/123.jpg", "104集 完", True)])
        self.assertEqual(eightcomic.parse_search('<main class="comic-search-results"></main>'), [])
        with self.assertRaises(OSError):
            eightcomic.parse_search("<html>改版了</html>")


class UpgradeTest(Case):
    def test_plugins_changed_by_line_endings_are_still_replaced(self):
        """公開的 v20 外掛是 CRLF；認不出來的話，升級後會一直用舊外掛，不能搜尋。"""
        old = b"line1\nline2\n"
        with mock.patch.dict(main._OLD_BUILTIN, {"dm5.py": {hashlib.sha256(old).hexdigest()}}):
            for body, known in ((old, True), (old.replace(b"\n", b"\r\n"), True), (old + b"# mine\n", False)):
                (self.dir / "dm5.py").write_bytes(body)
                self.assertEqual(main._fingerprint(self.dir / "dm5.py") in main._OLD_BUILTIN["dm5.py"], known)


PLUGIN = """
import json
from urllib.parse import quote
from core.parser_engine import SearchHit
def search(gw, cfg, text):
    r = gw.get(f"{cfg.base_url}/s/{quote(text)}", referer=cfg.base_url)
    if r.status_code != 200:
        raise OSError(f"HTTP {r.status_code}")
    return [SearchHit(t, f"{cfg.base_url}/m/{n}", f"{cfg.base_url}/i/{n}/1.jpg", sure=cfg.key == "sure") for n, t in json.loads(r.text)]
def list_chapters(gw, cfg, url):
    from core import parser_engine
    from dataclasses import replace
    return parser_engine.parse_chapter_list(gw, replace(cfg, image_plugin=""), url)
"""


class SearchCase(Case):
    def setUp(self):
        super().setUp()
        self.app = qt_app()
        self.site = FakeSite()
        self.addCleanup(self.site.close)
        (self.dir / "plugins").mkdir()
        (self.dir / "plugins" / "fakeplug.py").write_text(textwrap.dedent(PLUGIN), encoding="utf-8")
        before = parser_engine._plugin_dir
        parser_engine.set_plugin_dir(self.dir / "plugins")
        self.addCleanup(parser_engine.set_plugin_dir, before)


class AskTest(SearchCase):
    def ask(self, text, gate=None):
        cfg = SiteConfig.from_dict("fake", {"name": "f", "image_plugin": "fakeplug", "base_url": self.site.url})
        gw = HttpGateway(HttpPolicy(backoff_base=0.01, max_retry=2), gate=gate)
        self.addCleanup(gw.close)
        return [h.title for h in ask_site(gw, cfg, text)]

    def test_both_spellings_are_asked_and_merged(self):
        self.site.search = {"头发": [(1, "甲"), (2, "乙")], "頭髮": [(2, "乙"), (3, "丙")]}
        for text in ("頭髮", "头发"):
            self.site.searched.clear()
            self.assertEqual(self.ask(text), ["甲", "乙", "丙"])
            self.assertEqual(self.site.searched, ["头发", "頭髮"])

    def test_one_failing_spelling_does_not_spoil_the_other(self):
        self.site.search = {"头发": 500, "頭髮": [(3, "丙")]}
        self.assertEqual(self.ask("頭髮"), ["丙"])
        self.site.search = {"头发": 403, "頭髮": 403}
        with self.assertRaises(OSError):
            self.ask("頭髮")

    def test_busy_site_is_not_asked_a_second_way(self):
        self.site.search = {"头发": 503, "頭髮": [(3, "丙")]}
        with self.assertRaises(OSError):
            self.ask("頭髮", SiteGate(lambda _k: 4))
        self.assertNotIn("頭髮", self.site.searched)


class PluginTest(Case):
    """外掛每一話都要用好幾次：沒改過就用同一份，使用者改了不用重開程式。"""

    def setUp(self):
        super().setUp()
        before = parser_engine._plugin_dir
        parser_engine.set_plugin_dir(self.dir)
        self.addCleanup(parser_engine.set_plugin_dir, before)
        self.file = self.dir / "mine.py"

    def test_same_file_is_loaded_once(self):
        self.file.write_text("V = 1", encoding="utf-8")
        first = parser_engine._load_plugin("mine")
        with ThreadPoolExecutor(8) as pool:
            self.assertTrue(all(m is first for m in pool.map(parser_engine._load_plugin, ["mine"] * 40)))

    def test_changed_file_is_loaded_again(self):
        for n in (1, 2, 30):
            self.file.write_text(f"V = {n}", encoding="utf-8")
            os.utime(self.file, ns=(n * 10**9, n * 10**9))
            self.assertEqual(parser_engine._load_plugin("mine").V, n)
        old = self.file.stat()
        self.file.write_text("V = 31", encoding="utf-8")
        os.utime(self.file, ns=(old.st_atime_ns, old.st_mtime_ns + 10**9))      # 大小一樣，也看得出改過
        self.assertEqual(parser_engine._load_plugin("mine").V, 31)

    def test_broken_file_can_be_fixed(self):
        self.file.write_text("V = ", encoding="utf-8")
        for _ in range(2):
            with self.assertRaises(SyntaxError):
                parser_engine._load_plugin("mine")
        self.file.write_text("V = 5", encoding="utf-8")
        self.assertEqual(parser_engine._load_plugin("mine").V, 5)

    def test_deleted_file_falls_back_to_the_built_in_one(self):
        (self.dir / "dm5.py").write_text("V = 1", encoding="utf-8")
        self.assertEqual(parser_engine._load_plugin("dm5").V, 1)
        (self.dir / "dm5.py").unlink()
        self.assertIs(parser_engine._load_plugin("dm5"), dm5)


class WindowSearchTest(SearchCase):
    def setUp(self):
        super().setUp()
        (self.dir / "settings.json").write_text('{"language": "zh"}', encoding="utf-8")
        (self.dir / "sites").mkdir()
        for key, name in (("fake", "假站 A"), ("sure", "假站 B")):
            (self.dir / "sites" / f"{key}.yaml").write_text(
                f"name: {name}\nurl_patterns: ['127.0.0.1:{self.site.server.server_port}']\nlist_item: a\n"
                f"title_selector: h1\nimage_plugin: fakeplug\nbase_url: {self.site.url}\n", encoding="utf-8")
        from gui.main_window import MainWindow
        self.w = w = MainWindow(self.dir)
        w.searcher.policy.backoff_base = 0.01
        w.show()
        self.addCleanup(w.close)

    def pump(self, done, seconds=15):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, "等太久")
            self.app.processEvents()
            time.sleep(0.005)
        self.app.processEvents()

    def search(self, text):
        self.w.url_input.setText(text)
        self.w.url_input.returnPressed.emit()
        self.pump(lambda: not self.w.searcher.waiting)

    def shown(self):
        wall = self.w.result_wall
        return [wall.item(i).text() for i in range(wall.count())]

    def badge(self, i):
        from gui.shelf import NEW_ROLE
        return self.w.result_wall.item(i).data(NEW_ROLE)

    def test_search_open_and_come_back(self):
        self.site.search = {"龙珠超": [(5, "不相干的書"), (1, "龙珠超"), (2, "龍珠超 外傳")]}
        self.site.comics = {1: 3}
        w = self.w
        w.registry.set_enabled("sure", False)
        w.shelf.add({"title": "龍珠超", "url": "https://other.example/x", "time": "2026-12-01"})
        w.shelf.add({"title": "別的名稱", "url": f"{self.site.url}/m/2", "time": "2026-12-01"})
        w.url_input.setText("龍珠超")
        self.assertEqual(w.parse_btn.text(), "搜尋")
        self.search("龍珠超")
        self.assertEqual(self.shown(), ["龙珠超", "龍珠超 外傳"], "打繁體也找得到簡體，不像的先收起來")
        self.assertEqual([self.badge(0), self.badge(1)], ["書架有同名", "已在書架"])
        self.assertIn("2 部", w.search_hint.full())
        self.assertIn("1 部", w.more_btn.text())
        w.more_btn.click()
        self.assertEqual(self.shown()[-1], "不相干的書")

        w.result_wall.open_comic.emit(w.result_wall.item(0).data(256))
        self.pump(lambda: w._current_url.endswith("/m/1") and w.parse_btn.isEnabled())
        self.assertEqual(w.chapter_grid.count(), 3)
        w._close_comic()
        self.assertEqual(w.start_stack.currentIndex(), 1, "關掉漫畫要回到搜尋結果，不是從頭再搜")
        self.assertEqual(w.url_input.text(), "龍珠超")
        w.url_input.clear()
        self.assertEqual(w.start_stack.currentIndex(), 0)

    def test_order_does_not_follow_a_site_that_shuffles(self):
        rows = [(1, "刃牙外傳很長的名稱"), (2, "刃牙道"), (3, "范馬刃牙"), (4, "刃牙"), (5, "刃牙II"), (6, "完全無關")]
        self.w.registry.set_enabled("sure", False)
        seen = []
        for shuffled in (rows, rows[::-1], rows[3:] + rows[:3]):
            self.site.search = {"刃牙": shuffled}
            self.search("刃牙")
            seen.append(self.shown())
        self.assertEqual(seen[0], ["刃牙", "刃牙道", "刃牙II", "刃牙外傳很長的名稱", "范馬刃牙"])
        self.assertEqual(seen[1:], [seen[0]] * 2)

    def test_covers_come_from_the_search_page_only(self):
        self.site.search = {"刃牙": [(n, f"刃牙{n}") for n in range(1, 41)]}
        self.w.registry.set_enabled("sure", False)
        self.search("刃牙")
        end = time.monotonic() + 1.0
        self.pump(lambda: time.monotonic() > end)
        self.assertEqual(self.site.listed, [], "不該為了封面去讀每一部的主頁")
        asked = {h[0] for h in self.site.hits}
        self.assertTrue(asked)
        self.assertLess(len(asked), 40, "看不到的先不抓")

    def test_one_site_down_the_other_still_shows(self):
        w = self.w
        w.dl.gate_of("fake").hold(60, told=True)
        self.site.search = {"刃牙": [(1, "刃牙")]}
        self.search("刃牙")
        self.assertEqual(self.shown(), ["刃牙"])
        self.assertIn("A 這次搜不到", w.search_hint.full())
        self.assertRegex(w.search_hint.full(), r"約 (59|60) 秒")
        self.assertEqual(self.site.searched, ["刃牙"], "正要求暫停的網站不能去問")

    def test_nothing_found_and_no_site(self):
        w = self.w
        self.search("沒有這本")
        self.assertIn("沒有找到", w.result_wall._empty)
        for key in ("fake", "sure"):
            w.registry.set_enabled(key, False)
        self.search("刃牙")
        self.assertIn("沒有開啟", w.result_wall._empty)
        self.search("！？")
        self.assertEqual(w.searcher.text, "刃牙", "只有標點就不搜")

    def test_new_search_replaces_the_old_one(self):
        self.site.search = {"甲": [(1, "甲")], "乙": [(2, "乙")]}
        w = self.w
        w._search("甲")
        w._search("乙")
        self.pump(lambda: not w.searcher.waiting)
        end = time.monotonic() + 0.3
        self.pump(lambda: time.monotonic() > end)
        self.assertEqual(set(self.shown()), {"乙"})

    def test_url_still_parses(self):
        self.site.comics = {1: 2}
        w = self.w
        w.url_input.setText(f"{self.site.url}/m/1")
        self.assertEqual(w.parse_btn.text(), "解析")
        w._on_parse()
        self.pump(lambda: w._current_url and w.parse_btn.isEnabled())
        self.assertEqual((w.download_stack.currentIndex(), self.site.searched), (1, []))
        for url in ("https://www.dm5.com/manhua-x/", "www.8comic.com/html/1.html", "dm5.com/manhua-x"):
            self.assertTrue(looks_like_url(url))
        for name in ("Dr.STONE", "Re:從零開始", "24/7", "刃牙", "B.A.T"):
            self.assertFalse(looks_like_url(name), name)


if __name__ == "__main__":
    unittest.main()
