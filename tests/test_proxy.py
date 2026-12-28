"""代理：走對路、壞了不會偷偷直連、位址和密碼不外流。用本機假代理和假網站，manga.test 只有代理認得。"""

import base64
import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

import requests
from PySide6.QtCore import Qt

from tests.helper import Case, FakeSite, qt_app
from core import health, net, proxy, secret, speedtest
from core.download_manager import DownloadManager, SiteSpeed, TaskState
from core.http_gateway import HttpGateway, HttpPolicy
from core.parser_engine import Chapter
from core.proxy import DIRECT, FOLLOW, GITHUB, MOST, NONE, OWN, SAME, SYSTEM, Proxy, ProxyBook, ProxyTrouble, Route, parse, parse_many
from core.proxy_diary import Diary
from core.site_registry import SiteConfig

WORD = "s3cret:pa/ss@word"


class HttpProxy:
    """HTTP 代理：不管要去哪，都送到假網站。word：要帳密。asked 是有人要去的主機。"""

    def __init__(self, site: FakeSite, word: tuple[str, str] | None = None, port: int = 0):
        self.asked, box = [], self
        need = "Basic " + base64.b64encode(":".join(word).encode()).decode() if word else None

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def no(self):
                if need and self.headers.get("Proxy-Authorization") != need:
                    self.send_response(407)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return True
                return False

            def do_GET(self):
                if self.no():
                    return
                u = urlsplit(self.path)
                box.asked.append(u.hostname)
                c = http.client.HTTPConnection("127.0.0.1", site.server.server_port, timeout=20)
                c.request("GET", u.path)
                r = c.getresponse()
                body = r.read()
                self.send_response(r.status)
                for k in ("Content-Type", "Retry-After"):
                    if r.headers.get(k):
                        self.send_header(k, r.headers[k])
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                c.close()

            def do_CONNECT(self):
                if not self.no():
                    box.asked.append(self.path.rsplit(":", 1)[0])
                    self.send_response(200 if self.path.startswith("good") else 502)
                    self.end_headers()
                self.close_connection = True
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads, self.server.handle_error = True, lambda *_: None
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class SocksProxy:
    """SOCKS5 代理，只認得網域名稱：對方自己先查好位址再來的話，asked 會看得出來。"""

    def __init__(self, site: FakeSite, word: tuple[str, str] | None = None, refuse: bool = False):
        self.site, self.word, self.refuse, self.asked = site, word, refuse, []
        self.s = socket.create_server(("127.0.0.1", 0))
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c = self.s.accept()[0]
            except OSError:
                return
            threading.Thread(target=self.talk, args=(c,), daemon=True).start()

    def talk(self, c):
        f = c.makefile("rb")
        try:
            ways = f.read(f.read(2)[1])
            if self.word:
                if 2 not in ways:
                    return c.sendall(b"\x05\xff")
                c.sendall(b"\x05\x02")
                f.read(1)
                got = [f.read(f.read(1)[0]).decode() for _ in range(2)]
                ok = tuple(got) == self.word
                c.sendall(b"\x01\x00" if ok else b"\x01\x01")
                if not ok:
                    return None
            else:
                c.sendall(b"\x05\x00")
            kind = f.read(4)[3]
            host = f.read(f.read(1)[0]).decode() if kind == 3 else socket.inet_ntoa(f.read(4))
            f.read(2)
            self.asked.append((kind, host))
            c.sendall(bytes([5, 5 if self.refuse else 0, 0, 1, 0, 0, 0, 0, 0, 0]))
            if self.refuse:
                return None
            up = socket.create_connection(("127.0.0.1", self.site.server.server_port))
            threading.Thread(target=self.pipe, args=(up, c), daemon=True).start()
            while data := f.read1(65536):
                up.sendall(data)
            up.close()
        except (OSError, IndexError):
            pass
        finally:
            c.close()
        return None

    @staticmethod
    def pipe(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass

    def close(self):
        self.s.close()


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


class BookTest(unittest.TestCase):
    def test_nothing_saved_is_like_before(self):
        for saved in (None, {}, [], "x", {"list": 3, "all": 5, "sites": []}, {"all": "沒有這個", "sites": {"dm5": "沒有這個"}}):
            b = ProxyBook(saved)
            self.assertEqual((b.list, b.all, b.sites), ([], SYSTEM, {}))
            self.assertIs(b.route("dm5"), FOLLOW)
        self.assertEqual(FOLLOW.args(), {}, "跟著系統：什麼都不改")

    def test_whole_and_one_site(self):
        b = ProxyBook()
        p, q = b.put("家", "socks5", "a", 1), b.put("公司", "http", "b", 2)
        b.arrange("", [p.id])
        self.assertEqual([b.route(k).proxy for k in ("dm5", GITHUB)], [p, p], "沒另外選的跟整體一樣")
        b.arrange("dm5", [q.id])
        b.pick("x", NONE)
        self.assertEqual((b.route("dm5").proxy, b.route("x"), b.route("y").proxy), (q, DIRECT, p))
        again = ProxyBook(json.loads(json.dumps(b.dump())))
        self.assertEqual((again.list, again.choices()), (b.list, b.choices()))
        b.pick("dm5", SAME)
        self.assertEqual((b.choice("dm5"), b.route("dm5").proxy), (SAME, p))
        for key, wrong in (("", SAME), ("dm5", SYSTEM), ("dm5", "沒有")):
            with self.assertRaises(ValueError):
                b.pick(key, wrong)
        for wrong in ([], ["沒有"]):
            with self.assertRaises(ValueError):
                b.arrange("dm5", wrong)

    def test_order(self):
        b = ProxyBook()
        ids = [b.put(n, "http", n, 1).id for n in "甲乙丙"]
        b.pick("", OWN)
        self.assertEqual(b.line(), ids, "第一次選：清單的全部排進去，第一個是主要的，其他備援")
        b.pick("dm5", OWN)
        self.assertEqual(b.line("dm5"), ids, "抄整體的")
        b.arrange("dm5", [ids[2], ids[0]])
        self.assertEqual((b.route("dm5").proxy.name, b.route("x").proxy.name, b.used_by(ids[0])), ("丙", "甲", [("", 1), ("dm5", 2)]))
        new = b.put("丁", "http", "d", 1).id
        self.assertEqual((b.line(), b.line("dm5")), ([*ids, new], [ids[2], ids[0]]), "新的排在整體的最後；自己排過的網站不動")
        kept = b.choices()
        b.pick("dm5", SAME)
        b.pick("", NONE)
        b.load_choices(kept)
        self.assertEqual(b.choices(), kept, "可以復原")

    def test_v50_settings_move_over(self):
        """v48～v50：一個代理綁一個備用。"""
        rows = [{"id": i, "name": i, "kind": "http", "host": i, "port": 1, "user": "", "password": ""} | ({"backup": "b"} if i == "a" else {}) for i in "abc"]
        b = ProxyBook({"list": rows, "all": "a", "sites": {"dm5": "c", "x": NONE}})
        self.assertEqual((b.line(), b.line("dm5"), b.choice("x")), (["a", "b"], ["c"], NONE))

    def test_old_version_can_read_it(self):
        """更新失敗會退回舊版。舊版只認得 all、sites、backup 這幾欄的字串，讀不懂就會變成直接連，甚至打不開。"""
        b = ProxyBook()
        ids = [b.put(n, "http", n, 1).id for n in "甲乙丙"]
        b.arrange("", ids)
        b.arrange("dm5", [ids[2], ids[1]])
        b.pick("x", NONE)
        d = b.dump()
        self.assertEqual((d["all"], d["sites"]), (ids[0], {"dm5": ids[2], "x": NONE}))
        self.assertEqual([r.get("backup") for r in d["list"]], [ids[1], None, ids[1]])
        d["sites"]["dm5"] = ids[0]                      # 在舊版改過，再更新回來：聽舊版改的
        self.assertEqual(ProxyBook(d).line("dm5"), [ids[0], ids[1]])

    def test_delete_and_edit(self):
        b = ProxyBook()
        p, q = b.put("家", "http", "a", 1, "me", WORD), b.put("公司", "http", "c", 1)
        b.arrange("", [p.id, q.id])
        b.arrange("dm5", [p.id])
        b.put("新家", "socks5", "b", 2, "me", None, p.id)
        self.assertEqual((len(b.list), b.route("dm5").proxy.password, b.route("dm5").proxy.name), (2, WORD, "新家"), "沒改密碼就留著")
        b.drop(p.id)
        self.assertEqual((b.line(), b.choice("dm5")), ([q.id], SAME), "整體還有別的就往前遞補；只有它的，改回跟整體一樣")
        b.drop(q.id)
        self.assertEqual((b.list, b.all, b.sites, b.order), ([], SYSTEM, {}, {}))

    def test_password_is_not_shown(self):
        b = ProxyBook()
        p = b.put("", "http", "10.9.8.7", 1, "me", WORD)
        self.assertNotIn(WORD, repr(p))
        self.assertNotIn("10.9.8.7", p.name, "沒取名字也不能拿位址當名字：名字會寫進日誌、給 AI 看")
        if secret.CAN_LOCK:
            self.assertNotIn(WORD, json.dumps(b.dump()))
        with mock.patch("core.secret.unlock", return_value=None):
            lost = ProxyBook(b.dump()).list[0]
        self.assertEqual((lost.lost, lost.password), (True, ""), "換了電腦打不開，要說")

    def test_paste(self):
        self.assertEqual(parse("socks5://me:p%40ss@1.2.3.4:1080"), {"kind": "socks5", "host": "1.2.3.4", "port": 1080, "user": "me", "password": "p@ss"})
        self.assertEqual(parse("127.0.0.1:7890"), {"host": "127.0.0.1", "port": 7890})
        self.assertEqual(parse("a:99999999"), {})
        self.assertTrue(proxy.Proxy("1", "n", "socks5", "h", 1).url().startswith("socks5h://"), "網址要由代理去查")

    def test_import_lines(self):
        got = parse_many("""# 我的
http://u:p%40x@1.2.3.4:8080 # 日本
socks5h://h.example:1080
5.6.7.8:3128
5.6.7.8:3128:me:pa:s#s
me:pw@9.9.9.9:80

vmess://abc
這行看不懂 s3cret
1.2.3.4
ftp://1.2.3.4:21
""", "socks5")
        self.assertEqual([(i["kind"], i["host"], i["port"], i["user"], i["password"], i["name"]) for i in got.items], [
            ("http", "1.2.3.4", 8080, "u", "p@x", "日本"), ("socks5", "h.example", 1080, "", "", ""), ("socks5", "5.6.7.8", 3128, "", "", ""),
            ("socks5", "5.6.7.8", 3128, "me", "pa:s#s", ""), ("socks5", "9.9.9.9", 80, "me", "pw", "")])
        self.assertEqual((got.bad, got.other), ([9, 10, 11], 1))
        for word in ("s3cret", "pa:s#s", "p@x"):
            self.assertNotIn(word, repr(got), "印出來也不能有密碼")

    def test_import_clash(self):
        got = parse_many("mixed-port: 7890\nproxies:\n  - {name: a, type: vmess, server: x, port: 1}\n  - {name: 公司, type: socks5, server: h, port: 1080, username: u, password: 123}\n  - 壞的\n")
        self.assertEqual([(i["name"], i["kind"], i["host"], i["port"], i["password"]) for i in got.items],
                         [("Clash", "http", "127.0.0.1", 7890, ""), ("公司", "socks5", "h", 1080, "123")], "先加 Clash 在這台電腦上開的那一個")
        self.assertEqual((got.other, got.clash), (2, True))
        for odd in ("port: [", "proxies: 5", "port: 99999999", "socks-port: 1080\n"):
            parse_many(odd)             # 怪檔案不能讓程式停掉

    def test_import_skips_the_too_long(self):
        long = "p" * 128
        got = parse_many(f"socks5://me:{long}@1.1.1.1:1\nhttp://me:{long}@1.1.1.1:2\n1.1.1.1:3:me:{long}\n1.1.1.1:4", "socks5")
        self.assertEqual(([i["port"] for i in got.items], got.long, got.bad), ([2, 4], 2, []))
        got = parse_many(f"proxies:\n  - {{name: a, type: socks5, server: h, port: 5, username: u, password: {long}}}\n")
        self.assertEqual((got.items, got.long), ([], 1))

    def test_import_adds_only_new_ones(self):
        b = ProxyBook()
        old = b.put("原本的", "http", "Host.example", 80, "me", WORD)
        b.arrange("", [old.id])
        n = b.add_many(parse_many("http://me:other@host.example:80 # 換了名稱\nhost.example:80\nhost.example:80\n1.1.1.1:1").items)
        self.assertEqual((n, len(b.list), b.get(old.id)), (2, 3, old), "重複的不加，原本的不動")
        self.assertEqual(len(b.line()), 3, "整體是照順序用的，新的排在後面備援")
        self.assertEqual(len({p.name for p in b.list}), 3)
        self.assertFalse(any("1.1.1.1" in p.name or "example" in p.name for p in b.list), "沒取名字不能拿位址當名字")
        b.add_many([{"kind": "http", "host": f"h{i}", "port": 1} for i in range(200)])
        self.assertEqual(len(b.list), MOST)


class WayTest(Case):
    """真的抓：走哪條路、壞了怎麼辦。"""

    def setUp(self):
        super().setUp()
        qt_app()
        self.site, self.logs, self.book = FakeSite(), [], ProxyBook()
        self.addCleanup(self.site.close)
        self.dl = DownloadManager(HttpGateway(HttpPolicy(backoff_base=0.01, timeout=5), logger=self.logs.append))
        self.dl.signals.log.connect(self.logs.append, Qt.DirectConnection)
        self.dl.default_speed = SiteSpeed(images=3, rest=0)
        self.dl.route_of = self.book.route
        self.cfg = SiteConfig.from_dict("fake", {"name": "假站", "url_patterns": ["127", "manga"]})
        self.site.url = "http://manga.test"             # 直接連的話查不到

    def use(self, kind, port, **word):
        p = self.book.put("我的", kind, "127.0.0.1", port, **word)
        self.book.arrange("fake", [p.id])
        return p

    def start(self, *chapters):
        t = self.dl.add_task(self.cfg, "測試", [Chapter(f"{n}話", f"http://manga.test/c/{n}") for n in chapters], self.dir)
        self.dl.start_task(t)
        self.addCleanup(self.dl.stop_task, t)       # 沒過的時候，別讓它一直等下去，連累後面的
        return t

    def end(self, t):
        self.assertTrue(self.dl.pool.waitForDone(30000), "任務沒有結束")
        text = "\n".join([*self.logs, t.text()])
        for word in (WORD, "s3cret"):
            self.assertNotIn(word, text)
        return t

    def test_http(self):
        fake = HttpProxy(self.site, ("me", WORD))
        self.addCleanup(fake.close)
        self.use("http", fake.port, user="me", password=WORD)
        self.assertEqual(self.end(self.start(1, 2)).state, TaskState.DONE)
        self.assertEqual(len(fake.asked), self.site.requests, "網頁和圖片都要走代理")

    def test_socks(self):
        for word in (None, ("me", WORD)):
            fake = SocksProxy(self.site, word)
            self.addCleanup(fake.close)
            self.use("socks5", fake.port, **({"user": "me", "password": WORD} if word else {}))
            self.assertEqual(self.end(self.start(1 if word else 2)).state, TaskState.DONE)
            self.assertEqual({k for k, _ in fake.asked}, {3}, "網址要交給代理查")

    def test_wrong_password_stops_and_says_so(self):
        for kind, make in (("http", HttpProxy), ("socks5", SocksProxy)):
            fake = make(self.site, ("me", "right"))
            self.addCleanup(fake.close)
            self.use(kind, fake.port, user="me", password=WORD)
            t = self.end(self.start(1, 2, 3))
            self.assertNotEqual(t.state, TaskState.DONE)
            self.assertIn("帳號或密碼不對", t.text())
        self.assertEqual(self.site.requests, 0)

    def test_sign_in_that_is_not_english(self):
        """帳密有中文或 é 也要送對。網頁、圖片、https、轉址，requests 是分開處理的。"""
        for n, (user, word) in enumerate((("我", "密碼 s3cret:@/%"), ("me", "café-s3cret")), 1):
            for kind, make in (("http", HttpProxy), ("socks5", SocksProxy)):
                fake = make(self.site, (user, word))
                self.addCleanup(fake.close)
                self.use(kind, fake.port, user=user, password=word)
                self.assertEqual(self.end(self.start(n * 2 + (kind == "http"))).state, TaskState.DONE, (kind, word))
            with self.assertRaises(Exception) as got:                   # 最後一個是 SOCKS5，另外開一個 HTTP 的來看 https
                fake = HttpProxy(self.site, (user, word))
                self.addCleanup(fake.close)
                p = Proxy("p", "我的", "http", "127.0.0.1", fake.port, user, word)
                HttpGateway(HttpPolicy(max_retry=1), route=lambda p=p: Route(p)).get("https://bad.test/")
            self.assertNotIsInstance(got.exception, ProxyTrouble, "代理收下帳密了，是它連不到網站")
            self.assertEqual(fake.asked, ["bad.test"])
            moved = requests.Request("GET", "http://manga.test/").prepare()
            requests.Session().rebuild_proxies(moved, Route(p).args()["proxies"])
            self.assertEqual(base64.b64decode(moved.headers["Proxy-Authorization"].split()[1]).decode(), f"{user}:{word}")

    def test_too_long_to_send(self):
        """PySocks 1.7.1 超過 127 個位元組就送錯：剛好 127 要通；多一個就馬上說太長，不要等到逾時、再怪代理沒反應。"""
        fits, over = "u" * 127, "p" * 128
        self.assertTrue(proxy.too_long("socks5", "me", "密" * 43), "中文一個字 3 個位元組，43 個字是 129")
        self.assertFalse(proxy.too_long("socks5", over, ""), "沒有密碼就不會送帳號")
        for user, word in ((fits, WORD), ("me", fits)):
            fake = SocksProxy(self.site, (user, word))
            self.addCleanup(fake.close)
            self.use("socks5", fake.port, user=user, password=word)
            self.assertEqual(self.end(self.start(1 if user == fits else 2)).state, TaskState.DONE)
        chapter = 2
        for kind, make, works in (("http", HttpProxy, True), ("socks5", SocksProxy, False)):
            for user, word in ((fits + "u", WORD), ("me", over)):
                chapter += 1                    # 抓過的不會再連，所以每次都抓不同話
                fake = make(self.site, (user, word))
                self.addCleanup(fake.close)
                p = self.use(kind, fake.port, user=user, password=word)
                start = time.monotonic()
                t = self.end(self.start(chapter))
                self.assertEqual(t.state == TaskState.DONE, works, kind)
                self.assertEqual(Route(p).check() == "long", not works)
                if not works:
                    self.assertLess(time.monotonic() - start, 4)
                    self.assertIn("太長", t.text())
                    self.assertEqual(fake.asked, [])

    def test_errors_never_show_the_address(self):
        """代理壞掉的每一種樣子，錯誤訊息和日誌都不能有它的位址或密碼。會寫進日誌，也會告訴 AI。"""
        held = []

        def server(answer):
            s = socket.create_server(("127.0.0.1", 0))
            self.addCleanup(s.close)

            def serve():
                while True:
                    try:
                        c, _ = s.accept()
                    except OSError:
                        return
                    held.append(c)
                    if answer is not None:
                        c.recv(4096)
                        c.sendall(answer)
                        if not answer.startswith(b"HTTP/1.1 200"):
                            c.close()
            threading.Thread(target=serve, daemon=True).start()
            return s.getsockname()[1]
        kinds = set()
        for answer in (None, b"", b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n", b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n", b"??\r\n\r\n"):
            for kind in ("http", "socks5"):
                for url in ("http://manga.test/x", "https://manga.test/x"):
                    logs, port = [], server(answer)
                    gw = HttpGateway(HttpPolicy(backoff_base=0.01, timeout=0.3, max_retry=2), logger=logs.append)
                    gw.route = lambda k=kind, n=port: Route(Proxy("p", "我的", k, "127.0.0.1", n, "me", WORD))
                    with self.assertRaises(Exception) as bad:
                        gw.get(url).text  # noqa: B018
                    kinds.add(type(bad.exception).__name__)
                    text = f"{bad.exception} {logs}"
                    for word in ("127.0.0.1", str(port), WORD):
                        self.assertNotIn(word, text, (answer, kind, url))
        self.assertIn("ReadTimeout", kinds, "種類不能變，不然不會重試")
        for c in held:
            c.close()

    def test_dead_proxy_waits_and_never_goes_direct(self):
        self.site.url = f"http://127.0.0.1:{self.site.server.server_port}"          # 直接連的話，其實連得到
        port = free_port()
        self.use("http", port)
        with mock.patch("core.net.AGAIN", 0.05), mock.patch("core.net.FRESH", 0.0), \
                mock.patch("core.proxy.NEUTRAL", (("good.test", 443),)), mock.patch("core.proxy.Route.check", self.alive(port)):
            t = self.dl.add_task(self.cfg, "測試", [Chapter("1話", f"{self.site.url}/c/1")], self.dir)
            self.dl.start_task(t)
            end = time.monotonic() + 20
            while "沒反應" not in t.text() and time.monotonic() < end:
                time.sleep(0.02)
            self.assertIn("代理「我的」沒反應", t.text())
            time.sleep(0.3)
            self.assertEqual((t.state, self.site.requests), (TaskState.RUNNING, 0), "代理壞了不能自己改成直接連")
            fake = HttpProxy(self.site, port=port)
            self.addCleanup(fake.close)
            self.assertEqual(self.end(t).state, TaskState.DONE, "代理回來就接著抓")
        self.assertNotIn(str(port), "\n".join(self.logs).replace(self.site.url, ""), "日誌裡不能有代理的位址")

    @staticmethod
    def alive(port):
        def check(_route):
            with socket.socket() as s:
                s.settimeout(0.3)               # Windows 連沒人聽的埠號，要兩秒才肯說不通
                return "ok" if s.connect_ex(("127.0.0.1", port)) == 0 else "dead"
        return check

    def test_changing_the_proxy_while_waiting(self):
        self.use("http", free_port())
        fake = SocksProxy(self.site)
        self.addCleanup(fake.close)
        with mock.patch("core.net.AGAIN", 0.05), mock.patch("core.net.FRESH", 0.0), \
                mock.patch("core.proxy.Route.check", lambda r: "ok" if r.proxy.port == fake.port else "dead"):
            t = self.start(1)
            end = time.monotonic() + 20
            while "沒反應" not in t.text() and time.monotonic() < end:
                time.sleep(0.02)
            self.use("socks5", fake.port)
            self.assertEqual(self.end(t).state, TaskState.DONE)
        self.assertIn("換了一條路走", "\n".join(self.logs))
        self.assertNotIn("恢復了，接著抓", "\n".join(self.logs), "不是代理恢復，是使用者換的")

    def test_changing_to_a_proxy_while_offline(self):
        """直接連不通，在等網路回來；這時改成走代理，要馬上接著抓。v49 以前會一直等。"""
        fake = HttpProxy(self.site)
        self.addCleanup(fake.close)
        with mock.patch("core.net.AGAIN", 0.05), mock.patch("core.net.FRESH", 0.0), mock.patch("core.net.look", lambda: False), \
                mock.patch("core.proxy.Route.check", return_value="ok"):
            self.addCleanup(setattr, net, "_last", (0.0, True))
            t = self.start(1)
            end = time.monotonic() + 20
            while "網路斷了" not in t.text() and time.monotonic() < end:
                time.sleep(0.02)
            self.assertTrue(net.down.is_set())
            self.use("http", fake.port)
            self.assertEqual(self.end(t).state, TaskState.DONE)
        self.assertFalse(net.down.is_set(), "沒有人在等了，畫面不能還寫著網路斷了")
        self.assertIn("換了一條路走", "\n".join(self.logs))

    def test_stop_while_the_proxy_is_dead(self):
        self.use("http", free_port())
        with mock.patch("core.net.AGAIN", 30), mock.patch("core.proxy.Route.check", return_value="dead"):
            t = self.start(1)
            end = time.monotonic() + 20
            while "沒反應" not in t.text() and time.monotonic() < end:
                time.sleep(0.02)
            began = time.monotonic()
            self.dl.stop_task(t)
            self.end(t)
            self.assertLess(time.monotonic() - began, 5)

    def test_site_says_wait_even_after_a_new_proxy(self):
        """網站叫我們等，換一條路也要照樣等。"""
        a, b = HttpProxy(self.site), HttpProxy(self.site)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        self.site.rules[(1, 1)] = ("wait", 2, 1)
        self.use("http", a.port)
        t = self.start(1)
        end = time.monotonic() + 20
        while not any(p == "/i/1/1.jpg" for _, p in self.site.times) and time.monotonic() < end:
            time.sleep(0.005)
        time.sleep(0.1)
        told, n = time.monotonic(), self.site.requests
        self.use("http", b.port)
        time.sleep(1.2)
        self.assertLessEqual(self.site.requests, n + 3, "換了代理就不等了")
        self.assertEqual(self.end(t).state, TaskState.DONE)
        self.assertGreater(time.monotonic() - told, 1.5)

    def test_direct_ignores_the_system_proxy(self):
        site = f"http://127.0.0.1:{self.site.server.server_port}/c/1"
        with mock.patch.dict("os.environ", {"http_proxy": f"http://127.0.0.1:{free_port()}", "no_proxy": "", "NO_PROXY": ""}):
            gw = HttpGateway(HttpPolicy(max_retry=1), route=lambda: DIRECT)
            self.assertEqual(gw.get(site).status_code, 200)
            with self.assertRaises(ProxyTrouble):
                HttpGateway(HttpPolicy(max_retry=1), route=lambda: FOLLOW).get(site)


class FailoverTest(unittest.TestCase):
    """什麼時候換、什麼時候不換。check 的答案照名單給。"""

    def setUp(self):
        self.said = []
        self.book = ProxyBook(tell=lambda what, names: self.said.append((what, *names)))
        self.addCleanup(self.book.close)
        self.ids = [self.book.put(n, "http", n, 1).id for n in ("一", "二", "三")]
        self.book.arrange("", self.ids)
        self.state, self.asked = {"一": "ok", "二": "ok", "三": "ok"}, []
        for p in (mock.patch.object(Route, "check", lambda r: self.look(r.proxy.name)), mock.patch("core.failover.GAP", 0.01),
                  mock.patch("core.failover.JUST", 0.0)):
            p.start()
            self.addCleanup(p.stop)

    def look(self, name):
        self.asked.append(name)
        got = self.state[name]
        return got.pop(0) if isinstance(got, list) else got

    def way(self, key="dm5"):
        return self.book.route(key).proxy.name

    def settle(self, key="dm5"):
        return self.book.route(key).settle(threading.Event())

    def node(self, at):
        return self.book._nodes[self.ids[at]][1]

    def idle(self, key=""):
        self.assertTrue(self.book._routes[key]._idle.wait(5))

    def test_switch_only_after_three_times(self):
        self.state["一"] = ["dead", "dead", "ok"]
        self.assertFalse(self.settle())
        self.assertEqual((self.way(), self.asked, self.said), ("一", ["一"] * 3, []), "一時不通不能換")
        self.assertFalse(self.settle())
        self.assertEqual(len(self.asked), 3, "剛查過是好的，不要一直查")
        self.node(0).fine = 0
        self.state["一"] = "dead"
        self.assertTrue(self.settle())
        self.assertEqual((self.way(), self.said), ("二", [("next", "一")]))

    def test_skips_the_broken_ones(self):
        self.state.update({"一": "dead", "二": "auth"})
        self.assertTrue(self.settle())
        self.assertEqual((self.way(), self.said), ("三", [("next", "一")]), "第二個也壞，直接用第三個")
        self.assertTrue(self.book.down(self.ids[1]))

    def test_every_site_knows_at_once(self):
        """一站發現壞了，別站不用再等、再查一次。"""
        self.book.arrange("dm5", [self.ids[0], self.ids[2]])
        self.state["一"] = "dead"
        self.assertTrue(self.settle())
        asked = len(self.asked)
        self.assertEqual((self.way("dm5"), self.way("別站"), len(self.asked), self.said), ("三", "二", asked, [("next", "一")]))

    def test_whole_network_blinked(self):
        self.state["一"] = ["dead", "dead", "dead", "ok"]
        self.assertFalse(self.settle())
        self.assertEqual((self.way(), self.said), ("一", []), "整個網路斷了一下，不是代理的事")

    def test_all_down_stays_and_says_once(self):
        self.book.arrange("dm5", self.ids)
        self.state.update({"一": "dead", "二": "dead", "三": "dead"})
        for key in ("dm5", "別站", "dm5"):
            self.assertFalse(self.settle(key))
            self.assertTrue(self.book.route(key).hopeless)
        self.assertEqual((self.way(), self.said), ("一", [("all", "一", "二", "三")]), "順序一樣的網站只說一次")
        self.state["三"] = "ok"
        self.assertTrue(self.settle())
        self.assertEqual((self.way(), self.book.route("dm5").hopeless), ("三", False), "哪一個先好就先用哪一個")

    def test_back_after_a_while(self):
        self.state["一"] = "dead"
        self.settle()
        self.state["一"] = "ok"
        self.asked.clear()
        self.way()
        self.assertEqual(self.asked, [], "10 分鐘內不看")
        for n in range(3):
            self.node(0).look = 0
            self.assertTrue(self.node(0).down)
            self.way()
            self.idle()
            if n == 0:
                self.assertGreater(self.node(0).look, time.monotonic() + 30, "每次要隔開")
        self.assertEqual((self.way(), self.said), ("一", [("next", "一"), ("back", "一")]))

    def test_not_back_if_it_wobbles(self):
        self.state["一"] = "dead"
        self.settle()
        self.state["一"] = ["ok", "ok", "dead", "ok", "ok"]
        for _ in range(5):
            self.node(0).look = 0
            self.way()
            self.idle()
        self.assertEqual(self.way(), "二", "要連續三次")

    def test_the_next_one_breaks(self):
        self.state["一"] = "dead"
        self.settle()
        self.state.update({"一": "ok", "二": "dead"})
        self.assertTrue(self.settle())
        self.assertEqual(self.way(), "一", "第二個也壞了、第一個好了：馬上換回第一個，不用等")

    def test_other_changes_keep_the_state(self):
        self.state["一"] = "dead"
        self.settle()
        self.book.pick("dm5", NONE)
        self.book.put("別的", "http", "c", 3)
        self.assertEqual(self.way("x"), "二")
        self.book.back(self.ids[0])
        self.assertEqual(self.way("x"), "一", "使用者自己換回來")

    def test_only_one_is_instant(self):
        self.book.arrange("dm5", self.ids[:1])
        self.assertFalse(self.settle())
        self.assertFalse(FOLLOW.settle(threading.Event()))
        self.assertEqual(self.asked, [], "沒得換就不用查，照舊等它")


class FailoverWayTest(WayTest):
    """真的抓，主要的壞了。"""
    test_http = test_socks = test_wrong_password_stops_and_says_so = test_dead_proxy_waits_and_never_goes_direct = None
    test_changing_the_proxy_while_waiting = test_stop_while_the_proxy_is_dead = test_site_says_wait_even_after_a_new_proxy = None
    test_direct_ignores_the_system_proxy = test_changing_to_a_proxy_while_offline = test_too_long_to_send = None

    def setUp(self):
        super().setUp()
        self.addCleanup(self.book.close)
        for p in (mock.patch("core.failover.GAP", 0.02), mock.patch("core.net.AGAIN", 0.05), mock.patch("core.net.FRESH", 0.0),
                  mock.patch.object(Route, "check", lambda r: WayTest.alive(r.proxy.port)(r))):
            p.start()
            self.addCleanup(p.stop)

    def both(self, main, spare):
        b = self.book.put("備用", "http", "127.0.0.1", spare)
        a = self.book.put("主要", "http", "127.0.0.1", main)
        self.book.arrange("fake", [a.id, b.id])
        return lambda: self.book.down(a.id)

    def test_main_is_down(self):
        spare = HttpProxy(self.site)
        self.addCleanup(spare.close)
        self.both(free_port(), spare.port)
        t = self.end(self.start(1, 2))
        self.assertEqual((t.state, self.site.requests), (TaskState.DONE, len(spare.asked)))
        self.assertNotIn("沒反應", "\n".join(self.logs), "換得過去就不用等")

    def test_breaks_midway_and_asks_for_new_image_links(self):
        """抓到一半壞了，而且圖片網址只給原本那條路：換過去之後整話重新問一次。"""
        main, spare = HttpProxy(self.site), HttpProxy(self.site)
        self.addCleanup(spare.close)
        down = self.both(main.port, spare.port)
        real, first = FakeSite._answer, []

        def answer(site, h):
            if h.path.startswith("/i/1/3") and not first:
                first.append(1)
                main.close()
                h.close_connection = True
                return h.connection.close()
            if h.path.startswith("/i/1/") and first and not any(p == "/c/1" for _, p in site.times[self.mark:]):
                site.times.append((0, h.path))
                return site._send(h, 403, b"")
            if first and h.path == "/c/1":
                self.mark = 0
                site.times.append((0, h.path))
            return real(site, h)
        self.mark = 1
        with mock.patch.object(FakeSite, "_answer", answer):
            t = self.end(self.start(1))
        self.assertEqual((t.state, down()), (TaskState.DONE, True))
        self.assertGreaterEqual(sum(p == "/c/1" for _, p in self.site.times), 2, "圖片網址要重新拿")
        self.assertIn("中途換了代理", "\n".join(self.logs))

    def test_site_trouble_does_not_switch(self):
        main, spare = HttpProxy(self.site), HttpProxy(self.site)
        self.addCleanup(main.close)
        self.addCleanup(spare.close)
        down = self.both(main.port, spare.port)
        for code in (403, 429, 503):
            self.site.rules.update({(1, n): code for n in range(1, 6)})
            before = time.time()
            t = self.start(1)
            self.end(t)
            self.assertEqual((down(), spare.asked), (False, []), f"{code} 是網站的意思，不能換條路再敲門")
            self.assertGreaterEqual(self.dl.gate_of(t.cfg.key).refused, before, "記下來：這一站今天不能自動調順序")

    def test_both_down_then_spare_comes_back(self):
        port = free_port()
        self.both(free_port(), port)
        t = self.start(1)
        end = time.monotonic() + 20
        while "都沒反應" not in t.text() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertIn("排好的 2 個代理都沒反應", t.text())
        self.assertNotIn("後重試", "\n".join(self.logs), "兩個都查過是壞的，就不要再重試")
        self.assertEqual(self.site.requests, 0)
        spare = HttpProxy(self.site, port=port)
        self.addCleanup(spare.close)
        self.assertEqual(self.end(t).state, TaskState.DONE)

    def test_reading_a_page(self):
        spare = HttpProxy(self.site)
        self.addCleanup(spare.close)
        self.both(free_port(), spare.port)
        gw = HttpGateway(HttpPolicy(max_retry=1), route=lambda: self.book.route("fake"))
        self.assertEqual(gw.get("http://manga.test/c/1").status_code, 200, "搜尋、檢查新話也一樣：換過去就再試")


class BlameTest(Case):
    def test_whose_fault(self):
        site = FakeSite()
        self.addCleanup(site.close)
        for make, kind in ((SocksProxy, "socks5"), (HttpProxy, "http")):
            fake = make(site, **({"refuse": True} if kind == "socks5" else {}))
            self.addCleanup(fake.close)
            r = Route(proxy.Proxy("1", "我的", kind, "127.0.0.1", fake.port))
            with self.assertRaises(OSError) as got:                      # 代理好好的，是它連不到那個網站
                r.dial("bad.test", 443, 3)
            self.assertNotIsInstance(got.exception, ProxyTrouble)
            with self.assertRaises(Exception) as got:
                HttpGateway(HttpPolicy(max_retry=1), route=lambda r=r: r).get("https://bad.test/")
            self.assertNotIsInstance(got.exception, ProxyTrouble)
            self.assertNotIn(str(fake.port), str(got.exception))
            dead = Route(proxy.Proxy("1", "我的", kind, "127.0.0.1", free_port()))
            for go in (lambda r=dead: r.dial("a.test", 443, 3), HttpGateway(HttpPolicy(max_retry=1), route=lambda r=dead: r).get):
                with self.assertRaises(ProxyTrouble) as got:
                    go(*(() if go.__name__ == "<lambda>" else ("https://a.test/",)))
                self.assertFalse(got.exception.auth)

    def test_health(self):
        a, b = (Route(proxy.Proxy(str(n), n, "http", "10.9.8.7", 1, "me", WORD)) for n in ("好的", "壞的"))
        facts = health.Facts(base=self.dir, root=self.dir, routes={"甲": a, "乙": b}, sites=[("甲", "a.test", 1, 0), ("乙", "b.test", 1, 0), ("丙", "c.test", 1, 0)])
        with mock.patch("core.proxy.Route.check", lambda r: "ok" if r is a or r.proxy.name == "好的" else "dead"), \
                mock.patch("core.health._reach", return_value=True), mock.patch("core.health._tasks_xml", return_value=""), \
                mock.patch("core.ai_apps.find", return_value=[]):
            got = health.check(facts)
        self.assertEqual([(f.level, f.args["name"]) for f in got if f.what == "proxy"], [("ok", "好的"), ("bad", "壞的")])
        self.assertEqual([f.args["site"] for f in got if f.what == "site"], ["甲", "丙"], "代理壞了就不要怪網站")
        self.assertNotIn("10.9.8.7", str(got))

    def test_health_looks_at_the_whole_line(self):
        """排在後面的平常沒在用，壞了也要早點知道。"""
        b = ProxyBook()
        ids = [b.put(n, "http", n, 1).id for n in ("一", "二", "三")]
        b.arrange("", ids)
        b._nodes[ids[0]][1].sink()
        facts = health.Facts(base=self.dir, root=self.dir, routes={"甲": b.route("甲"), "乙": b.route("乙")}, sites=[("甲", "a.test", 1, 0)])
        with mock.patch("core.proxy.Route.check", lambda r: "dead" if r.proxy.name == "三" else "ok"), mock.patch("core.health._reach", return_value=True), \
                mock.patch("core.health._tasks_xml", return_value=""), mock.patch("core.ai_apps.find", return_value=[]):
            got = [(f.level, f.args["name"]) for f in health.check(facts) if f.what == "proxy"]
        self.assertEqual(got, [("ok", "一"), ("warn", "一"), ("ok", "二"), ("bad", "三")])


class SpeedTestTest(unittest.TestCase):
    def test_result(self):
        steps = iter([0.2, OSError(), 0.4, 0.3, 0.1])

        def dial(_self, *_a, **_k):
            x = next(steps)
            if isinstance(x, Exception):
                raise x
            return x
        with mock.patch.object(Route, "dial", dial):
            r = speedtest.measure(DIRECT)
        self.assertEqual((r.good, r.seconds), (4, 0.25))

    def test_dead_and_wrong_password(self):
        for auth in (True, False):
            with mock.patch.object(Route, "dial", side_effect=ProxyTrouble("我的", auth)) as dial:
                r = speedtest.measure(DIRECT)
            self.assertEqual((r.auth, r.good, r.seconds, dial.call_count), (auth, 0, None, 1 if auth else 2))

    def test_reach(self):
        for steps, want in (([0.5, 0.2], 0.2), ([OSError(), 0.4], 0.4), ([OSError(), ProxyTrouble("x")], None)):
            with mock.patch.object(Route, "dial", side_effect=steps):
                self.assertEqual(speedtest.reach(DIRECT, "a", 443), want)

    def test_rank(self):
        rank = speedtest.rank
        self.assertEqual(rank(["a", "b", "c", "d"], {"a": 0.5, "b": None, "c": 0.2}), ["c", "a", "b", "d"], "快的在前，連不上、沒測到的最後")
        self.assertEqual(rank(["b", "a"], {"a": 0.2, "b": 0.2}), ["b", "a"], "一樣快的不動")
        self.assertEqual(rank(["b", "a"], {"a": None, "b": None}), ["b", "a"], "都連不上是網站掛了，不動")

    def test_every_proxy_visits_every_site_gently(self):
        """每個代理都要去連每個漫畫網站；同一個網站一次只有一個代理，而且隔一下；壞的代理不去敲。"""
        qt_app()
        now, most, seen, lock = {}, {}, [], threading.Lock()

        def reach(route, host, _port):
            with lock:
                now[host] = now.get(host, 0) + 1
                most[host] = max(most.get(host, 0), now[host])
                seen.append((time.monotonic(), host, route.proxy.name))
            time.sleep(0.01)
            with lock:
                now[host] -= 1
            return None if (host, route.proxy.name) == ("乙站", "一") else 0.1
        routes = [(n, Route(proxy.Proxy(n, n, "http", n, 1))) for n in ("一", "二", "壞")]
        t, done, got = speedtest.SpeedTest(routes, [("a", "甲站", 443), ("b", "乙站", 443)]), [], {}
        t.done.connect(lambda n, r: done.append((n, r.good)), Qt.DirectConnection)
        t.reached.connect(lambda n, k, x: got.__setitem__((n, k), x), Qt.DirectConnection)
        with mock.patch("core.speedtest.measure", lambda r, _c: speedtest.Result(0.1, 0 if r.proxy.name == "壞" else 5)), \
                mock.patch("core.speedtest.reach", reach), mock.patch("core.speedtest.GAP", 0.1):
            t.run()
        self.assertEqual(sorted(done), [("一", 5), ("二", 5), ("壞", 0)])
        self.assertEqual(got, {("一", "a"): 0.1, ("二", "a"): 0.1, ("一", "b"): None, ("二", "b"): 0.1})
        self.assertEqual(set(most.values()), {1})
        for host in ("甲站", "乙站"):
            times = [x for x, h, _ in seen if h == host]
            self.assertGreaterEqual(times[1] - times[0], 0.1)

    def test_many_dead_ones_do_not_take_forever(self):
        """五十個壞的，一個一個等要十幾分鐘。"""
        qt_app()
        t = speedtest.SpeedTest([(str(n), Route(proxy.Proxy(str(n), "x", "http", "h", 1))) for n in range(50)], [])

        def slow(_r, _c):
            time.sleep(0.05)
            return speedtest.Result()
        with mock.patch("core.speedtest.measure", slow):
            began = time.monotonic()
            t.run()
        self.assertLess(time.monotonic() - began, 1.2)


class DiaryTest(unittest.TestCase):
    """每天測一次、照紀錄排順序。"""

    def setUp(self):
        self.now = 1_800_000_000.0
        clock = mock.patch("core.proxy_diary.time.time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.d = Diary()

    def days(self, *days, site="dm5"):
        """每一天一筆：{代理: 幾秒、None 連不上、(幾秒, 中立主機通幾次)}"""
        for day in days:
            self.now += 86400
            day = {p: x if isinstance(x, tuple) else (x, 5) for p, x in day.items()}
            self.d.add({p: n for p, (_s, n) in day.items()}, {site: {p: s for p, (s, _n) in day.items()}})

    def order(self, line="ab"):
        return "".join(self.d.order("dm5", list(line))[0]), self.d.order("dm5", list(line))[1]

    def test_faster_needs_three_days_and_thirty_percent(self):
        self.days({"a": 1.0, "b": 0.5}, {"a": 1.0, "b": 0.5})
        self.assertEqual(self.order(), ("ab", ""), "才兩次，還不能比快不快")
        self.days({"a": 1.0, "b": 0.5})
        self.assertEqual(self.order(), ("ba", "fast"))
        self.assertEqual(self.order("ba"), ("ba", ""), "換過去就不會再換回來")
        self.d = Diary()
        self.days(*[{"a": 1.0, "b": 0.75}] * 5)
        self.assertEqual(self.order(), ("ab", ""), "只快一點點，不值得換")

    def test_one_bad_day_does_not_count(self):
        self.days({"a": 1.0, "b": 1.0}, {"a": 1.0, "b": 1.0}, {"a": None, "b": 1.0})
        self.assertEqual(self.order(), ("ab", ""))
        self.days({"a": None, "b": 1.0})
        self.assertEqual(self.order(), ("ba", "steady"))

    def test_steady_comes_before_fast(self):
        self.days(*[{"a": 3.0, "b": (0.1, 2)}] * 3)
        self.assertEqual((self.order(), self.order("ba")), (("ab", ""), ("ab", "steady")), "很快但是常常不通的，排後面")
        self.d = Diary()
        self.days(*[{"a": None, "b": 9.0}] * 2)
        self.assertEqual(self.order(), ("ba", "steady"), "連不上這一站的，兩次就夠了")

    def test_later_ones_are_sorted_too(self):
        self.days(*[{"a": 0.1, "b": 2.0, "c": 1.0}] * 3)
        self.assertEqual(self.order("abc"), ("acb", ""), "第一個沒換，後面的備援照樣排")
        self.assertEqual(self.order("abxc"), ("abxc", ""), "沒測過的不動")

    def test_site_down_is_not_the_proxys_fault(self):
        self.days({"a": None, "b": None})
        self.assertEqual(self.d.looks, {})

    def test_once_a_day(self):
        self.assertEqual(self.d.due(["a", "b"]), ["a", "b"])
        self.days({"a": 1.0, "b": 1.0})
        self.assertEqual((self.d.due(["a", "b"]), self.d.due(["a", "b", "c"])), ([], ["c"]), "新加入的先測一次")
        self.d.add({"c": 5}, {"dm5": {"c": 1.0}}, everyone=False)
        self.assertEqual(self.d.due(["a", "b", "c"]), [])
        self.now += 86400
        self.assertEqual(self.d.due(["a", "b", "c"]), ["a", "b", "c"])
        self.d.add({"a": 0, "b": 0, "c": 0}, {})
        self.assertEqual(self.d.due(["a"]), ["a"], "一個都不通，多半是沒有網路，等一下再試")

    def test_pressing_many_times_is_one_look(self):
        self.days({"a": 1.0, "b": 0.1})
        for _ in range(5):
            self.now += 60
            self.d.add({"a": 5, "b": 5}, {"dm5": {"a": 1.0, "b": 0.1}})
        self.assertEqual(len(self.d.looks["dm5"]["a"]), 1)

    def test_a_site_that_said_no_is_left_alone(self):
        self.assertTrue(self.d.settled("dm5"))
        self.d.refused["dm5"] = self.now
        self.now += 80000
        self.assertFalse(self.d.settled("dm5") or self.d.calm("dm5"))
        self.now += 10000
        self.assertTrue(self.d.settled("dm5"))
        self.d.touched[""] = self.now
        self.assertEqual((self.d.settled("dm5", own=True), self.d.settled("dm5", own=False)), (True, False))

    def test_saved_and_broken_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "x.json"
            self.d.path = f
            self.days(*[{"a": 1.0, "b": 0.5}] * 3)
            self.d.move("dm5", "b", "fast")
            self.d.save()
            self.d = Diary(f)
            self.assertEqual((self.order(), self.d.last, self.d.moves[0]["first"]), (("ba", "fast"), self.now, "b"))
            f.write_text('{"last": "x", "seen": 3, "looks": {"dm5": {"a": [[1], 2, [1, "x", 5]]}, "b": 4}, "moves": [1], "touched": []}', "utf-8")
            d = Diary(f)
            self.assertEqual((d.last, d.looks, d.moves, d.touched), (0.0, {}, [], {}))

    def test_tuned_order_sits_on_top(self):
        """自動排的蓋在使用者排的上面：關掉就回到他排的，他自己動了就照他的。"""
        book = ProxyBook()
        a, b, c = (book.put(n, "http", n, 1).id for n in "甲乙丙")
        book.arrange("", [a, b])
        book.arrange("own", [b, c])
        book.tune({"dm5": [b, a], "own": [c, b]})
        first = lambda key: book.route(key).proxy.id          # noqa: E731
        self.assertEqual((first("dm5"), first("own"), first("other"), book.choice("dm5")), (b, c, a, SAME))
        again = ProxyBook(json.loads(json.dumps(book.dump())))
        self.assertEqual((again.using("dm5"), again.using("own"), again.line("own"), again.line("dm5")), ([b, a], [c, b], [c, b], []))
        d = book.put("丁", "http", "丁", 1).id
        self.assertEqual(book.using("dm5"), [b, a, d], "整體新加的，自動排過的網站也有")
        book.drop(a)
        self.assertEqual((book.using("dm5"), book.using("own")), ([b, d], [c, b]))
        book.tune({})
        self.assertEqual((book.using("own"), first("own")), ([b, c], b), "關掉就回到自己排的")
        book.tune({"dm5": [d, b], "own": [c, b]})
        book.arrange("", [b, d])
        self.assertEqual((book.using("dm5"), book.using("own")), ([b, d], [c, b]), "使用者動了整體")
        book.pick("own", NONE)
        self.assertEqual((book.using("own"), book.route("own"), "own" in book.tuned), ([], DIRECT, False))


class PageTest(Case):
    """「網站」頁。"""

    def setUp(self):
        super().setUp()
        self.app = qt_app()
        (self.dir / "sites").mkdir()
        for key in ("one", "two"):
            (self.dir / "sites" / f"{key}.yaml").write_text(f"name: {key}\nurl_patterns: ['{key}']\n", encoding="utf-8")
        (self.dir / "sites" / "slow.yaml").write_text("name: slow\nurl_patterns: ['slow']\npage_interval: 10\n", encoding="utf-8")
        (self.dir / "settings.json").write_text('{"language": "zh", "auto_check": false, "version_check": false}', encoding="utf-8")

    def open(self):
        from gui.main_window import PAGE_SITES, MainWindow
        w = MainWindow(self.dir)
        self.addCleanup(w.close)
        w._go(PAGE_SITES)
        self.settle()
        return w

    def settle(self):
        for _ in range(5):
            self.app.processEvents()

    def saved(self):
        return json.loads((self.dir / "settings.json").read_text("utf-8"))

    def pick(self, w, value):
        from PySide6.QtWidgets import QRadioButton
        next(r for r in w.site_scroll.widget().findChildren(QRadioButton) if r.isVisibleTo(w) and r.property("choice") == value).click()
        self.settle()

    def test_pick_and_remember(self):
        w = self.open()
        p = w.proxies.put("家裡", "socks5", "127.0.0.1", 1, "me", WORD)
        w._save_proxies()
        w._show_site("two")
        self.pick(w, OWN)
        self.assertEqual((w.dl.route_of("two").proxy, w.dl.route_of("one")), (p, FOLLOW))
        w._show_site(GITHUB)
        self.pick(w, NONE)
        self.assertEqual(self.saved()["proxy"]["order"], {"two": [p.id]})
        self.assertEqual(self.saved()["proxy"]["sites"], {"two": p.id, GITHUB: NONE})
        self.assertEqual({k: self.badges(w)[k] for k in ("two", GITHUB, "one", "slow")}, {"two": "家裡", GITHUB: "直接連", "one": "", "slow": "隔 10 秒"})
        w.close()
        w = self.open()
        self.assertEqual((w.dl.route_of("two").proxy.password, w.proxies.route(GITHUB)), (WORD, DIRECT))
        self.assertNotIn(WORD, (self.dir / "mangaget.log").read_text("utf-8") if (self.dir / "mangaget.log").exists() else "")
        self.assertIs(w.dl.gate_of("two").route().proxy, w.proxies.list[0], "圖片、封面、搜尋都從這個閘門過")

    def badges(self, w):
        return {r.key: r.badge.text() for i in range(w.site_rows.count()) for r in [w.site_rows.itemAt(i).widget()]}

    def press(self, w, tip, at=0):
        """這一頁上看得到的按鈕：第幾個叫這個名字的。"""
        from PySide6.QtWidgets import QPushButton
        found = [b for b in w.site_stack.findChildren(QPushButton) if b.isVisibleTo(w) and tip in (b.text(), b.toolTip())]
        found[at].click()
        self.settle()

    def test_arrange_with_arrows(self):
        w = self.open()
        a, b, c = (w.proxies.put(n, "http", n, 1).id for n in "甲乙丙")
        w._show_site("two")
        self.pick(w, OWN)
        self.assertEqual(w.proxies.line("two"), [a, b, c])
        w.site_scroll.verticalScrollBar().setValue(9999)
        n = 1                                           # 第 0 個「上移」是網站自己的順序
        self.press(w, "上移：先用它", n + 1)
        self.assertEqual(w.proxies.line("two"), [b, a, c])
        self.press(w, "從這一站拿掉", 1)
        self.assertEqual((w.proxies.line("two"), self.saved()["proxy"]["order"]["two"]), ([b, c], [b, c]))
        self.press(w, "從這一站拿掉", 1)
        self.press(w, "從這一站拿掉")
        self.assertEqual(w.proxies.line("two"), [b], "剩一個的時候不能拿掉：空的等於沒有選")
        w._pick_proxy("one", [c, b])
        w.proxies._nodes[c][1].sink()
        w._refresh_sites()
        self.assertEqual((self.badges(w)["one"], self.badges(w)["two"]), ("用備援", "乙"))

    def test_speed_copy_and_reset(self):
        w = self.open()
        before = {k: w.dl.speed_of(k) for k in ("one", "two", "slow")}
        w._set_speed("one", images=9, rest=7)
        w._on_copy_speed("one")
        self.settle()
        self.assertEqual((w.dl.speed_of("two").images, w.dl.speed_of("two").rest), (9, 7))
        self.assertEqual(w.dl.speed_of("slow"), before["slow"], "要慢慢來的不能套用")
        w.toast._on_undo()
        self.assertEqual(w.dl.speed_of("two"), before["two"])
        w._on_reset_speed("one")
        self.assertEqual(w.dl.speed_of("one"), before["one"])
        self.settle()

    def test_editor(self):
        from gui.proxy_dialog import ProxyDialog
        d = ProxyDialog()
        d.host.setText("socks5://me:pw@10.0.0.1:1080")
        self.assertEqual((d.host.text(), d.port.text(), d.user.text(), d._kind), ("10.0.0.1", "1080", "me", "socks5"))
        d.port.setText("99999")
        d._save()
        self.assertEqual((d.result(), d.note.text()), (0, "埠號是 1 到 65535 的數字"))
        d.port.setText("1080")
        d._save()
        self.assertEqual(d.result(), 1)
        p = ProxyBook().put(**d.result_args)
        self.assertEqual((p.kind, p.host, p.port, p.user, p.password), ("socks5", "10.0.0.1", 1080, "me", "pw"))
        e = ProxyDialog(p)
        self.assertEqual(e.word.text(), "", "存好的密碼不顯示")
        e._save()
        self.assertIsNone(e.result_args["password"], "沒動就是不改")
        e = ProxyDialog(ProxyBook().put("長的", "http", "10.0.0.1", 80, "me", "p" * 128))
        e._kind = "socks5"                      # HTTP 沒有這個限制；存好的密碼沒有重填，也要算進去
        e._save()
        self.assertEqual((e.result(), e.note.text()), (0, "帳號或密碼太長，SOCKS5 代理最多 127 個英數字"))
        e._kind = "http"
        e._save()
        self.assertEqual(e.result(), 1)

    def words(self, w):
        from PySide6.QtWidgets import QLabel
        self.settle()
        return [x.full() if hasattr(x, "full") else x.text() for x in w.site_stack.currentWidget().findChildren(QLabel) if x.isVisibleTo(w)]

    def test_changes_are_logged_by_name_only(self):
        from PySide6.QtWidgets import QDialog, QMessageBox
        w = self.open()
        p = w.proxies.put("家裡", "http", "10.9.8.7", 4321, "somebody", WORD)
        said = []
        w._log = said.append
        new = {"name": "公司", "kind": "http", "host": "10.9.8.6", "port": 4322, "user": "somebody", "password": None, "pid": p.id}
        with mock.patch("gui.proxies_tab.ProxyDialog", return_value=mock.Mock(exec=lambda: QDialog.Accepted, result_args=new)), \
                mock.patch("gui.proxies_tab.QMessageBox.question", return_value=QMessageBox.Yes):
            w._on_edit_proxy(p.id)
            w._on_drop_proxy(p.id)
        self.assertEqual(said, ["已修改代理：公司", "已刪除代理：公司"])

    def test_down_is_told_and_shown(self):
        w = self.open()
        a, b = (w.proxies.put(n, "http", n, 1).id for n in ("家裡", "公司"))
        w._pick_proxy("two", [a, b])
        with mock.patch.object(Route, "check", lambda r: "dead" if r.proxy.name == "家裡" else "ok"), mock.patch("core.failover.GAP", 0.01), \
                mock.patch("core.notify.show", return_value=True) as show:
            self.assertTrue(w.dl.route_of("two").settle(threading.Event()))
            end = time.monotonic() + 5
            while not show.called and time.monotonic() < end:
                self.app.processEvents()
        self.assertIn("代理「家裡」壞了", show.call_args[0][1])
        self.assertEqual((self.badges(w)["two"], self.badges(w)["one"]), ("用備援", ""))
        w._show_tab("proxies")
        self.assertTrue(any("壞了，用它的網站先換下一個" in x for x in self.words(w)))
        self.press(w, "現在換回來")
        self.assertEqual(w.dl.route_of("two").proxy.name, "家裡")

    def test_speed_table_and_order_by_it(self):
        w = self.open()
        a, b = (w.proxies.put(n, "http", n, 1).id for n in ("家裡", "公司"))
        w._pick_proxy("slow", NONE)
        w._show_tab("proxies")
        w._refresh_sites()
        took = {("one", a): 0.5, ("one", b): 0.2, ("two", a): 0.3, ("two", b): None, ("slow", a): 0.3, ("slow", b): 0.1}

        def reach(route, host, _port):
            return took.get((host, next((p.id for p in w.proxies.list if p == route.proxy), "")), 0.01)      # 直接連最快，但它不能排進去
        with mock.patch("core.speedtest.measure", return_value=speedtest.Result(0.1, 5)), mock.patch("core.speedtest.reach", reach), \
                mock.patch("core.speedtest.GAP", 0.0), \
                mock.patch.object(w, "_site_addresses", return_value=[(k, k, 443) for k in ("one", "two", "slow")]):
            self.press(w, "開始測速")
            end = time.monotonic() + 10
            while w._speedtest is not None and time.monotonic() < end:
                self.app.processEvents()
        words = self.words(w)
        self.assertEqual([words.count(x) for x in ("0.50", "0.20", "連不上", "5 次通 5 次")], [1, 1, 1, 3], "每個代理連每個網站都有一格")
        self.press(w, "照測速結果排")
        self.assertEqual((w.proxies.line("one"), w.proxies.line("two"), w.proxies.choice("slow")), ([b, a], [a, b], NONE), "各站各排各的；說不用代理的不動")
        w.toast._on_undo()
        self.assertEqual((w.proxies.choice("one"), w.proxies.choice("two")), (SAME, SAME))

    def test_daily_test_and_tuning(self):
        w = self.open()
        a, b = (w.proxies.put(n, "http", n, 1).id for n in ("家裡", "公司"))
        w._pick_proxy("", [a, b])
        w._pick_proxy("slow", NONE)
        w._show_tab("proxies")
        w._refresh_sites()
        now, went = [time.time()], []

        def reach(route, host, _port):
            went.append((host, route.proxy.name if route.proxy else "直接連"))
            return 1.0 if route.proxy.name == "家裡" else 0.3

        def day(later=86400.0):
            now[0] += later
            went.clear()
            w._proxy_day()
            end = time.monotonic() + 10
            while w._speedtest is not None and time.monotonic() < end:
                self.app.processEvents()
            return sorted(went)
        with mock.patch("core.speedtest.measure", return_value=speedtest.Result(0.1, 5)), mock.patch("core.speedtest.reach", reach), \
                mock.patch("gui.proxies_tab.SLOWLY", 0.0), mock.patch("core.proxy_diary.time.time", lambda: now[0]), \
                mock.patch.object(w, "_site_addresses", return_value=[(k, k, 443) for k in ("one", "two", "slow")]):
            self.assertEqual(day(), [], "預設關著，不會自己去連")
            w._settings["proxy_auto"] = True
            both = [(s, p) for s in ("one", "two") for p in ("公司", "家裡")]
            self.assertEqual(sorted(day()), sorted(both), "不用代理的網站不測，也不會用自己的位址去連")
            self.assertEqual(day(60), [], "一天一次")
            day()
            busy = mock.Mock(_submitted=True)
            busy.cfg.key = "two"
            w.dl.tasks.append(busy)
            self.assertEqual(day(), [], "下載中不測")
            w.dl.tasks.remove(busy)
            w.dl.gate_of("two").refused = now[0]
            self.assertEqual({s for s, _ in day(3600)}, {"one"}, "喊過忙的不吵它")
            self.assertEqual((w.proxies.using("one"), w.proxies.using("two"), w.proxies.line()), ([b, a], [a, b], [a, b]), "比較快的換到前面；喊過忙的不換")
            self.assertTrue(any("one 改成先用「公司」：比較快" in x for x in self.words(w)))
            w.dl.gate_of("two").refused = 0.0
            day()
            w.dl.tasks.append(busy)
            day(7200)
            self.assertEqual(w.proxies.using("two"), [b, a])
            w.dl.tasks.remove(busy)
            self.assertEqual(self.saved()["proxy"]["order"], {"": [a, b]}, "自己排的沒有被改掉")
            w._on_proxy_auto(False)
            self.settle()
            self.assertEqual((w.proxies.using("one"), w.proxies.using("two")), ([a, b], [a, b]))

    def test_tuning_waits_for_downloads(self):
        w = self.open()
        a, b = (w.proxies.put(n, "http", n, 1).id for n in ("家裡", "公司"))
        w._pick_proxy("", [a, b])
        w.diary.touched.clear()
        w._settings["proxy_auto"] = True
        t = time.time()
        w.diary.looks = {"one": {a: [[t, 1.0, 5]] * 3, b: [[t, 0.2, 5]] * 3}}
        busy = mock.Mock(_submitted=True)
        busy.cfg.key = "one"
        w.dl.tasks.append(busy)
        w._tune_proxies()
        self.assertEqual(w.proxies.using("one"), [a, b], "正在下載的不換")
        w.dl.tasks.remove(busy)
        w._pick_proxy("one", [a, b])
        w._tune_proxies()
        self.assertEqual(w.proxies.using("one"), [a, b], "使用者今天剛排的不動")
        w.diary.touched.clear()
        w._tune_proxies()
        self.assertEqual(w.proxies.using("one"), [b, a])

    def test_stopped_test_cannot_be_used(self):
        w = self.open()
        w.proxies.put("家裡", "http", "a", 1)
        w._show_tab("proxies")
        w._refresh_sites()
        with mock.patch("core.speedtest.measure", return_value=speedtest.Result(0.1, 5)), mock.patch("core.speedtest.reach", return_value=0.1), \
                mock.patch("core.speedtest.GAP", 5), mock.patch.object(w, "_site_addresses", return_value=[("one", "one", 443)]):
            w._on_speedtest()
            end = time.monotonic() + 10
            while not w._took and time.monotonic() < end:
                self.app.processEvents()
            w._on_speedtest()
            while w._speedtest is not None and time.monotonic() < end:
                self.app.processEvents()
        self.assertEqual(w._took, {}, "只測到一半，不能拿來排")

    def test_import_window(self):
        from gui.proxy_import import ProxyImport
        w = self.open()
        w.proxies.put("原本的", "http", "a.example", 80)
        d = ProxyImport(w.proxies, w)
        self.assertFalse(d.ok.isEnabled())
        d.text.setPlainText(f"http://me:{WORD.replace('@', '%40').replace('/', '%2F')}@b.example:81 # 東京\na.example:80\n看不懂\nss://x")
        d._look()
        said = d.found.text() + d.list.text()
        self.assertIn("會加入 1 個；1 個已經有了；1 行看不懂（第 3 行）；1 個不是 HTTP 或 SOCKS5", said)
        self.assertNotIn("s3cret", said)
        f = self.dir / "p.txt"
        f.write_bytes("\ufeff1.1.1.1:1\r\n2.2.2.2:2".encode())
        d.load(f)
        d._look()
        self.assertEqual(len(d.items), 2)
        f.write_bytes(b"\xff\xfe\x00\x81")
        d.load(f)
        self.assertEqual((d.items, "讀不了" in d.found.text()), ([], True))
        d.text.setPlainText("1.1.1.1:1\n2.2.2.2:2")
        d._look()
        with mock.patch("gui.proxies_tab.ProxyImport") as window:
            window.return_value.exec.return_value, window.return_value.items = 1, d.items
            w._on_import_proxies()
        self.assertEqual(len(self.saved()["proxy"]["list"]), 3)
        self.settle()

    def test_ai_only_sees_whether(self):
        from core.ai_tools import TOOLS
        w = self.open()
        p = w.proxies.put("家裡", "http", "10.9.8.7", 4321, "somebody", WORD)
        w._pick_proxy("two", [p.id])
        with mock.patch.object(w, "_ai_look", return_value=None), mock.patch.object(w.ai, "ui", lambda f, *a: f(*a)):
            got = w._ai_get_settings({"site": "two"}, "測試")
        self.assertEqual({s["key"]: s["uses_proxy"] for s in got["sites_in_order"]}, {"one": False, "two": True, "slow": False})
        text = json.dumps(got, ensure_ascii=False)
        for word in ("10.9.8.7", "4321", "somebody", WORD):
            self.assertNotIn(word, text)
        change = json.dumps([t for t in TOOLS if t["name"] in ("change_settings", "manage_sites")] if isinstance(TOOLS, (list, tuple)) else str(TOOLS))
        self.assertNotIn("proxy", change.lower(), "AI 不能改代理")


class NetTest(unittest.TestCase):
    def test_own_route_does_not_ask_about_the_internet(self):
        r = Route(proxy.Proxy("1", "我的", "http", "127.0.0.1", 1))
        with mock.patch("core.net.online", side_effect=AssertionError), mock.patch.object(Route, "check", return_value="dead") as check:
            self.assertEqual((r.online(), r.online()), (False, False))
            self.assertEqual(check.call_count, 1, f"{net.FRESH} 秒內問過就用上次的")
        with mock.patch.object(Route, "check", return_value="auth"):
            self.assertTrue(Route(r.proxy).online(), "帳密不對，等下去也不會好")


if __name__ == "__main__":
    unittest.main()
