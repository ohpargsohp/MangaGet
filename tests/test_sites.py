"""8comic、Mangabz、拷貝漫畫、漫畫櫃、GoDa、漫畫1234，和漫畫說明。網頁內容是照實站的結構縮短的，不連真的網站。"""

import base64
import json
import re
import textwrap
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from core.aes import _BOX, _round_keys, decrypt_cbc
from core.download_manager import SiteSpeed, _guess_ext
from core.http_gateway import Cancelled, HttpPolicy, SiteGate, SiteSays
from core.intros import IntroBook, IntroFinder
from core.lzstring import decompress
from core.minijs import JsError
from core.parser_engine import AGE, About, pick_intro
from core.site_registry import SiteConfig, SiteRegistry
from gui.intro import IntroDialog, tip
from plugins import copymanga, dm5, eightcomic, goda, mangabz, manhua1234, manhuagui
from tests.helper import JPG, ROOT, Case, FakeSite
from tests.test_manage import ManageCase
from tests.test_search import SearchCase

del SearchCase


def encrypt_cbc(data: bytes, key: bytes, iv: bytes) -> bytes:
    """只給測試用：把假資料加密成網站的樣子。"""
    def twice(a):
        return (a << 1) ^ (0x11B if a & 0x80 else 0)
    pad = 16 - len(data) % 16
    data += bytes([pad]) * pad
    keys, out = _round_keys(key), b""
    for at in range(0, len(data), 16):
        s = bytes(a ^ b ^ k for a, b, k in zip(data[at:at + 16], iv, keys[0], strict=False))
        for n, k in enumerate(keys[1:], 1):
            s = [_BOX[s[(i + 4 * (i % 4)) % 16]] for i in range(16)]
            if n < len(keys) - 1:
                s = [twice(s[c + i]) ^ twice(s[c + (i + 1) % 4]) ^ s[c + (i + 1) % 4] ^ s[c + (i + 2) % 4] ^ s[c + (i + 3) % 4]
                     for c in (0, 4, 8, 12) for i in range(4)]
            s = bytes(a ^ b for a, b in zip(s, k, strict=False))
        iv = s
        out += s
    return out


# 用 lz-string 1.5.0 壓的：第2话、第1话，和一本单行本
HIDDEN = ("DwCwLAfMDOAOCGA7ChVZULvRwD0clU+KAEwEsA3AAgGMAbeaaAXgCJKR5YAXAUwCcBaasWgcm5YoWat23foOF8ADEygBXalEFR45EDy4AzZpkoB7ALbFKmAOyYATADoQHM"
          "9VEdiHal2aAabztoynZY8HiawOHaugZGphZWtgCMTi5u5B5ePky+iYEQiSFhxHhqeCSkUAQwCMgogDIRgDTmWDjIWFXlVLT0kmycvAJCImISLL0yA/KJysClEcXAUXqGTM"
          "bmljaYAJwpru6e3n4KiYDuysqkhVjhmLOY5RBAA=")


class AesTest(unittest.TestCase):
    def test_official_example(self):
        """NIST SP 800-38A 的範例（CBC-AES128，前兩段）。"""
        key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
        plain = bytes.fromhex("6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51")
        secret = encrypt_cbc(plain, key, bytes(range(16)))
        self.assertEqual(secret[:32].hex(), "7649abac8119b246cee98e9b12e9197d5086cb9b507219ee95db113a917678b2")
        self.assertEqual(decrypt_cbc(secret, key, bytes(range(16))), plain)

    def test_wrong_key_or_length_is_refused(self):
        secret = encrypt_cbc(b"hello", b"k" * 16, b"i" * 16)
        for args in ((secret, b"x" * 16, b"i" * 16), (secret[:-1], b"k" * 16, b"i" * 16), (b"", b"k" * 16, b"i" * 16), (secret, b"k", b"i" * 16)):
            with self.assertRaises(ValueError):
                decrypt_cbc(*args)


class FakeWeb:
    """假的 gateway：網址裡有哪個關鍵字就回哪一頁。"""
    lookup_workers = 1

    def __init__(self, **pages):
        self.pages, self.asked = pages, []

    def log(self, _msg):
        pass

    def map(self, fn, items):
        return [fn(self, i) for i in items]

    def get(self, url, *, kind="page", extra_headers=None, **_kw):
        self.asked.append((url, kind, extra_headers))
        body = next((v for k, v in self.pages.items() if k in url), None)
        if callable(body):
            body = body(url)
        text = "" if body is None else body if isinstance(body, str) else json.dumps(body)
        return SimpleNamespace(status_code=404 if body is None else 200, text=text, content=text.encode(), json=lambda: json.loads(text))


def packed_images(page: int, total: int) -> str:
    """chapterimage.ashx 的回應：問的那頁和下一頁（最後一頁只有一張）。"""
    names = ",".join(f'"/{p}_9{p}.jpg"' for p in (page, page + 1) if p <= total)
    js = ("0 1(){0 2=77;0 3=\\'abc\\';0 4=\"https://img/1/77\";0 5=[" + names + "];6 5}")
    return "eval(function(p,a,c,k,e,d){e=function(c){return c};return p;}('" + js + "',62,7,'var|dm5imagefun|cid|key|pix|pvalue|return'.split('|'),0,{}))"


