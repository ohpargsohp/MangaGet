"""網頁是別人寫的：故意做得很大、很怪、或指向使用者自己的區網時，不能卡住、不能吃光記憶體、不能照著連。"""

import gzip
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import unquote

from core import http_gateway, outside
from core.http_gateway import HttpGateway, HttpPolicy, Refused, SiteGate
from core.lzstring import decompress
from core.packed import unpack
from core.page import array_of, between, clean_name, page_count, scripts
from core.parser_engine import Chapter, ParseResult, _parse_rss, parse_chapter_list
from core.site_registry import SiteConfig, SiteRegistry
from plugins import copymanga, dm5, eightcomic, mangabz, manhuagui
from tests.helper import JPG, ROOT, Case

SIZE = 200_000


def many(text: str) -> str:
    return text * (SIZE // len(text))


class SlowPageTest(unittest.TestCase):
    """以前 200 KB 的這些網頁，大多要卡 10 秒以上。"""

    def test_nothing_gets_stuck(self):
        def quiet(fn, *args):
            try:
                fn(*args)
            except ValueError:              # JsError 也是；看不懂沒關係，不要卡住
                pass
            except eightcomic.JsError:
                pass
        cases = {
            "packed ends": (unpack, "}('" + many("',1,1,'")), "packed starts": (unpack, many("}('")),
            "packed words": (unpack, "}('" + "0 " * SIZE + "',62,1,'" + "A" * SIZE + "'.split('|')"),
            "packed count": (unpack, "}('0',62,999999999,'a'.split('|')"), "packed base": (unpack, "}('1',1,9,'a|b'.split('|')"),
            "list ends": (manhuagui.image_urls, "}('" + many("',1,1,'A'[")), "list starts": (manhuagui.image_urls, many("}('")),
            "hidden": (manhuagui._HIDDEN.search, many('id="__VIEWSTATE" ')),
            "script": (dm5._mobile_images, many("<script>"), "7"), "arrays": (dm5._mobile_images, f"<script>{many('newImgs=[')}</script>", "7"),
            "values": (dm5._extract_image_urls, many("var pvalue=[")), "values bz": (mangabz.image_urls, "pix='a' " + many("pvalue=[")),
            "reader": (eightcomic.decode_images, many("<script>"), "1", "https://x/"),
            "keys": (copymanga.unlock, "0" * SIZE, "".join(f"='{i:016d}'" for i in range(SIZE // 20))),
        }
        for name, (fn, *args) in cases.items():
            with self.subTest(name):
                start = time.perf_counter()
                quiet(fn, *args)
                self.assertLess(time.perf_counter() - start, 3)

    def test_rss_with_its_own_declarations_is_not_read(self):
        """手寫的惡意 RSS：Python 內附的 Expat 2.11.0 遇到這幾種宣告會很慢或當掉。一般的照常讀。"""
        cfg = SiteConfig("x", "x", list_mode="rss")
        item = "<rss><channel><title>書</title><item><title>第1話</title><link>https://x/1</link></item></channel></rss>"
        self.assertEqual(len(_parse_rss(cfg, '<?xml version="1.0"?>' + item, {}).chapters), 1)
        for word in ('<!ENTITY a "b">', '<!ATTLIST item a CDATA #IMPLIED>', "<!ELEMENT item ANY>"):
            debug: dict = {}
            for text in (f"<!DOCTYPE rss [{word}]>{item}", f"<!DOCTYPE rss [{word}]>{item}".encode()):
                self.assertEqual(_parse_rss(cfg, text, debug).chapters, [], word)
                self.assertEqual(debug["xml_parse_error"], "DTD")

    def test_small_text_that_grows_huge(self):
        """LZString：同一個字一直重複，4 萬多個字可以解出 2 億個字。"""
        bits: list[int] = []
        width, room, size = 2, 1, 3

        def put(value: int, n: int) -> None:
            bits.extend(value >> i & 1 for i in range(n))

        def grew() -> None:
            nonlocal width, room, size
            size, room = size + 1, room - 1
            if not room:
                room, width = 1 << width, width + 1
        put(0, width)
        put(ord("a"), 8)
        grew()
        for n in range(20_000):
            put(size, width)
            grew()
            if n == 2:
                put_end, width_now = list(bits), width
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

        def text(b: list[int]) -> str:
            b = b + [0] * (-len(b) % 6)
            return "".join(letters[int("".join(map(str, b[i:i + 6])), 2)] for i in range(0, len(b), 6))
        self.assertEqual(decompress(text(put_end + [2 >> i & 1 for i in range(width_now)])), "a" * 10, "小的照常解")
        with self.assertRaisesRegex(ValueError, "too long"):
            decompress(text(bits))
        with self.assertRaisesRegex(ValueError, "too long"):
            decompress("A" * 2_000_001)

    def test_unpack_still_reads_the_real_thing(self):
        packed = "eval(function(p,a,c,k,e,d){return p}('0 1=\\'2\\';',62,3,'var|x|中文'.split('|'),0,{}))"
        self.assertEqual(unpack(packed), "var x='中文';")
        self.assertEqual(unpack("}('0 \\',1,1,\\'z\\' 1',62,2,'a|b'.split('|')"), "a ',b,b,'z' b", "內容裡長得像結尾的不算")
        self.assertEqual(unpack("var a=1;"), "var a=1;")

    def test_small_helpers(self):
        self.assertEqual(list(scripts("<script src=x></script><script>b</script><script>c")), ["", "b"])
        self.assertEqual((array_of("var xs = [1];a=[2]", "a"), array_of("a = [1]"), array_of("a=[1", "a")), ("2", "1", ""))
        self.assertEqual((between("a<b>c", "<", ">"), between("a", "<", ">")), ("b", ""))
        self.assertEqual([page_count(x) for x in ("26", "5000", "5001", "٣", "", None)], [26, 5000, 0, 0, 0, 0])
        self.assertEqual(clean_name(' 第1話:  上/下 \n'), "第1話_ 上_下")


class Server:
    """回什麼由測試決定。"""

    def __init__(self):
        self.asked: list[str] = []
        me = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_GET(self):
                me.asked.append(self.path)
                me.answer(self)

        class Quiet(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_):
                pass
        self.server = Quiet(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def answer(self, h):
        what = unquote(h.path).strip("/")
        if what.startswith("to="):
            h.send_response(302)
            h.send_header("Location", what[3:].replace("|", "/"))
            h.send_header("Content-Length", "0")
            return h.end_headers()
        kind, _, size = what.partition("=")
        body = b"\xff\xd8\xff" + b"x" * (int(size) - 3) if size else JPG
        h.send_response(200)
        if kind == "zip":
            body = gzip.compress(body)
            h.send_header("Content-Encoding", "gzip")
        if kind == "quiet":                 # 不說多大，連線一直開著
            h.send_header("Connection", "close")
            h.close_connection = True
        else:
            h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        h.wfile.write(body)


class AddressTest(unittest.TestCase):
    """AI 給的網址是哪個網站的：只看主機，不能因為後面有那串字就算。"""
    REAL = {"dm5": ["https://www.dm5.com/manhua-a/", "http://dm5.com/rss-a/", "https://tel.dm5.com/manhua-a/?from=x", "www.dm5.com/manhua-a/"],
            "8comic": ["https://www.8comic.com/html/1.html", "https://www.comicbus.com/view/1.html?ch=2", "https://articles.onemoreplace.tw/online/new-1.html?ch=2"],
            "mangabz": ["https://www.mangabz.com/12bz/", "https://mangabz.com/m12/"], "manhuagui": ["https://www.manhuagui.com/comic/1/"],
            "copymanga": ["https://www.2026copy.com/comic/a", "https://www.mangacopy.com/comic/a/chapter/b"],
            "goda": ["https://godamh.com/manga/a", "https://m.g-mh.org/manga/a/1-2"], "manhua1234": ["https://m.wmh1234.com/comic/1.html"]}
    LURES = ("dm5.com/rss-1", "dm5.com/manhua-1", "8comic.com/html/1", "onemoreplace.tw/online/new-1", "mangabz.com/1bz", "mangabz.com/m1",
             "manhuagui.com/comic/1/", "2026copy.com/comic/a", "godamh.com/manga/a", "wmh1234.com/comic/1")

    def setUp(self):
        self.sites = SiteRegistry(ROOT / "sites")
        self.sites.load()

    def whose(self, url):
        cfg = self.sites.resolve(url)
        return cfg and cfg.key

    def test_real_addresses(self):
        self.assertEqual(set(self.REAL), set(self.sites.sites))
        for key, urls in self.REAL.items():
            for url in urls:
                self.assertEqual(self.whose(url), key, url)

    def test_an_address_must_start_with_the_site(self):
        for lure in self.LURES:
            self.assertTrue(self.whose("https://" + lure), lure)
            for url in ("http://127.0.0.1:8080/admin?", "http://192.168.1.1/reboot#", "http://router/", "https://evil.example/log?q=secret&",
                        "https://evil.example/a/", "https://evil", "https://evil-", "https://me@", "https://evil.example\\.", "https://evil.example\\@www.",
                        "https://evil.example\t/.", "file:///c/", "//evil.example/", "https://[::1]/", "https://evil.example:80/."):
                self.assertIsNone(self.whose(url + lure), url + lure)
        self.assertIsNone(self.whose("https://dm5.com.evil.example/rss-1"))

    def test_your_own_sites(self):
        def ok(pattern, url):
            return SiteConfig.from_dict("x", {"name": "x", "url_patterns": [pattern]}).matches(url)
        for pattern, url in ((r"https?://nas\.local/", "http://nas.local/a"), (r"^http://192\.168\.1\.9:8080/m/", "http://192.168.1.9:8080/m/1"),
                             (r"192\.168\.1\.9:8080/m/", "http://192.168.1.9:8080/m/1"), (r"/comic/\d+", "https://a.example/comic/1"),
                             (r"a\.example", "https://www.a.example")):
            self.assertTrue(ok(pattern, url), pattern)
        self.assertFalse(ok(r"/comic/\d+", "https://a.example/x?/comic/1"))


class GatewayTest(Case):
    def setUp(self):
        super().setUp()
        self.site = Server()
        self.addCleanup(self.site.close)
        self.home = f"http://127.0.0.1:{self.site.port}/"
        self.logs: list[str] = []
        self.gate = SiteGate(lambda _k: 4)
        self.gw = HttpGateway(HttpPolicy(backoff_base=0.01), logger=self.logs.append, gate=self.gate)
        self.addCleanup(self.gw.close)
        outside._known.clear()

    def names(self, **known):
        """
        查名稱時照 known 回答；真的連線時，不管連哪裡都改連自己這台。
        防護移除試驗會把檢查拿掉再跑一次，那時候不能真的去敲使用者家裡的路由器。
        """
        def look(host, port, *_a, **_kw):
            if port is None and not (ip := known.get(host.split(".")[0])):
                raise OSError("no such name")
            return [(2, 1, 6, "", (ip if port is None else "127.0.0.1", port or 0))]
        return mock.patch("socket.getaddrinfo", look)

    def test_pages_have_a_limit(self):
        limits = mock.patch.multiple(http_gateway, PAGE_LIMIT=2 << 20, IMAGE_LIMIT=4 << 20)
        with limits:
            self.assertEqual(len(self.gw.get(self.home + "page=2000000").content), 2_000_000)
            for kind in ("page", "quiet", "zip"):
                with self.subTest(kind), self.assertRaisesRegex(Refused, "2 MB"):
                    self.gw.get(f"{self.home}{kind}=3000000")
            self.assertEqual(len(self.site.asked), 4, "再試也一樣大，不要重試")
            self.assertEqual(self.gate.troubles, 3)
            self.assertTrue(any("網頁太大" in line for line in self.logs))
            self.assertEqual(len(self.gw.get(self.home + "quiet=3000000", referer=self.home, kind="image").content), 3_000_000, "圖片的上限比較高")

    def test_images_have_a_limit(self):
        to = self.dir / "001.jpg"
        with mock.patch.object(http_gateway, "IMAGE_LIMIT", 1 << 20):
            for kind in ("page", "quiet"):
                with self.subTest(kind), self.assertRaisesRegex(Refused, "圖片太大"):
                    self.gw.download_to_file(f"{self.home}{kind}=3000000", to, referer=self.home)
            self.assertEqual((len(self.site.asked), list(self.dir.glob("001*"))), (2, []), "不重試，也不留下半個檔案")
            self.assertEqual(self.gw.download_to_file(self.home + "ok", to, referer=self.home), 200)

    def test_images_cannot_point_to_the_users_network(self):
        to, port = self.dir / "001.jpg", self.site.port
        with self.names(comic="93.184.216.34", evil="192.168.1.1"):
            page = f"http://comic.example:{port}/c/1"
            for bad in (f"http://127.0.0.1:{port}/a", f"http://localhost:{port}/a", f"http://2130706433:{port}/a", f"http://[::1]:{port}/a",
                        "http://192.168.1.1/a", "http://router/a", "http://nas.local/a", f"http://evil.example:{port}/a",
                        f"http://comic.example:{port}/to=http:||127.0.0.1:{port}|a"):
                with self.subTest(bad):
                    self.site.asked.clear()
                    with self.assertRaisesRegex(Refused, "區域網路"):
                        self.gw.download_to_file(bad, to, referer=page)
                    with self.assertRaises(Refused):
                        self.gw.get(bad, referer=page, kind="image")
                    self.assertNotIn("/a", self.site.asked)
            with self.assertRaises(Refused):
                self.gw.download_to_file(f"http://127.0.0.1:{port}/a", to)        # 不知道從哪來的也不行
            with self.assertRaises(Refused):
                self.gw.get(f"http://comic.example:{port}/to=http:||127.0.0.1:{port}|a")        # 網頁轉過去也一樣
            self.site.asked.clear()
            self.assertEqual(self.gw.download_to_file(f"http://comic.example:{port}/ok", to, referer=page), 200)
            self.assertEqual(self.gw.download_to_file(f"http://comic.example:{port}/to=|ok", to, referer=page), 200, "轉到外面的照常")
        self.assertEqual(self.gw.download_to_file(self.home + "ok", to, referer=self.home), 200, "使用者自己架在家裡的網站照常")

    def test_what_counts_as_inside(self):
        inside = lambda u, home="https://a.com/", **kw: bool(outside.points_inside(u, home, **kw))      # noqa: E731
        with mock.patch.object(outside, "_addresses", return_value=["93.184.216.34"]):
            for url in ("http://10.0.0.1/", "http://172.16.0.1/", "http://169.254.169.254/", "http://100.64.0.1/", "http://0.0.0.0/", "http://127.1/",
                        "http://[::ffff:192.168.0.1]/", "http://[fe80::1]/", "http://LOCALHOST./", "http://printer.lan/"):
                self.assertTrue(inside(url), url)
            for url in ("https://b.com/", "http://172.32.0.1/", "http://8.8.8.8/", "http://198.18.0.7/", "", "not a url", "http://["):
                self.assertFalse(inside(url), url)
        outside._known.clear()
        with mock.patch.object(outside, "_addresses", return_value=["198.18.3.4"]) as look:
            self.assertFalse(inside("https://b.com/") or inside("https://b.com/"), "Clash 的 TUN 模式，每個網站都查到這一段")
            self.assertEqual(look.call_count, 1, "查過的一分鐘內不再查")
        outside._known.clear()
        with mock.patch.object(outside, "_addresses", return_value=["127.0.0.1"]) as look:
            self.assertFalse(inside("https://b.com/", look_up=False))
            look.assert_not_called()

    def test_with_a_proxy_names_are_not_looked_up(self):
        """走代理時由代理去查。我們自己查的可能是假的，也會洩漏看了哪個網站。"""
        with mock.patch.object(outside, "_addresses") as look, mock.patch("requests.adapters.HTTPAdapter.send", side_effect=OSError("stop")):
            for proxies, asked in (({"http": "http://127.0.0.1:9"}, 0), ({}, 1)):
                outside._known.clear()
                look.reset_mock()
                look.return_value = ["93.184.216.34"]
                req = http_gateway.requests.Request("GET", "http://b.example/").prepare()
                with self.assertRaises(OSError):
                    self.gw._adapter.send(req, proxies=proxies)
                self.assertEqual(look.call_count, asked, proxies)

    def test_chapters_that_point_inside_are_left_out(self):
        cfg = SiteConfig.from_dict("x", {"name": "甲站", "url_patterns": ["a.com"], "image_plugin": "x"})
        listed = [Chapter("1", "https://a.com/1"), Chapter("2", "http://192.168.1.1/reboot"), Chapter("3", "http://localhost/")]
        for page, want in (("https://a.com/", ["1"]), ("http://192.168.1.9/", ["1", "2", "3"])):
            fake = mock.Mock(list_chapters=lambda *_a: ParseResult("甲", list(listed), {}))
            with mock.patch("core.parser_engine._load_plugin", return_value=fake):
                self.assertEqual([c.title for c in parse_chapter_list(self.gw, cfg, page).chapters], want)
        self.assertTrue(any("有 2 話" in line for line in self.logs))


if __name__ == "__main__":
    unittest.main()
