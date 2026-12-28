"""DM5 外掛：用本機假的 DM5，數每種情況送出幾次請求。"""

import re
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from tests.helper import Case, FakeSite, picture, qt_app
from core import chapter_store as cs
from core.download_manager import DownloadManager, SiteSpeed, TaskState
from core.http_gateway import HttpGateway, HttpPolicy, SiteSays
from core.parser_engine import Chapter, has_age_gate
from core.site_registry import SiteConfig
from plugins import dm5


def packed(script: str) -> bytes:
    """最簡單的 Dean-Edwards 包法：字典是空的，內容原樣。"""
    body = script.replace("\\", "\\\\").replace("'", "\\'")
    return f"eval(function(p,a,c,k,e,d){{return p}}('{body}',62,0,''.split('|'),0,{{}}))".encode()


class FakeDm5(FakeSite):
    """
    /mob/<話> 手機版，/m<話>/ 一般版，/m<話>/chapterfun.ashx 查網址，/img/9/<話>/<頁>_7.jpg 圖片。
    mobile：手機版給幾張（None = 照實給，0 = 沒開放）；direct：一般版直接附圖。
    """

    def __init__(self, pages: int = 26):
        super().__init__(pages)
        self.mobile = None
        self.direct = False
        self.gate = False           # 這部要先確認滿 18 歲：警告在一般版的網頁上，內容其實照樣都在
        self.told: list[bool] = []  # 每次請求有沒有說滿 18 歲
        self.shift = 0              # 檔名編號比頁碼多多少（網站把一話拆成上下時的下半）
        self.asked: list[str] = []

    def count(self, kind: str) -> int:
        return self.asked.count(kind)

    def _answer(self, h) -> None:
        path = urlsplit(h.path).path
        kind = next(k for k, rx in (("mobile", r"/mob/"), ("fun", r"chapterfun"), ("page", r"/m\d+/$"), ("image", r"/img/"))
                    if re.search(rx, path))
        with self._lock:
            self.asked.append(kind)
            self.told.append("isAdult=1" in (h.headers.get("Cookie") or ""))
            self.requests += 1
        if kind == "image":
            return self._send(h, 200, picture(int(re.search(r"/(\d+)_", path)[1])))
        cid = re.search(r"/(?:mob/|m)(\d+)", path)[1]

        def names(a, b):
            return [f"/{p + self.shift}_7.jpg" for p in range(a, min(b, self.pages) + 1)]
        base = f"{self.url}/img/9/{cid}"
        if kind == "mobile":
            n = self.pages if self.mobile is None else self.mobile
            if not n:
                return self._send(h, 200, b"<html>app only</html>")
            urls = ",".join(f"'{base}{x}?cid={cid}'" for x in names(1, n))
            return self._send(h, 200, b"<script>var a=1;</script><script>" + packed(f"var newImgs=[{urls}];") + b"</script>")
        if kind == "fun":
            p = int(parse_qs(urlsplit(h.path).query)["page"][0])
            values = ",".join(f'"{x}"' for x in names(p, p + 1))
            return self._send(h, 200, packed(f'var cid={cid};var key="k";var pix="{base}";var pvalue=[{values}];'))
        imgs = "".join(f'<img class="load-src" data-src="{base}{x}?a=1&amp;b=2">' for x in names(1, self.pages))
        warn = '<div class="warning-bar"><a href="#" id="checkAdult">18</a></div>' if self.gate and not self.told[-1] else ""
        self._send(h, 200, (f'{warn}<script>var DM5_CID={cid};var DM5_MID=9;var DM5_IMAGE_COUNT={self.pages};'
                            f'var DM5_VIEWSIGN="s";var DM5_VIEWSIGN_DT="2026-01-01 00:00:00";</script>'
                            f'<div id="barChapter">{imgs if self.direct else ""}</div>').encode())