def eightcomic_reader(*chapters, comic=321, letters=True) -> str:
    """
    8comic 的閱讀頁：chapters 是 (話, 哪一份, 幾頁)。照 2026-12 實站的寫法縮短，變數名稱和資料都是假的。
    每一話佔 47 個字：伺服器 2、檔名用的字 40、頁數 2、第幾話 2、哪一份 1；最後面是網域的片段。
    letters=False 是以前的寫法，兩個字母換數字的函式放在共用的 js 檔裡，叫 lc。
    """
    az = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"

    def pair(n):
        return "Z" + az[n - 8000] if n >= 8000 else az[n // 52] + az[n % 52]
    names = "".join(chr(65 + i % 26) + str(i % 10) for i in range(20))
    data = "".join(pair(73) + names + pair(pages) + pair(int(number)) + part for number, part, pages in chapters)
    data += "".join(word.encode().hex() for word in ("img", "com", "ic.", "jpg")) + "0" * 47
    turn, own = ("comicPair", """function comicPair(pair) {
    var digits = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXY";
    function digit(c) { return c.charCodeAt(0) >= 0xE033 ? c.charCodeAt(0) - 0xE000 : digits.indexOf(c); }
    if (pair.length !== 2) return pair;
    var low = digit(pair.charAt(1));
    return pair.charAt(0) === "Z" ? 8000 + low : digit(pair.charAt(0)) * 52 + low;
}""") if letters else ("lc", "")
    n = len(chapters)
    return f"""<html><head><title> 假的漫畫 </title><script>var other=1;</script></head><body><script>
function request(qs){{var u=new String(document.location);return u.replace(/x/g,"");}}
var ch=request('ch').split('#')[0];var pg=ch.indexOf('-')>0?ch.split('-')[1]:1;ch=ch.split('-')[0];
var part=ch.match(/[a-z]$/)?ch.match(/[a-z]$/)[0]:'';if(part!=''&&ch.length>1)ch=ch.slice(0,-1);if(ch=='') ch=1;var ci=0;var ps=0;
function ge(e){{return document.getElementById(e);}}var chs={n};var ti={comic};
{own}
var h_1='%';function y3l(a,b,c){{if(c==null)c=40;var d=(a+'').substring(b,b+c);return (d);}}var sl=h_1+'2f';
function qw(a){{return rn(b35.substring(b35.length-47-a*6,b35.length-47-a*6+6));}}var b35='{data}';var e1=48;var x49=49;var e8=h_1+'38';
var us=h_1+'5f';function rn(a){{var u= '';for(var i=0;i<a.length/2;i++){{u+='%'+a.substring(i*2,i*2+2);}}return unescape(u);}};var dt=h_1+'2e';
for (var i=0;i<{n};i++){{var t_=turn(y3l(b35,i*(x49-2)+0,2));var ae=turn(y3l(b35,i*(e1-1)+2));var rx=turn(y3l(b35,i*(e1-1)+42,2));
var m0=turn(y3l(b35,i*(e1-1)+44,2));var du=turn(y3l(b35,i*(e1-1)+46,1));ps=rx;if(m0==ch &&(part==''||part==du)){{ci=i;if(part==''&&du!='0') part=du;;break;}}}}
var xx='';for(var j=1;j<=ps;j++){{xx+='<div class="comics-pic"><a name='+j+'></a><img s="'+sl+sl+qw(4)+y3l(t_, 0, 1)+dt+e8+qw(3)+qw(2)+qw(3)+sl+y3l(t_,1,1)
+sl+ti+sl+m0+(du=="0"?"":du)+sl+nn(j)+us+y3l(ae,mm(j),3)+dt+qw(1)+'" draggable="false"><b>'+j+'</b></div>';}}$("#comics-pics").html(xx);
window.onscroll=function(){{scrollLoad();}}</script></body></html>""".replace("turn(", turn + "(")


class EightcomicTest(unittest.TestCase):
    CFG = SiteRegistry(ROOT / "sites")
    CFG.load()
    CFG = CFG.sites["8comic"]
    PAGE = "https://www.8comic.com/html/321.html"
    READ = "https://articles.onemoreplace.tw/online/new-321.html?ch="
    COMIC = """<script>var fake='<a onclick="cview(\'9-9.html\')">';</script>
        <div class="item-cover"><img src="/pics/0/321.jpg"></div>
        <div class="item_content_box"><li class="h2 mb-1"> 星塵:便利店 </li><li class="h6">別的名字</li></div>
        <li class="item_info_detail">　　深夜開張的店。</li><a onclick="cview('321-'+$(this).attr('ch')+'.html');" id="bt_go">開始觀看</a>
        <div id="chapters"><ul><li><a onclick="cview('321-1.html',410,0);return false;">
        1話</a></li><li><a onclick="cview('321-2a.html',410,0);"> 2話 a </a></li><li><a onclick="cview('321-2a.html',410,0);">重複的</a></li>
        <li><a onclick="cview('321-3.html',410,0);"></a></li><li><a onclick="login()">會員</a></li></ul></div>"""
    READER = eightcomic_reader(("1", "0", 3), ("2", "a", 12), ("2", "b", 2), ("3", "b", 2))

    def setUp(self):
        eightcomic._pages = eightcomic._Pages()         # 讀過的閱讀頁會留著，每一項從頭來

    def test_comic(self):
        for url in (self.PAGE, "https://www.8comic.com/view/321.html?ch=2", self.READ + "2a"):
            gw = FakeWeb(**{"/html/321.html": self.COMIC})
            r = eightcomic.list_chapters(gw, self.CFG, url)
            self.assertEqual(r.comic_title, "星塵_便利店")
            self.assertEqual([(c.title, c.url) for c in r.chapters], [("3話", self.READ + "3"), ("2話 a", self.READ + "2a"), ("1話", self.READ + "1")], "最新的在前面")
            self.assertEqual(r.about, About("深夜開張的店。", "https://www.8comic.com/pics/0/321.jpg"))
            self.assertEqual([a[0] for a in gw.asked], [self.PAGE], "一次就好")
        self.assertEqual(eightcomic.about(gw, self.CFG, self.PAGE), r.about)

    def test_changed_page_gives_nothing_instead_of_garbage(self):
        for page in (None, "<html>改版了</html>"):
            gw = FakeWeb(**({"321": page} if page else {}))
            r = eightcomic.list_chapters(gw, self.CFG, self.PAGE)
            self.assertEqual((r.comic_title, r.chapters, r.about), ("", [], About()))

    def test_old_pages_are_big5(self):
        gw = SimpleNamespace(log=lambda _m: None, get=lambda *_a, **_k: SimpleNamespace(status_code=200, content=self.COMIC.encode("big5")))
        self.assertEqual(eightcomic.list_chapters(gw, self.CFG, self.PAGE).comic_title, "星塵_便利店")

    def test_images(self):
        def images(folder, pages):          # 73 拆成兩個數字：第 7 台伺服器、第 3 個資料夾
            text = "".join(chr(65 + i % 26) + str(i % 10) for i in range(20))
            at = [(p - 1) // 10 % 10 + (p - 1) % 10 * 3 for p in range(1, pages + 1)]
            return [f"https://img7.8comic.com/3/321/{folder}/{p:03d}_{text[i:i + 3]}.jpg" for p, i in enumerate(at, 1)]
        for old in (False, True):
            page = eightcomic_reader(("1", "0", 3), ("2", "a", 12), ("2", "b", 2), ("3", "b", 2), letters=not old)
            for chapter, folder, pages in (("1", "1", 3), ("2a", "2a", 12), ("2b", "2b", 2), ("2", "2a", 12), ("3", "3b", 2)):
                with self.subTest(chapter=chapter, old=old):
                    got = eightcomic.resolve(FakeWeb(online=page), self.CFG, self.READ + chapter)
                    self.assertEqual(got, images(folder, pages))
                    self.assertEqual(got.expected, pages)

    def ask(self, gw, chapter, comic=321):
        return list(eightcomic.resolve(gw, self.CFG, self.READ.replace("321", str(comic)) + chapter))

    def test_one_page_is_enough_for_the_whole_manga(self):
        """閱讀頁裡有整部每一話的資料，讀一次就好；算出來的要跟每一話自己讀一頁一樣。"""
        gw = FakeWeb(online=self.READER)
        for chapter in ("1", "2a", "2b", "3"):
            self.assertEqual(self.ask(gw, chapter), eightcomic.decode_images(self.READER, chapter, self.READ + chapter), chapter)
        self.assertEqual([a[0] for a in gw.asked], [self.READ + "1"])

    def test_asking_again_reads_a_new_page(self):
        """同一話又來問，多半是圖片沒抓到：不能一直給同一頁舊的。"""
        gw = FakeWeb(online=self.READER)
        self.ask(gw, "1")
        self.ask(gw, "2a")
        gw.pages["online"] = eightcomic_reader(("1", "0", 5), ("2", "a", 7))
        self.assertEqual([len(self.ask(gw, c)) for c in ("1", "2a")], [5, 7])
        self.assertEqual([a[0] for a in gw.asked], [self.READ + "1"] * 2, "重讀一次，後面的話用新的那一頁")

    def test_a_chapter_that_is_not_on_the_kept_page(self):
        gw = FakeWeb(online=self.READER)
        self.ask(gw, "1")
        gw.pages["online"] = eightcomic_reader(("1", "0", 3), ("4", "0", 6))
        self.assertEqual(len(self.ask(gw, "4")), 6, "剛出的新話：重讀一次就有了")
        self.assertEqual(self.ask(gw, "9"), [], "真的沒有的，還是要說沒有")
        self.assertEqual([a[0] for a in gw.asked], [self.READ + c for c in "149"])

    def test_pages_are_kept_for_a_while_only(self):
        gw = FakeWeb(online=self.READER)
        with mock.patch.object(eightcomic.time, "monotonic", return_value=1000.0) as clock:
            self.ask(gw, "1")
            clock.return_value += eightcomic.KEEP
            self.ask(gw, "2a")
            self.assertEqual(len(gw.asked), 1)
            clock.return_value += 1
            self.ask(gw, "2b")
            self.assertEqual(len(gw.asked), 2, "太久了，重讀")

    def test_each_manga_has_its_own_page(self):
        gw = FakeWeb(**{"new-321.": self.READER, "new-": lambda url: eightcomic_reader(("1", "0", 4), ("3", "0", 9), comic=re.search(r"new-(\d+)", url)[1])})
        self.ask(gw, "1")
        self.assertEqual(len(self.ask(gw, "3", 55)), 9)
        self.assertEqual(len(self.ask(gw, "3")), 2)
        self.assertEqual(len(gw.asked), 2)
        for comic in range(100, 100 + eightcomic.KEEP_COMICS):
            self.ask(gw, "1", comic)
        self.assertEqual(len(eightcomic._pages._kept), eightcomic.KEEP_COMICS, "最舊的先丟，不會越留越多")

    def test_a_page_that_cannot_be_read_is_not_kept(self):
        gw = FakeWeb(online="<html>改版了</html>")
        self.assertEqual(self.ask(gw, "1"), [])
        gw.pages["online"] = self.READER
        self.assertEqual(len(self.ask(gw, "2a")), 12)
        self.assertEqual(len(gw.asked), 2)

    def test_long_series(self):
        """v58、v59 的步數扣太多，超過 600 話左右的漫畫，後面的話就抓不到。"""
        for chapters, pages in ((1200, 40), (2500, 60), (1200, 600)):
            with self.subTest(chapters=chapters, pages=pages):
                self.setUp()            # 同一個編號換了內容，不能用上一輪留著的
                page = eightcomic_reader(*((str(n), "0", pages) for n in range(1, chapters + 1)))
                self.assertEqual(len(eightcomic.resolve(FakeWeb(online=page), self.CFG, self.READ + str(chapters))), pages)

    def test_first_chapter_when_the_address_has_no_number(self):
        self.assertEqual(len(eightcomic.resolve(FakeWeb(online=self.READER), self.CFG, self.READ.split("?")[0])), 3)

    def test_wrong_chapter_is_refused(self):
        """找不到那一話時，網站的腳本會默默給最後一話；同一話的另一份也不行。"""
        for chapter in ("9", "3a", "1a"):
            with self.subTest(chapter):
                self.assertEqual(eightcomic.resolve(FakeWeb(online=self.READER), self.CFG, self.READ + chapter), [])
                with self.assertRaises(JsError):
                    eightcomic.decode_images(self.READER, chapter, self.READ + chapter)

    def test_changed_reader_gives_nothing_and_says_why(self):
        r = self.READER
        for name, page in (("沒有腳本", "<title>別的文章</title>"), ("變數不是字", r.replace("var xx='';", "var xx=5;").replace("xx+=", "xy=")),
                           ("沒有圖片", r.replace('<img s="', '<img z="')), ("用了沒看過的寫法", r.replace("var xx='';", "var xx=`a`;")),
                           ("別部漫畫", r.replace("+sl+ti+sl", "+sl+'9'+sl")), ("頁碼不連續", r.replace("nn(j)", "nn(j+1)")), ("路徑不一樣", r.replace("+us+", "+"))):
            with self.subTest(name):
                self.assertTrue(name == "沒有腳本" or page != r)
                gw, said = FakeWeb(online=page), []
                gw.log = said.append
                got = eightcomic.resolve(gw, self.CFG, self.READ + "1")
                self.assertEqual((got, got.expected), ([], None), "沒有把握就不要給")
                self.assertEqual(len(said), 2, said)
        self.assertEqual(eightcomic.resolve(FakeWeb(), self.CFG, self.READ + "1"), [], "404")

    def test_helpers_from_the_shared_script(self):
        self.assertEqual([eightcomic._lc(v) for v in ("aa", "ab", "ba", "bv", "Za", "ZB", "a", "0", "abc")], [0, 1, 52, 73, 8000, 8027, "a", "0", "abc"])
        self.assertEqual([eightcomic._nn(n) for n in (1, "12", 345)], ["001", "012", "345"])
        self.assertEqual([eightcomic._mm(p) for p in (1, 2, 10, 11, 101)], [0, 3, 27, 1, 0])

    def test_search_failures(self):
        with self.assertRaises(SiteSays):
            eightcomic.search(FakeWeb(), self.CFG, "星塵")
        gw = FakeWeb(**{"/search/": '<main class="comic-search-results"></main>'})
        self.assertEqual(eightcomic.search(gw, self.CFG, "星 塵"), [])
        self.assertIn("key=%E6%98%9F%20%E5%A1%B5", gw.asked[0][0])

    def test_urls(self):
        for url in (self.PAGE, self.READ + "1", "https://www.comicbus.com/html/321.html"):
            self.assertTrue(self.CFG.matches(url), url)
        self.assertEqual(eightcomic.comic_of(None, self.CFG, self.READ + "2a"), self.PAGE)
        self.assertEqual(eightcomic.comic_of(None, self.CFG, "https://example.com/new-321.html"), "")


class MangabzTest(unittest.TestCase):
    CFG = SiteRegistry(ROOT / "sites")
    CFG.load()
    CFG = CFG.sites["mangabz"]
    COMIC = """<img class="detail-info-cover" src="https://c/1.jpg"/><p class="detail-info-title">   咒術回戰</p>
        <p class="detail-info-content">尋找大秘寶“ONE<a class="fold_open">[+展開]</a><span style="display:none">E PIECE”的故事 <a class="fold_close">[-折疊]</a></span></p>
        <div id="chapterlistload"><a class="detail-list-form-item" href="/m2/">第270話 試看版   <span>（19P）</span></a>
        <a class="detail-list-form-item" href="/m1/">第1話<span>（53P）</span></a></div>"""
    CHAPTER = """<p class="top-title"><a href="/266bz/"></a>第1話</p><script>var MANGABZ_MID=266; var MANGABZ_CID=77; var MANGABZ_IMAGE_COUNT=5;
        var MANGABZ_VIEWSIGN="s1"; var MANGABZ_VIEWSIGN_DT="2026-12-25 01:10:33";</script>"""

    def test_comic_page_gives_everything_at_once(self):
        gw = FakeWeb(**{"/266bz/": self.COMIC, "/m1/": self.CHAPTER})
        r = mangabz.list_chapters(gw, self.CFG, "https://mangabz.com/266bz/")
        self.assertEqual((r.comic_title, [(c.title, c.url) for c in r.chapters]), (
            "咒術回戰", [("第270話 試看版", "https://mangabz.com/m2/"), ("第1話", "https://mangabz.com/m1/")]))
        self.assertEqual(r.about, About("尋找大秘寶“ONE PIECE”的故事", "https://c/1.jpg"))
        self.assertEqual(len(gw.asked), 1)
        self.assertEqual(len(mangabz.list_chapters(gw, self.CFG, "https://mangabz.com/m1/").chapters), 2, "貼某一話的網址也可以")

    def images(self, have=frozenset(), answer=None):
        asked = []

        def ashx(url):
            page = int(re.search(r"page=(\d+)", url).group(1))
            asked.append(page)
            return (answer or (lambda p: packed_images(p, 5)))(page)
        urls = mangabz.resolve(FakeWeb(ashx=ashx, **{"/m77/": self.CHAPTER}), self.CFG, "https://mangabz.com/m77/", have)
        return [re.search(r"/(\d+)_", u).group(1) if u else "" for u in urls], urls.expected, asked

    def test_asks_every_other_page(self):
        self.assertEqual(self.images(), (["1", "2", "3", "4", "5"], 5, [1, 3, 5]))

    def test_asks_only_for_missing_pages(self):
        self.assertEqual(self.images(frozenset({1, 2, 3, 5})), (["", "", "", "4", ""], 5, [4]))

    def test_one_image_per_answer_still_works(self):
        pages, expected, _ = self.images(answer=lambda p: packed_images(p, p))
        self.assertEqual((pages, expected), (["1", "2", "3", "4", "5"], 5))

    def test_never_guesses(self):
        self.assertEqual(self.images(answer=lambda p: packed_images(1, 5))[:2], ([], 5), "每頁都給同一張：不要")
        self.assertEqual(self.images(answer=lambda p: "")[:2], ([""] * 5, 5), "問不到就空著，下載後會算沒抓齊")
        self.assertIsNone(mangabz.resolve(FakeWeb(**{"/m77/": "<html></html>"}), self.CFG, "https://mangabz.com/m77/").expected)

    def test_search_page(self):
        page = """<ul class="mh-list"><li><div class="mh-item"><a href="/9bz/"><img class="mh-cover" src="https://c/9.jpg"/></a>
            <h2 class="title"><a href="/9bz/" title="龍珠革命">龍珠革命</a></h2><p class="chapter"><a href="/m5/">第30話 </a></p></div></li></ul>"""
        hit, = mangabz.parse_search(page)
        self.assertEqual((hit.title, hit.url, hit.cover, hit.sure), ("龍珠革命", "https://mangabz.com/9bz/", "https://c/9.jpg", False))
        self.assertEqual(mangabz.parse_search('<ul class="mh-list"></ul>'), [])
        with self.assertRaises(OSError):
            mangabz.parse_search("<html>改版了</html>")

    def test_urls(self):
        for url, ok in (("https://mangabz.com/266bz/", True), ("http://www.mangabz.com/m374992/", True), ("https://mangabz.com/search?title=a", False)):
            self.assertEqual(self.CFG.matches(url), ok, url)


class CopymangaTest(unittest.TestCase):
    KEY, IV = "0p0zzpvv.nmn.oop", "HYvWdLF24gtrQ8KD"
    CFG = SiteRegistry(ROOT / "sites")
    CFG.load()
    CFG = CFG.sites["copymanga"]

    def lock(self, data) -> str:
        return self.IV + encrypt_cbc(json.dumps(data, ensure_ascii=False).encode(), self.KEY.encode(), self.IV.encode()).hex()

    def comic(self, **groups):
        page = f"""<div class="comicParticulars-left-img"><img data-src="https://c/1.jpg"></div>
            <div class="comicParticulars-title-right"><h6 title="海贼王">海贼王</h6></div><span id="dnt" value="9"></span>
            <p class="intro">拥有财富、名声、权力</p><script>var ccz = '{self.KEY}';</script>"""
        data = {"groups": {k: {"name": n, "chapters": [{"name": t, "id": i, "type": 1} for t, i in c]} for k, (n, c) in groups.items()}}
        return FakeWeb(**{"/chapters": {"results": self.lock(data)}, "/comic/": page})

    def test_comic(self):
        gw = self.comic(default=("默認", [("1卷", "a"), ("第1話", "b"), ("第2話", "c")]), other=("其他版本", [("第1話", "d")]))
        r = copymanga.list_chapters(gw, self.CFG, "https://www.2025copy.com/comic/haizeiwang")
        base = "https://www.2026copy.com/comic/haizeiwang"
        self.assertEqual([(c.title, c.url) for c in r.chapters], [
            ("第2話", f"{base}/chapter/c"), ("第1話", f"{base}/chapter/b"), ("1卷", f"{base}/chapter/a"), ("其他版本 第1話", f"{base}/chapter/d")])
        self.assertEqual((r.comic_title, r.about), ("海贼王", About("拥有财富、名声、权力", "https://c/1.jpg")))
        self.assertEqual([(u, k, h) for u, k, h in gw.asked], [
            (base, "page", None), ("https://www.2026copy.com/comicdetail/haizeiwang/chapters", "part", {"dnts": "9"})],
            "舊網址換成現在的；兩個請求算同一次瀏覽")

    def test_images_follow_the_list_not_the_file_names(self):
        names = ["1796886198230005", "1796886202000007", "1796886205840002"]        # 最後三位像頁碼，其實是打亂的
        urls = [f"https://img/{n}.jpg.c1500x.jpg" for n in names]
        page = f"<script>var cct = '{self.KEY}'; var contentKey = '{self.lock([{'url': u} for u in urls])}';</script>"
        got = copymanga.resolve(FakeWeb(**{"/chapter/": page}), self.CFG, "https://www.2026copy.com/comic/x/chapter/y")
        self.assertEqual((list(got), got.expected), (urls, 3))

    def test_changed_page_gives_nothing_instead_of_garbage(self):
        secret = self.lock([{"url": "https://img/1.jpg"}])
        for page in ("", "<html>請登入</html>", f"var k = 'aaaaaaaaaaaaaaaa'; var c = '{secret}';"):
            got = copymanga.resolve(FakeWeb(**{"/chapter/": page}), self.CFG, "https://www.2026copy.com/comic/x/chapter/y")
            self.assertEqual((list(got), got.expected), ([], None))
        gw = self.comic(default=("默認", []))
        gw.pages["/chapters"] = {"code": 210}
        self.assertEqual(copymanga.list_chapters(gw, self.CFG, "https://www.2026copy.com/comic/x").chapters, [])

    def test_search(self):
        data = {"results": {"list": [{"name": "灌籃高手", "alias": "灌篮高手,SLAM DUNK", "path_word": "gl", "cover": "https://c/g.jpg"},
                                     {"name": "新暗行御史", "alias": None, "path_word": "x"}]}}
        hits = copymanga.parse_search(data, "slam dunk", "https://h")
        self.assertEqual([(h.title, h.url, h.cover, h.sure) for h in hits], [
            ("灌籃高手", "https://h/comic/gl", "https://c/g.jpg", True), ("新暗行御史", "https://h/comic/x", "", False)])

    def test_chapter_url_knows_its_comic(self):
        gw = FakeWeb()
        self.assertEqual(copymanga.comic_of(gw, self.CFG, "https://www.2025copy.com/comic/x-y/chapter/12-ab"), "https://www.2026copy.com/comic/x-y")
        for other in ("https://www.dm5.com/m1/", "https://a.com/comic/x/chapter/1", "https://www.2026copy.com/comic/x"):
            self.assertEqual(copymanga.comic_of(gw, self.CFG, other), "")
        self.assertEqual(gw.asked, [], "不用連網")

    def test_settings(self):
        self.assertEqual(self.CFG.page_interval, 10)
        for url, ok in (("https://www.2026copy.com/comic/a", True), ("https://www.2027copy.com/comic/a", True), ("https://www.2026copy.com/rank", False)):
            self.assertEqual(self.CFG.matches(url), ok, url)


class ManhuaguiTest(unittest.TestCase):
    CFG = SiteRegistry(ROOT / "sites")
    CFG.load()
    CFG = CFG.sites["manhuagui"]
    PAGE = "https://www.manhuagui.com/comic/7/"
    # 用 lz-string 1.4 壓縮「SMH|imgData|preInit|files|1|webp|2|path|第3话（上）|sl|e|99|m|Ab_c」
    WORDS = "MoWQEgPglgtg5gEQIYBckQA4CcCmBJAOyhQgDMoAbHAZwgEYIB3HAIwwgCZNUALCQGm8AzIF3owBD/gKDlAkP8RqFCDggBORRBgQAgiwD6AYyA=="

    def chapter(self, words="") -> str:
        body = '0.1({"3":["4.5","6.5"],"7":"/x/8/","9":{"a":b,"c":"d"}}).2();'
        return ("<script>window[\"\\x65\\x76\\x61\\x6c\"](function(p,a,c,k,e,d){return p;}('" + body + "',62,14,'" + (words or self.WORDS)
                + "'['\\x73\\x70\\x6c\\x69\\x63']('\\x7c'),0,{}))</script>")

    @staticmethod
    def group(name, *parts):
        uls = "".join("<ul>" + "".join(f'<li><a class="status0" href="/comic/7/{i}.html" title="{t}"><span>{t}<i>9p</i></span></a></li>'
                                       for t, i in p) + "</ul>" for p in parts)
        return f'<h4><span>{name}</span></h4><div class="chapter-list" id="chapter-list-1">{uls}</div>'

    def test_comic(self):
        page = ('<div class="book-title"><h1>死神</h1></div><p class="hcover"><img src="//c/7.jpg"></p><div id="intro-all"><p>黑崎一护</p></div>'
                + self.group("单行本", [("第01卷", 9)]) + self.group("单话", [("第2话", 2), ("第1话", 1)], [("第4话", 4), ("第3话", 3)]))
        gw = FakeWeb(**{"/comic/": page})
        r = manhuagui.list_chapters(gw, self.CFG, "https://tw.manhuagui.com/comic/7/4.html")
        self.assertEqual([c.title for c in r.chapters], ["第4话", "第3话", "第2话", "第1话", "单行本 第01卷"], "段落倒過來才會一路新到舊")
        self.assertEqual((r.comic_title, r.chapters[0].url, r.about), ("死神", self.PAGE + "4.html", About("黑崎一护", "https://c/7.jpg")))
        self.assertEqual([u for u, *_ in gw.asked], [self.PAGE], "只讀一頁")

    def test_hidden_list_says_so(self):
        """限制級的漫畫：網站只給名稱和簡介，要說出原因，不能像是壞掉了。"""
        gate = '<input id="__VIEWSTATE" value="x"><div id="erroraudit_show"><a id="checkAdult">x</a></div>'
        r = manhuagui.list_chapters(FakeWeb(**{"/comic/": '<div class="book-title"><h1>甲</h1></div>' + gate}), self.CFG, self.PAGE)
        self.assertEqual((r.comic_title, r.chapters, r.why), ("甲", [], AGE))
        self.assertIn("滿 18 歲", r.excuse())
        self.assertIn("18 or older", r.excuse_ai())
        r = manhuagui.list_chapters(FakeWeb(**{"/comic/": "<p>改版了</p>"}), self.CFG, self.PAGE)
        self.assertEqual((r.why, r.excuse()), ("", "讀不到章節"), "別的原因不能亂說是年齡")
        r = manhuagui.list_chapters(FakeWeb(**{"/comic/": self.group("单话", [("第1话", 1)]) + gate}), self.CFG, self.PAGE)
        self.assertEqual((len(r.chapters), r.why), (1, ""), "有章節就照常")

    def test_age_is_confirmed_only_when_the_user_turned_it_on(self):
        """「自動確認年齡」：清單藏在頁面裡。沒打開就不解開；打開之後全自動，也不多讀一頁。"""
        page = f'<div class="book-title"><h1>甲</h1></div><input type="hidden" id="__VIEWSTATE" value="{HIDDEN}"><a id="checkAdult">x</a>'
        cfg = SiteConfig.from_dict("manhuagui", {"name": "漫畫櫃", "base_url": self.CFG.base_url, "image_plugin": "manhuagui", "_adult": True, "url_patterns": ["manhuagui"]})
        self.assertFalse(cfg._adult, "寫在網站的設定檔裡不算")
        self.assertEqual(manhuagui.list_chapters(FakeWeb(**{"/comic/": page}), cfg, self.PAGE).why, AGE)
        cfg._adult = True
        gw = FakeWeb(**{"/comic/": page})
        r = manhuagui.list_chapters(gw, cfg, self.PAGE)
        self.assertEqual(([c.title for c in r.chapters], r.why, r.comic_title), (["第2话", "第1话", "单行本 第01卷"], "", "甲"))
        self.assertEqual((r.chapters[0].url, len(gw.asked)), (self.PAGE + "2.html", 1))
        r = manhuagui.list_chapters(FakeWeb(**{"/comic/": page.replace(HIDDEN, "AAAA")}), cfg, self.PAGE)
        self.assertEqual((r.chapters, r.why, "reason" in r.debug), ([], "", True), "網站改了做法：不能說是年齡，他已經打開了")

    def test_images(self):
        got = manhuagui.resolve(FakeWeb(**{"/7/4.html": self.chapter()}), self.CFG, self.PAGE + "4.html")
        folder = "https://eu1.hamreus.com/x/%E7%AC%AC3%E8%AF%9D%EF%BC%88%E4%B8%8A%EF%BC%89/"
        self.assertEqual((list(got), got.expected), ([f"{folder}1.webp?e=99&m=Ab_c", f"{folder}2.webp?e=99&m=Ab_c"], 2))

    def test_file_type_is_the_last_one_in_the_url(self):
        for url, ext in (("https://i/1.jpg.webp?e=1&m=a", ".webp"), ("https://i/9.jpg.c1500x.jpg", ".jpg"), ("https://i/1_4.PNG?cid=1.jpg", ".png"),
                         ("https://i/get?f=2.jpeg", ".jpeg"), ("https://i/7", ".jpg")):
            self.assertEqual(_guess_ext(url, ""), ext, url)

    def test_changed_page_gives_nothing_instead_of_garbage(self):
        for page in ("", "<html>改版了</html>", self.chapter("AAAAAAAAAAAA"), self.chapter("Q===")):
            got = manhuagui.resolve(FakeWeb(**{"/7/4.html": page}), self.CFG, self.PAGE + "4.html")
            self.assertEqual((list(got), got.expected), ([], None), page[:40])
        for junk in ("", "A", "????", "zzzzzzzzzz"):
            with self.assertRaises(ValueError):
                decompress(junk)

    def test_search_asks_in_simplified(self):
        page = """<div class="book-result"><ul><li><div class="book-cover"><a class="bcover" href="/comic/7/"><img src="//c/7.jpg"></a></div>
            <div class="book-detail"><dl><dt><a href="/comic/7/" title="天国大魔境">天国大魔境</a><small>(<a href="/comic/7/">Heavenly</a>)</small></dt>
            <dd class="tags status"><span><a href="/comic/7/4.html">第87话</a></span></dd></dl></div></li></ul></div>"""
        gw = FakeWeb(**{"/s/": page})
        hit, = manhuagui.search(gw, self.CFG, "天國大魔境")
        self.assertEqual((hit.title, hit.url, hit.cover, hit.sure), ("天国大魔境", self.PAGE, "https://c/7.jpg", True))
        self.assertIn("%E5%9B%BD", gw.asked[0][0], "國 → 国")
        self.assertEqual([h.sure for t in ("heavenly", "死神") for h in manhuagui.parse_search(page, t, "https://h")], [True, False], "別名也算")
        self.assertEqual(manhuagui.parse_search('<div class="book-result"></div>', "x", "https://h"), [])
        with self.assertRaises(OSError):
            manhuagui.parse_search("<html>改版了</html>", "x", "https://h")

    def test_settings(self):
        self.assertEqual((self.CFG.page_interval, SiteSpeed().changed(self.CFG.speed)), (10, SiteSpeed(images=2)))
        self.assertEqual(SiteSpeed().changed({"images": "x", "nope": 1, "rest": 5}), SiteSpeed(rest=5), "看不懂的不理")
        gw = FakeWeb()
        self.assertEqual(manhuagui.comic_of(gw, self.CFG, "https://m.manhuagui.com/comic/7/4.html"), self.PAGE)
        for other in (self.PAGE, "https://a.com/comic/7/4.html", "https://www.2026copy.com/comic/x"):
            self.assertEqual(manhuagui.comic_of(gw, self.CFG, other), "")
        self.assertEqual(gw.asked, [], "不用連網")


def shuffle(data) -> str:
    """只給測試用：把假清單打亂成 GoDa 的樣子（decode 反過來做）。"""
    text = base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=").translate(str.maketrans(goda._NORMAL, goda._SHUFFLED))
    text = "".join(text[i:i + 7][::-1] if i // 7 % 2 else text[i:i + 7] for i in range(0, len(text), 7))
    third = len(text) // 3
    first = (len(text) - third) // 2
    return "J7r" + text[third:third + first] + "kD" + text[third + first:] + "W4s" + text[:third] + "nQ"


class GodaTest(unittest.TestCase):
    CFG = SiteRegistry(ROOT / "sites")
    CFG.load()
    CFG = CFG.sites["goda"]
    PAGE = "https://godamh.com/manga/bleach-a"
    COMIC = """<main><img class="object-cover" src="https://c/7.webp"><h1> 死神 &amp;amp; 她 <span>連載中</span></h1><p class="line-clamp-4">死神漫画 ，黑崎一护，高中生。</p>
        <div id="mangachapters" data-mid="7"></div><div id="chaplistlast" data-mid="7" data-cid="92"></div></main>"""
    LIST = {"code": 200, "data": {"id": "7", "chapters": [{"id": "91", "attributes": {"title": "第1话", "slug": "0"}},
                                                          {"id": "92", "attributes": {"title": "第2话  ", "slug": "7-1"}}]}}

    def images(self, line="3", text=None) -> dict:
        files = [{"url": "/x/2.webp", "order": 2}, {"url": "/x/1.webp", "order": 1}]
        return {"data": {"info": {"images": {"line": line, "images": shuffle(files) if text is None else text}}}}

    def test_comic(self):
        gw = FakeWeb(**{"/manga/get": self.LIST, "/manga/bleach-a": self.COMIC})
        r = goda.list_chapters(gw, self.CFG, "https://m.g-mh.org/manga/bleach-a/7-1")
        self.assertEqual((r.comic_title, [(c.title, c.url) for c in r.chapters]), ("死神 & 她", [
            ("第2话", f"{self.PAGE}/7-1#7/92"), ("第1话", f"{self.PAGE}/0#7/91")]))
        self.assertEqual(r.about, About("黑崎一护，高中生。", "https://c/7.webp"))
        self.assertEqual([(u, k) for u, k, _ in gw.asked], [
            (self.PAGE, "page"), ("https://v2.apikk.top/api/v2/manga/get?mid=7&mode=all&last=92", "part")], "帶著最新一話的編號，才不會拿到舊的快取")

    def test_images(self):
        for line, host in (("2", "c-nd2-1"), ("3", "c-nd3-1"), (None, "c-nd3-1")):
            gw = FakeWeb(getinfo=self.images(line))
            got = goda.resolve(gw, self.CFG, f"{self.PAGE}/7-1#7/92")
            self.assertEqual((list(got), got.expected), ([f"https://{host}.6wm.top/x/{n}.webp" for n in (1, 2)], 2), line)
            self.assertEqual([(u, k) for u, k, _ in gw.asked], [("https://v2.apikk.top/api/v2/chapter/getinfo?m=7&c=92", "page")], "一話只問一次")

    def test_pasted_chapter_url(self):
        gw = FakeWeb(**{"getinfo": self.images(), "/7-1": '<div id="chapterContent" data-ms="7" data-cs="92"></div>'})
        self.assertEqual(len(goda.resolve(gw, self.CFG, f"{self.PAGE}/7-1")), 2)
        self.assertEqual([k for _, k, _ in gw.asked], ["page", "part"])

    def test_changed_page_gives_nothing_instead_of_garbage(self):
        good = shuffle([{"url": "/x/1.webp", "order": 1}])
        for text in ("", "J7rkDW4snQ", good[:-1], "X" + good[1:], good[:8] + "!" + good[9:], good.replace("kD", "kE", 1)):
            got = goda.resolve(FakeWeb(getinfo=self.images(text=text)), self.CFG, f"{self.PAGE}/7-1#7/92")
            self.assertEqual((list(got), got.expected), ([], None), text)
        for page in ("", "<html>改版了</html>"):
            gw = FakeWeb(**{"/manga/bleach-a": page})
            self.assertEqual(goda.list_chapters(gw, self.CFG, self.PAGE).chapters, [])
            self.assertEqual(list(goda.resolve(gw, self.CFG, f"{self.PAGE}/7-1")), [])
        for n in range(1, 40):
            self.assertEqual(goda.decode(shuffle(["a" * n])), ["a" * n], "每種長度都要對")

    def test_search(self):
        page = """<p>總數: 2</p><div class="cardlist"><div class="pb-2"><a href="/manga/bleach-a"><img src="https://c/7.webp"><h3>死神</h3></a></div>
            <div class="pb-2"><a href="/manga/b"><h3>無關</h3></a></div><a href="/manga-genre/jp">日漫</a></div>"""
        self.assertEqual([(h.title, h.url, h.cover, h.sure) for h in goda.parse_search(page, "死神", "https://h")], [
            ("死神", "https://h/manga/bleach-a", "https://c/7.webp", True), ("無關", "https://h/manga/b", "", False)])
        self.assertEqual(goda.parse_search(page.replace("總數: 2", "總數: 0"), "死神", "https://h"), [], "找不到時給的是推薦，不是結果")
        with self.assertRaises(OSError):
            goda.parse_search("<html>改版了</html>", "x", "https://h")

    def test_settings(self):
        self.assertIsNone(self.CFG.page_interval, "網站沒有規定，不要說是它規定的")
        self.assertEqual(SiteSpeed().changed(self.CFG.speed), SiteSpeed(images=2, checks=1, check_rest=2))
        gw = FakeWeb()
        self.assertEqual(goda.comic_of(gw, self.CFG, "https://m.g-mh.org/manga/bleach-a/7-1#7/92"), self.PAGE)
        for other in (self.PAGE, "https://a.com/manga/x/1", "https://www.dm5.com/m1/"):
            self.assertEqual(goda.comic_of(gw, self.CFG, other), "")
        self.assertEqual(gw.asked, [], "不用連網")


class Manhua1234Test(unittest.TestCase):
    CFG = SiteRegistry(ROOT / "sites")
    CFG.load()
    CFG = CFG.sites["manhua1234"]
    PAGE = "https://m.wmh1234.com/comic/7.html"
    CHAPTER = "https://m.wmh1234.com/comic/7/92.html"
    JUMP = '<script>location.replace("https://reader.x.cc/r/abc");</script>'

    @staticmethod
    def reader(vip='data-chapter-vip="0"', cion='data-chapter-cion="0"') -> str:
        return f"""<div data-mint-reader {vip} {cion}><img src="/a.svg"><img class="reader-image" src="/w.svg" data-src="https://i/1.webp?st=a&amp;e=9">
            <img class="reader-image" src="/w.svg" data-src="https://i/2.webp?st=b&amp;e=9"></div>"""

    def test_comic(self):
        page = """<h2 id="mintWorkTitle">死神</h2><img id="mintWorkCover" src="https://c/7.webp?st=1"><section id="mintIntroPanel"><h2>作品简介</h2><div>黑崎一护</div></section>
            <div class="mint-chapter-grid"><a href="/app">下载APP看</a><a href="/comic/7/92.html">第2话 (AI翻译)</a><a href="/comic/7/91.html">第1话</a></div>"""
        gw = FakeWeb(**{"/comic/7.html": page})
        r = manhua1234.list_chapters(gw, self.CFG, self.CHAPTER)
        self.assertEqual((r.comic_title, [(c.title, c.url) for c in r.chapters], r.about), (
            "死神", [("第2话 (AI翻译)", self.CHAPTER), ("第1话", self.CHAPTER.replace("92", "91"))], About("黑崎一护", "https://c/7.webp?st=1")))
        self.assertEqual([u for u, *_ in gw.asked], [self.PAGE], "只讀一頁")

    def test_images_follow_the_jump(self):
        gw = FakeWeb(**{"/92.html": self.JUMP, "reader.x.cc": self.reader()})
        got = manhua1234.resolve(gw, self.CFG, self.CHAPTER)
        self.assertEqual((list(got), got.expected), (["https://i/1.webp?st=a&e=9", "https://i/2.webp?st=b&e=9"], 2))
        self.assertEqual([k for _, k, _ in gw.asked], ["page", "part"])

    def test_paid_chapters_are_left_alone(self):
        for marks in ({"vip": 'data-chapter-vip="1"'}, {"cion": 'data-chapter-cion="20"'}, {"vip": ""}, {"cion": 'data-chapter-cion=""'}):
            with self.assertRaises(PermissionError, msg=marks):
                manhua1234.resolve(FakeWeb(**{"/92.html": self.JUMP, "reader.x.cc": self.reader(**marks)}), self.CFG, self.CHAPTER)

    def test_changed_page_gives_nothing_instead_of_garbage(self):
        for page in ("", "<html>改版了</html>", self.JUMP):
            got = manhua1234.resolve(FakeWeb(**{"/92.html": page}), self.CFG, self.CHAPTER)
            self.assertEqual((list(got), got.expected), ([], None), page)

    def test_search_leaves_out_the_recommendations(self):
        card = """<article class="comic-card"><a class="comic-card__link" href="/comic/%d.html"><img data-src="https://c/%d.webp"></a>
            <h3 class="comic-card__title">%s</h3><span class="comic-card__chapter">第9话</span></article>"""
        page = "<p>共 1 个结果</p>" + card % (7, 7, "死神") + "<h2>推荐漫画</h2>" + card % (8, 8, "死神来了")
        self.assertEqual([(h.title, h.url, h.cover, h.sure) for h in manhua1234.parse_search(page, "死神", "https://h")],
                         [("死神", "https://h/comic/7.html", "https://c/7.webp", True)])
        self.assertEqual(manhua1234.parse_search(page.replace("共 1", "共 0"), "死神", "https://h"), [])
        with self.assertRaises(OSError):
            manhua1234.parse_search("<html>改版了</html>", "x", "https://h")

    def test_settings(self):
        self.assertIsNone(self.CFG.page_interval, "網站沒有規定，不要說是它規定的")
        gw = FakeWeb()
        self.assertEqual(manhua1234.comic_of(gw, self.CFG, self.CHAPTER), self.PAGE)
        for other in (self.PAGE, "https://a.com/comic/7/92.html", "https://www.manhuagui.com/comic/7/92.html"):
            self.assertEqual(manhua1234.comic_of(gw, self.CFG, other), "")
        self.assertEqual(gw.asked, [], "不用連網")


class Dm5SearchTest(unittest.TestCase):
    def test_missing_search_page_means_no_results(self):
        cfg = SiteConfig.from_dict("dm5", {"name": "DM5"})
        self.assertEqual(dm5.search(FakeWeb(), cfg, "東京食屍鬼"), [])


class SmokeTest(Case):
    """檢查真實網站的工具。這裡用假的，不連網路。"""

    def test_every_site_has_a_manga_to_try(self):
        from core import site_check
        registry = SiteRegistry(ROOT / "sites", logger=lambda _m: None)
        registry.load()
        self.assertEqual({k: registry.resolve(u).key for k, u in site_check.COMICS.items()}, {k: k for k in registry.sites})

    def test_says_which_step_broke(self):
        from core import site_check
        site = FakeSite()
        self.addCleanup(site.close)
        cfg = SiteConfig.from_dict("fake", {"name": "假站", "url_patterns": ["127"], "list_item": "a"})
        site.comics = {1: 4, 2: 503, 3: 0}

        def steps(comic):
            return [r.kind for r in site_check.try_site(cfg, f"{site.url}/m/{comic}", True)]
        with mock.patch.object(site_check, "HttpPolicy", lambda **_k: HttpPolicy(max_retry=1)):
            self.assertEqual(steps(1), ["-", "", "", ""])
            self.assertEqual(steps(2), ["-", "連不上或被擋", "-", "-"])
            self.assertEqual(steps(3), ["-", "可能改版了", "-", "-"])
            site.rules = {(1002, p): 404 for p in range(1, 6)}
            asked = site.requests
            self.assertEqual(steps(1), ["-", "", "", "連不上或被擋"])
            self.assertEqual(site.requests - asked, 3, "一站只送幾個請求")


class IntervalTest(unittest.TestCase):
    def test_pages_are_spaced_but_images_and_parts_are_not(self):
        gate, stop, at = SiteGate(lambda _k: 4, lambda: 0.4), threading.Event(), time.monotonic()
        for kind, low, high in (("page", 0, .2), ("part", 0, .2), ("image", 0, .2), ("page", .38, .8), ("page", .78, 1.4)):
            with gate.slot(kind, stop):
                self.assertTrue(low <= time.monotonic() - at < high, (kind, time.monotonic() - at))
        self.assertGreater(gate.page_wait(), 0)
        self.assertEqual(gate.hold_left(), 0, "不是網站忙線")

    def test_stopping_does_not_wait_for_the_interval(self):
        gate, stop = SiteGate(lambda _k: 4, lambda: 60), threading.Event()
        with gate.slot("page", stop):
            pass
        threading.Timer(0.1, stop.set).start()
        at = time.monotonic()
        with self.assertRaises(Cancelled):
            with gate.slot("page", stop):
                pass
        self.assertLess(time.monotonic() - at, 2)


class IntroTextTest(unittest.TestCase):
    def test_folded_text_is_joined_without_the_doubled_letter(self):
        fold = '<p class="c">的小孩莫奇<a class="fold_open">[+展开]</a><span>奇。D.路飞\n 传说开始了<a class="fold_close">[-折叠]</a></span></p>'
        self.assertEqual(pick_intro(fold, (".c",)), "的小孩莫奇。D.路飞\n传说开始了")
        self.assertEqual(pick_intro(fold.replace("奇。", "。"), (".c",)), "的小孩莫奇。D.路飞\n传说开始了", "沒有重複的就不要刪")

    def test_placeholder_is_not_a_summary(self):
        for text in ("暂无简介", "暫無說明。", " \n ", "無"):
            self.assertEqual(pick_intro(f'<p class="c">{text}</p>', (".c",)), "", text)
        for text, want in (("欢迎观看漫画黄泉的使者", ""), ("欢迎观看LV999的村民漫画：村民=最弱？", "村民=最弱？"), ("他說歡迎觀看：這部", "他說歡迎觀看：這部")):
            self.assertEqual(pick_intro(f'<p class="c">{text}</p>', (".c",)), want)
        self.assertEqual(pick_intro('<meta name="description" content="說故事">', (".c", "meta[name='description']")), "說故事")


class IntroBookTest(Case):
    def test_remembers_what_was_asked(self):
        b = IntroBook(self.dir / "i.json")
        self.assertTrue(b.wants("a"))
        self.assertTrue(b.put("a", "說明", "甲站", True))
        self.assertFalse(b.put("a", ""), "這次沒抓到，不要把有的清掉")
        b.put("b", "")
        b.save()
        b = IntroBook(self.dir / "i.json")
        self.assertEqual((b.text("a"), b.source("a"), b.wants("a"), b.wants("b")), ("說明", ("甲站", True), False, False))
        b._all["b"]["tried"] -= 31 * 86400
        self.assertTrue(b.wants("b"), "一個月後再問一次")

    def test_removed_by_the_user_stays_removed(self):
        b = IntroBook(self.dir / "i.json")
        b.put("a", "別部的說明")
        b.remove("a")
        self.assertFalse(b.put("a", "別部的說明"))
        self.assertEqual((b.text("a"), b.wants("a")), ("", False))
        b.allow("a")
        self.assertTrue(b.put("a", "對的說明"), "自己按抓說明就可以")
        b.copy("a", "new")
        b.keep_only({"new"})
        self.assertEqual((b.text("a"), b.text("new")), ("", "對的說明"))


PLUGIN = """
def about(gw, cfg, url):
    from core.parser_engine import About, pick_intro
    r = gw.get(url)
    if r.status_code != 200:
        raise OSError(f"HTTP {r.status_code}")
    n = int(url.rsplit("/", 1)[1])
    return About("" if n == 3 else f"第{n}部的說明", f"{cfg.base_url}/i/{n}/1.jpg")
"""


class IntroCase(ManageCase):
    def setUp(self):
        super().setUp()
        with open(self.dir / "plugins" / "fakeplug.py", "a", encoding="utf-8") as f:
            f.write(textwrap.dedent(PLUGIN))
        self.site.comics = {1: 3, 2: 5, 3: 1}

    def find(self, *todo, sites=None, pause=0.0):
        cfg = self.w.registry.sites["fake"]
        policy = HttpPolicy(backoff_base=0.01)
        f = IntroFinder([(rid, title, url, cfg if url else None) for rid, title, url in todo], sites or [cfg], policy, self.w.dl.gate_of, pause=pause)
        got = []
        f.found.connect(lambda *a: got.append(a))
        f.start()
        self.pump(f.isFinished)
        f.wait()
        return got


class IntroFinderTest(IntroCase):
    def test_own_site_first_then_exact_title(self):
        self.site.search = {"龙珠": [(2, "龍珠超"), (1, "龍珠")], "漫画三": [(2, "漫畫三")]}
        self.assertEqual(self.find(("u1", "隨便", self.url(1)), ("d2", "龙珠", ""), ("d4", "找不到的", "")), [
            ("u1", "第1部的說明", "假站", False), ("d2", "第1部的說明", "假站", True), ("d4", "", "", False)])

    def test_similar_title_is_not_enough(self):
        self.site.search = {"龙珠": [(2, "龍珠超")]}
        self.assertEqual(self.find(("d", "龍珠", "")), [("d", "", "", False)])

    def test_dead_site_is_left_alone_and_not_remembered_as_empty(self):
        self.site.comics = dict.fromkeys(range(1, 9), 500)
        self.assertEqual(self.find(*((f"u{n}", "a", self.url(n)) for n in range(1, 9))), [])
        self.assertLessEqual(len(set(self.site.listed)), 3, "連續 3 部失敗就不再敲門")

    def test_quiet_sites_and_traditional_first(self):
        def site(key, **kw):
            return SiteConfig.from_dict(key, {"name": key, "image_plugin": "fakeplug", **kw})
        with mock.patch("core.intros.is_simplified", lambda c: c.key == "simp"):
            f = IntroFinder([], [site("slow", page_interval=10), site("simp"), site("trad")], HttpPolicy(), None)
        self.assertEqual([c.key for c in f.sites], ["trad", "simp", "slow"])


class IntroPageTest(IntroCase):
    def test_new_comic_gets_its_summary_with_the_cover(self):
        w = self.w
        self.parse(1)
        self.pump(lambda: w.hero.intro.text() == "第1部的說明")
        self.assertFalse(w.hero.intro.isHidden())
        self.assertEqual(w.intros.source(self.url(1)), ("假站", False))
        self.assertEqual(self.site.listed.count(1), 2, "章節一次、封面和說明一次")
        self.parse(3)
        self.assertTrue(w.hero.intro.isHidden(), "沒有說明的不留空位，也不會留著上一部的")

    def test_everything_on_the_shelf_gets_one_in_the_background(self):
        w = self.w
        self.site.search = {"漫画2": [(2, "漫畫2")]}
        for name in ("漫畫2", "沒人知道的"):
            (self.dir / "Comic" / name / "001").mkdir(parents=True)
            (self.dir / "Comic" / name / "001" / "001.jpg").write_bytes(JPG)
        w.shelf.add({"title": "甲", "url": self.url(1), "path": "", "time": "2"})
        w._add_folders([self.dir / "Comic" / "漫畫2", self.dir / "Comic" / "沒人知道的"])
        with mock.patch("core.by_name.PAUSE", 0.0):
            w._find_intros()
            self.pump(lambda: w._intro_finder is None)
        ids = {r["title"]: r.get("url") or r["path"] for r in w.shelf.all()}
        self.assertEqual([w.intros.text(ids[t]) for t in ("甲", "漫畫2", "沒人知道的")], ["第1部的說明", "第2部的說明", ""])
        self.assertEqual(w.intros.source(ids["漫畫2"]), ("假站", True))
        self.assertEqual(w.shelf.get(ids["漫畫2"])["url"], "", "只借說明，不會自己幫它換網站")
        n = self.site.requests
        w._find_intros()
        self.assertIsNone(w._intro_finder, "找過的不再找")
        self.assertEqual(self.site.requests, n)
        self.assertIn("第2部的說明", w.shelf_wall.tip(w.shelf.get(ids["漫畫2"])))

    def test_dialog_remove_and_get_again(self):
        w = self.w
        rec = {"title": "甲", "url": self.url(1), "path": "", "time": "2"}
        w.shelf.add(rec)
        w.intros.put(self.url(1), "別部的", "假站", True)

        def answer(what):
            return mock.patch.object(IntroDialog, "exec", lambda d: d._leave(what))
        with answer("remove"):
            w._show_intro(rec)
        self.assertEqual((w.intros.text(self.url(1)), w.intros.wants(self.url(1))), ("", False))
        self.assertIn("抓說明", [t for t, _ in w._shelf_menu(rec)])
        w._show_intro(rec)                              # 沒有說明時，選單的「抓說明」
        self.pump(lambda: w._intro_finder is None)
        self.assertEqual(w.intros.text(self.url(1)), "第1部的說明")
        self.assertEqual(w.toast.words.text(), "說明抓好了")
        with answer("again"):
            w._show_intro(rec)
        self.pump(lambda: w._intro_finder is None)
        self.assertEqual(w.intros.text(self.url(1)), "第1部的說明")

    def test_summary_follows_a_switch(self):
        w = self.w
        rec = {"title": "漫畫1", "url": self.url(1), "path": str(self.comic), "time": "2"}
        w.shelf.add(rec)
        w.intros.put(self.url(1), "說明", "假站")
        w._apply_source(rec, {"url": self.url(2), "cfg": w.registry.sites["fake"], "chapters": []})
        self.assertEqual(w.intros.text(self.url(2)), "說明")

    def test_closing_while_looking(self):
        w = self.w
        w.shelf.add({"title": "甲", "url": self.url(1), "path": "", "time": "2"})
        w.shelf.add({"title": "乙", "url": self.url(2), "path": "", "time": "1"})
        with mock.patch("core.by_name.PAUSE", 60):
            w._find_intros()
            self.pump(lambda: w.intros.text(self.url(1)))
            w.close()
        self.assertFalse(w.still_busy())

    def test_tip_is_plain_text(self):
        self.assertEqual(tip("<b>", ""), "&lt;b&gt;")
        self.assertIn("&lt;script&gt;", tip("a", "<script>"))
        self.assertLess(len(tip("a", "字" * 5000)), 400)


class PageIntervalTest(ManageCase):
    def test_site_file_controls_every_page(self):
        w = self.w
        w.registry.sites["fake"].page_interval = 0.5
        self.parse(1)
        self.select("第1話", "第2話")
        w._on_download()
        self.finish()
        pages = [t for t, p in self.site.times if p.startswith("/c/")]
        self.assertGreater(pages[1] - pages[0], 0.45)
        self.assertEqual(len(self.pages()), 10)


del ManageCase, IntroCase
if __name__ == "__main__":
    unittest.main()