class Dm5Test(Case):
    def setUp(self):
        super().setUp()
        qt_app()
        self.site = FakeDm5()
        self.addCleanup(self.site.close)
        patch = mock.patch.object(dm5, "MOBILE", self.site.url + "/mob/{cid}")
        patch.start()
        self.addCleanup(patch.stop)
        self.logs: list[str] = []
        self.dl = DownloadManager(HttpGateway(HttpPolicy(backoff_base=0.01), logger=self.logs.append))
        self.dl.default_speed = SiteSpeed(images=8, lookups=6, rest=0)
        self.cfg = SiteConfig.from_dict("dm5", {"name": "DM5", "url_patterns": ["127"], "image_plugin": "dm5"})

    def download(self, *chapters):
        self.site.asked.clear()
        t = self.dl.add_task(self.cfg, "測試", [Chapter(f"{n}話", f"{self.site.url}/m{n}/") for n in chapters], self.dir)
        self.dl.start_task(t)
        self.assertTrue(self.dl.pool.waitForDone(30000))
        return t.state

    def asked(self):
        return tuple(self.site.count(k) for k in ("mobile", "page", "fun", "image"))

    def test_mobile_is_one_request_per_chapter(self):
        self.assertEqual(self.download(1, 2, 3), TaskState.DONE)
        self.assertEqual(self.asked(), (3, 1, 0, 78), "只有第一話多讀一次一般版來核對張數")
        self.assertEqual(cs.read_marker(self.dir / "2話")["images"], 26)

    def test_falls_back_when_mobile_has_nothing(self):
        self.site.mobile = 0
        self.assertEqual(self.download(1, 2, 3, 4), TaskState.DONE)
        self.assertEqual(self.asked(), (2, 4, 52, 104), "手機版試兩話沒有就不再試")

    def test_mobile_preview_is_not_taken_for_whole_chapter(self):
        """手機版只給前 5 張：不能當成整話。"""
        self.site.mobile = 5
        self.assertEqual(self.download(1, 2), TaskState.DONE)
        self.assertEqual([cs.read_marker(self.dir / f"{n}話")["images"] for n in (1, 2)], [26, 26])
        self.assertEqual(self.site.count("mobile"), 1, "對不起來就整個任務都不用手機版")

    def test_mobile_suddenly_short_is_checked(self):
        """第一話正常、第二話手機版突然只給 5 張。"""
        real = self.site._answer

        def answer(h):
            self.site.mobile = 5 if "/mob/2" in h.path else None
            real(h)
        self.site._answer = answer
        self.assertEqual(self.download(1, 2), TaskState.DONE)
        self.assertEqual(cs.read_marker(self.dir / "2話")["images"], 26)

    def test_really_short_chapter_is_fine(self):
        self.assertEqual(self.download(1), TaskState.DONE)
        self.site.pages = 3
        self.assertEqual(self.download(2), TaskState.DONE)
        self.assertEqual(len(list((self.dir / "2話").glob("*.jpg"))), 3)

    def test_images_on_the_regular_page_are_used(self):
        self.site.mobile, self.site.direct = 0, True
        self.assertEqual(self.download(1), TaskState.DONE)
        self.assertEqual(self.asked(), (1, 1, 0, 26))

    def test_one_missing_page(self):
        for mobile, want in ((None, (1, 1, 0, 1)), (0, (1, 1, 1, 1))):
            with self.subTest(mobile=mobile):
                self.site.mobile = None
                self.download(1)
                folder = self.dir / "1話"
                (folder / cs.MARKER).unlink()
                (folder / "017.jpg").unlink()
                self.site.mobile = mobile
                self.assertEqual(self.download(1), TaskState.DONE)
                self.assertEqual(self.asked(), want)

    def test_scattered_missing_pages(self):
        self.download(1)
        folder = self.dir / "1話"
        (folder / cs.MARKER).unlink()
        for p in (3, 4, 9, 26):
            (folder / f"{p:03d}.jpg").unlink()
        self.site.mobile = 0
        self.assertEqual(self.download(1), TaskState.DONE)
        self.assertEqual(self.asked(), (1, 1, 3, 4), "3、4 相鄰，一次就問到")

    def test_second_half_of_a_split_chapter(self):
        """實際遇過：灵能百分百 第95-1话 的檔名從 15 開始。清單是完整的，但每話都核對一次張數。"""
        self.site.shift = 14
        self.assertEqual(self.download(1, 2), TaskState.DONE)
        self.assertEqual(self.asked(), (2, 2, 0, 52))
        self.assertEqual(sorted(p.name for p in (self.dir / "2話").glob("*.jpg"))[0], "001.jpg")
        folder = self.dir / "2話"
        (folder / cs.MARKER).unlink()
        (folder / "007.jpg").unlink()
        self.site.mobile = 0
        self.assertEqual(self.download(2), TaskState.DONE)
        self.assertEqual(self.asked(), (1, 1, 1, 1))

    def test_age_is_confirmed_only_when_the_user_turned_it_on(self):
        """「自動確認年齡」沒打開：不說滿 18 歲，看到警告就整個任務停下來說原因，後面的話不再試。打開之後照常。"""
        self.assertEqual((self.download(1), any(self.site.told)), (TaskState.DONE, False), "沒有警告的漫畫照常抓")
        self.site.gate = True
        for mobile in (None, 0):
            self.site.mobile = mobile
            self.assertEqual(self.download(2, 3, 4), TaskState.PARTIAL)
            t = self.dl.tasks[-1]
            self.assertIn("滿 18 歲", t.text())
            self.assertEqual((list(t.why), self.site.count("image"), any(self.site.told)), (["2話"], 0, False))
            self.assertEqual(len(self.site.asked), 2, "手機版一次、一般版一次，就知道了")
        self.assertEqual(self.dl.gate_of("dm5").streak, 0, "網站好好的，不能算它有狀況")
        self.assertFalse((self.dir / "2話").exists() and any((self.dir / "2話").iterdir()))
        self.cfg._adult, self.site.mobile = True, None
        self.site.told.clear()
        self.assertEqual((self.download(2, 3), self.site.told[0]), (TaskState.DONE, True))
        self.assertTrue(has_age_gate(self.cfg))

    def test_regular_page_answers(self):
        """老方法（chapterfun）的幾種回應：現在的格式、以前的格式、什麼都沒有。"""
        new = 'var cid=7;var key="k";var pix="https://i/9/7";var pvalue=["/1_a.jpg","/2_b.jpg"];'
        self.assertEqual(dm5._extract_image_urls(new), ["https://i/9/7/1_a.jpg?cid=7&key=k", "https://i/9/7/2_b.jpg?cid=7&key=k"])
        self.assertEqual(dm5._extract_image_urls("var d=['https://i/1.jpg','x.jpg']"), ["https://i/1.jpg"])
        self.assertEqual(dm5._extract_image_urls("nothing"), [])
        for text, want in (('A="x y";', "x y"), ("A='z'", "z"), ("A=12;", "12"), ("AB=1;", None), ('A_DT="1";A="2"', "2")):
            self.assertEqual(dm5._extract_var(text, "A"), want, text)

    def test_page_count_that_makes_no_sense(self):
        for text, want in (("26", 26), ("0", None), ("-1", None), ("999999999", None), ("x", None)):
            self.assertEqual(dm5._page_total(f"DM5_IMAGE_COUNT={text};"), want, text)

    def test_comic_page_and_the_way_back(self):
        class Web:
            def __init__(self, html, code=200):
                self.r = type("R", (), {"text": html, "status_code": code})

            def get(self, *_a, **kw):
                self.cookies = kw["cookies"]
                return self.r
        page = ('<div class="banner_detail_form"><div class="cover"><img src="/c.jpg"></div><div class="info">'
                '<p class="content">第一行[+展開]</p></div></div>')
        got = dm5.about(Web(page), self.cfg, "https://www.dm5.com/manhua-x/")
        self.assertEqual((got.cover, got.intro[:3]), ("https://www.dm5.com/c.jpg", "第一行"))
        self.assertEqual(dm5.about(Web("", 404), self.cfg, "https://www.dm5.com/manhua-x/").cover, "")
        back = Web('<div class="right-arrow"><a href="/manhua-x/">x</a></div>')
        self.assertEqual(dm5.comic_of(back, self.cfg, "https://www.dm5.com/m7/"), "https://www.dm5.com/manhua-x/")
        self.assertEqual(back.cookies, {})
        self.assertEqual([dm5.comic_of(w, self.cfg, u) for w, u in ((back, "https://x/m7/"), (Web("", 500), "https://www.dm5.com/m7/"),
                                                                    (Web("<p>"), "https://www.dm5.com/m7/"))], ["", "", ""])

    def test_search_page(self):
        html = ('<div class="mh-list"><div class="mh-item"><p class="mh-cover" style="background-image: url(/a.jpg)"></p>'
                '<h2 class="title"><a href="/manhua-a/" title="甲">甲</a></h2><p class="chapter"><a>第3話</a></p></div>'
                '<div class="mh-item">廣告</div></div>')
        hits = dm5.parse_search(html)
        self.assertEqual([(h.title, h.url, h.cover, h.info, h.sure) for h in hits],
                         [("甲", "https://www.dm5.com/manhua-a/", "https://www.dm5.com/a.jpg", "最新 第3話", False)])
        with self.assertRaises(SiteSays):
            dm5.parse_search("<p>改版了</p>")

    def test_mobile_list_must_belong_to_the_chapter(self):
        def page(*names):
            urls = ",".join(f"'https://x/9/{n}'" for n in names)
            return "<script>" + packed(f"var newImgs=[{urls}];").decode() + "</script>"
        self.assertEqual(len(dm5._mobile_images(page("7/1_a.jpg?k=/1", "7/2_b.jpg"), "7")), 2)
        for bad in (("8/1_a.jpg",), ("7/1_a.jpg", "7/3_b.jpg"), ("7/2_a.jpg", "7/1_b.jpg"), ("7/cover.jpg",)):
            self.assertEqual(dm5._mobile_images(page(*bad), "7"), [])
        self.assertEqual(dm5._mobile_images("<script>newImgs</script>", "7"), [])


if __name__ == "__main__":
    unittest.main()
