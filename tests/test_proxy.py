"""代理：走對路、壞了不會偷偷直連、位址和密碼不外流。用本機假代理和假網站，manga.test 只有代理認得。"""

import http.client
import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import urlsplit

from PySide6.QtCore import Qt

from tests.helper import Case, FakeSite, qt_app
from core import failover, health, net, proxy, secret, speedtest
from core.download_manager import DownloadManager, SiteSpeed, TaskState
from core.http_gateway import HttpGateway, HttpPolicy
from core.parser_engine import Chapter
from core.proxy import DIRECT, FOLLOW, GITHUB, NONE, SAME, SYSTEM, ProxyBook, ProxyTrouble, Route, parse
from core.site_registry import SiteConfig

WORD = "s3cret:pa/ss@word"


class HttpProxy:
    """HTTP 代理：不管要去哪，都送到假網站。word：要帳密。asked 是有人要去的主機。"""

    def __init__(self, site: FakeSite, word: tuple[str, str] | None = None, port: int = 0):
        import base64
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
        b.pick("", p.id)
        self.assertEqual([b.route(k).proxy for k in ("dm5", GITHUB)], [p, p], "沒另外選的跟整體一樣")
        b.pick("dm5", q.id)
        b.pick("x", NONE)
        self.assertEqual((b.route("dm5").proxy, b.route("x"), b.route("y").proxy), (q, DIRECT, p))
        again = ProxyBook(json.loads(json.dumps(b.dump())))
        self.assertEqual((again.list, again.all, again.sites), (b.list, b.all, b.sites))
        b.pick("dm5", SAME)
        self.assertEqual((b.choice("dm5"), b.route("dm5").proxy), (SAME, p))
        for key, wrong in (("", SAME), ("dm5", SYSTEM), ("dm5", "沒有")):
            with self.assertRaises(ValueError):
                b.pick(key, wrong)

    def test_delete_and_edit(self):
        b = ProxyBook()
        p = b.put("家", "http", "a", 1, "me", WORD)
        b.pick("", p.id)
        b.pick("dm5", p.id)
        self.assertEqual(b.used_by(p.id), ["", "dm5"])
        b.put("新家", "socks5", "b", 2, "me", None, p.id)
        self.assertEqual((len(b.list), b.route("dm5").proxy.password, b.route("dm5").proxy.name), (1, WORD, "新家"), "沒改密碼就留著")
        b.drop(p.id)
        self.assertEqual((b.list, b.all, b.sites), ([], SYSTEM, {}))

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
        self.book.pick("fake", p.id)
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
        self.book = ProxyBook(tell=lambda pair, what: self.said.append(what))
        self.addCleanup(self.book.close)
        b = self.book.put("備用", "http", "b", 2)
        a = self.book.put("主要", "http", "a", 1, backup=b.id)
        self.book.pick("", a.id)
        self.pair, self.state, self.asked = self.book.pair(a.id), {"主要": "ok", "備用": "ok"}, []
        for p in (mock.patch.object(Route, "check", lambda r: self.look(r.proxy.name)), mock.patch("core.failover.GAP", 0.01)):
            p.start()
            self.addCleanup(p.stop)

    def look(self, name):
        self.asked.append(name)
        got = self.state[name]
        return got.pop(0) if isinstance(got, list) else got

    def way(self):
        return self.book.route("dm5").proxy.name

    def settle(self):
        return self.book.route("dm5").settle(threading.Event())

    def test_switch_only_after_three_times(self):
        self.state["主要"] = ["dead", "dead", "ok"]
        self.assertFalse(self.settle())
        self.assertEqual((self.way(), self.asked, self.said), ("主要", ["主要"] * 3, []), "一時不通不能換")
        self.assertFalse(self.settle())
        self.assertEqual(len(self.asked), 3, "剛查過是好的，不要一直查")
        self.pair._fine = 0
        self.state["主要"] = "dead"
        self.assertTrue(self.settle())
        self.assertEqual((self.way(), self.said), ("備用", [failover.SPARE]))

    def test_wrong_password_switches_too(self):
        self.state["主要"] = "auth"
        self.assertTrue(self.settle())

    def test_whole_network_blinked(self):
        self.state["主要"] = ["dead", "dead", "dead", "ok"]
        self.assertFalse(self.settle())
        self.assertEqual((self.way(), self.said), ("主要", []), "整個網路斷了一下，不是代理的事")

    def test_both_down_stays_and_says_once(self):
        self.state.update({"主要": "dead", "備用": "dead"})
        self.assertFalse(self.settle())
        self.assertFalse(self.settle())
        self.assertEqual((self.way(), self.said), ("主要", [failover.BOTH]))
        self.state["備用"] = "ok"
        self.assertTrue(self.settle())
        self.assertEqual(self.way(), "備用")

    def test_back_after_a_while(self):
        self.state["主要"] = "dead"
        self.settle()
        self.state["主要"] = "ok"
        self.asked.clear()
        self.way()
        self.assertEqual(self.asked, [], "10 分鐘內不看")
        for n in range(3):
            self.pair._look = 0
            self.assertTrue(self.pair.on_spare)
            self.way()
            self.assertTrue(self.pair._idle.wait(5))
            if n == 0:
                self.assertGreater(self.pair._look, time.monotonic() + 30, "每次要隔開")
        self.assertEqual((self.way(), self.said), ("主要", [failover.SPARE, failover.MAIN]))

    def test_not_back_if_it_wobbles(self):
        self.state["主要"] = "dead"
        self.settle()
        self.state["主要"] = ["ok", "ok", "dead", "ok", "ok"]
        for _ in range(5):
            self.pair._look = 0
            self.way()
            self.pair._idle.wait(5)
        self.assertEqual(self.way(), "備用", "要連續三次")

    def test_spare_breaks(self):
        self.state["主要"] = "dead"
        self.settle()
        self.state.update({"主要": "ok", "備用": "dead"})
        self.assertTrue(self.settle(), "備用的也壞了、原本的好了：馬上換回來，不用等")
        self.assertEqual(self.way(), "主要")

    def test_other_changes_keep_the_state(self):
        self.state["主要"] = "dead"
        self.settle()
        self.book.pick("dm5", NONE)
        self.book.put("別的", "http", "c", 3)
        self.assertEqual(self.book.route("x").proxy.name, "備用")
        self.pair.back()
        self.assertEqual(self.book.route("x").proxy.name, "主要", "使用者自己換回來")

    def test_saved_and_deleted(self):
        saved = json.loads(json.dumps(self.book.dump()))
        again = ProxyBook(saved)
        self.addCleanup(again.close)
        a = next(p for p in again.list if p.name == "主要")
        self.assertEqual(again.pair(a.id).spare.proxy.name, "備用")
        again.put("主要", "http", "a", 1, pid=a.id)
        self.assertIsNotNone(again.pair(a.id), "沒說要改備用就留著")
        again.drop(a.backup)
        self.assertEqual((again.pair(a.id), again.list[0].backup), (None, ""))
        saved["list"][1]["backup"] = saved["list"][1]["id"]
        self.assertIsNone(ProxyBook(saved).pair(a.id), "不能拿自己當備用")

    def test_no_backup_is_instant(self):
        self.assertFalse(Route(proxy.Proxy("1", "x", "http", "h", 1)).settle(threading.Event()))
        self.assertFalse(FOLLOW.settle(threading.Event()))
        self.assertEqual(self.asked, [])


class FailoverWayTest(WayTest):
    """真的抓，主要的壞了。"""
    test_http = test_socks = test_wrong_password_stops_and_says_so = test_dead_proxy_waits_and_never_goes_direct = None
    test_changing_the_proxy_while_waiting = test_stop_while_the_proxy_is_dead = test_site_says_wait_even_after_a_new_proxy = None
    test_direct_ignores_the_system_proxy = test_changing_to_a_proxy_while_offline = None

    def setUp(self):
        super().setUp()
        self.addCleanup(self.book.close)
        for p in (mock.patch("core.failover.GAP", 0.02), mock.patch("core.net.AGAIN", 0.05), mock.patch("core.net.FRESH", 0.0),
                  mock.patch.object(Route, "check", lambda r: WayTest.alive(r.proxy.port)(r))):
            p.start()
            self.addCleanup(p.stop)

    def both(self, main, spare):
        b = self.book.put("備用", "http", "127.0.0.1", spare)
        a = self.book.put("主要", "http", "127.0.0.1", main, backup=b.id)
        self.book.pick("fake", a.id)
        return self.book.pair(a.id)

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
        pair = self.both(main.port, spare.port)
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
        self.assertEqual((t.state, pair.on_spare), (TaskState.DONE, True))
        self.assertGreaterEqual(sum(p == "/c/1" for _, p in self.site.times), 2, "圖片網址要重新拿")
        self.assertIn("中途換了代理", "\n".join(self.logs))

    def test_site_trouble_does_not_switch(self):
        main, spare = HttpProxy(self.site), HttpProxy(self.site)
        self.addCleanup(main.close)
        self.addCleanup(spare.close)
        pair = self.both(main.port, spare.port)
        for code in (403, 429, 503):
            self.site.rules.update({(1, n): code for n in range(1, 6)})
            self.end(self.start(1))
            self.assertEqual((pair.on_spare, spare.asked), (False, []), f"{code} 是網站的意思，不能換條路再敲門")

    def test_both_down_then_spare_comes_back(self):
        port = free_port()
        self.both(free_port(), port)
        t = self.start(1)
        end = time.monotonic() + 20
        while "都沒反應" not in t.text() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertIn("代理「主要」和備用的都沒反應", t.text())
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


class SpeedTestTest(unittest.TestCase):
    def test_result(self):
        steps = iter([0.2, OSError(), 0.4, 0.3, 0.1, 0.1, OSError()])

        def dial(_self, *_a, **_k):
            x = next(steps)
            if isinstance(x, Exception):
                raise x
            return x
        with mock.patch.object(Route, "dial", dial), mock.patch("core.speedtest.ThreadPoolExecutor") as pool:
            pool.return_value.__enter__.return_value.map = map
            r = speedtest.measure(DIRECT, [("甲", "a", 443), ("乙", "b", 443)])
        self.assertEqual((r.good, r.seconds, r.sites), (4, 0.25, {"甲": True, "乙": False}))

    def test_dead_and_wrong_password(self):
        for auth in (True, False):
            with mock.patch.object(Route, "dial", side_effect=ProxyTrouble("我的", auth)) as dial:
                r = speedtest.measure(DIRECT, [("甲", "a", 443)])
            self.assertEqual((r.auth, r.good, r.seconds, r.sites, dial.call_count), (auth, 0, None, {}, 1 if auth else 2))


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
        self.pick(w, p.id)
        self.assertEqual((w.dl.route_of("two").proxy, w.dl.route_of("one")), (p, FOLLOW))
        w._show_site(GITHUB)
        self.pick(w, NONE)
        self.assertEqual(self.saved()["proxy"]["sites"], {"two": p.id, GITHUB: NONE})
        badges = {r.key: r.badge.text() for i in range(w.site_rows.count()) for r in [w.site_rows.itemAt(i).widget()]}
        self.assertEqual((badges["two"], badges[GITHUB], badges["one"], badges["slow"]), ("家裡", "直接連", "", "隔 10 秒"))
        w.close()
        w = self.open()
        self.assertEqual((w.dl.route_of("two").proxy.password, w.proxies.route(GITHUB)), (WORD, DIRECT))
        self.assertNotIn(WORD, (self.dir / "mangaget.log").read_text("utf-8") if (self.dir / "mangaget.log").exists() else "")
        self.assertIs(w.dl.gate_of("two").route().proxy, w.proxies.list[0], "圖片、封面、搜尋都從這個閘門過")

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

    def test_backup_on_the_page(self):
        from PySide6.QtWidgets import QLabel, QPushButton
        from gui.proxy_dialog import ProxyDialog
        w = self.open()
        b = w.proxies.put("公司", "http", "b", 2)
        a = w.proxies.put("家裡", "http", "a", 1)
        self.assertTrue(ProxyDialog(a, [], w).spare.isHidden() or not ProxyDialog(a, [], w).spare.parent().isVisible())
        d = ProxyDialog(a, [b], w)
        d._backup = b.id
        d._save()
        w.proxies.put(**d.result_args)
        w._save_proxies()
        w._pick_proxy("two", a.id)
        self.assertEqual(next(x for x in self.saved()["proxy"]["list"] if x["name"] == "家裡")["backup"], b.id)

        def words():
            self.settle()
            return "\n".join(x.text() for x in w.site_scroll.widget().findChildren(QLabel) if x.isVisibleTo(w))
        w._show_site("")
        self.assertIn("備用：公司", words())
        with mock.patch.object(Route, "check", lambda r: "dead" if r.proxy.name == "家裡" else "ok"), mock.patch("core.failover.GAP", 0.01), \
                mock.patch("core.notify.show", return_value=True) as show:
            self.assertTrue(w.dl.route_of("two").settle(threading.Event()))
            end = time.monotonic() + 5
            while not show.called and time.monotonic() < end:
                self.app.processEvents()
        self.assertIn("先改用備用的「公司」", show.call_args[0][1])
        self.assertIn("現在用備用的「公司」", words())
        badges = {r.key: r.badge.text() for i in range(w.site_rows.count()) for r in [w.site_rows.itemAt(i).widget()]}
        self.assertEqual((badges["two"], badges["one"]), ("用備用的", ""))
        next(x for x in w.site_scroll.widget().findChildren(QPushButton) if x.text() == "現在換回來" and x.isVisibleTo(w)).click()
        self.settle()
        self.assertEqual(w.dl.route_of("two").proxy.name, "家裡")

    def test_test_button(self):
        w = self.open()
        w.proxies.put("家裡", "http", "127.0.0.1", 1)
        with mock.patch("core.speedtest.measure", return_value=speedtest.Result(0.1, 5, sites={"one": True})):
            w._on_speedtest()
            end = time.monotonic() + 10
            while w._speedtest is not None and time.monotonic() < end:
                self.app.processEvents()
        self.assertIsNone(w._speedtest)
        self.assertEqual(len(w._tested), 2, "直接連也一起測，才有得比")
        self.settle()

    def test_ai_only_sees_whether(self):
        from core.ai_tools import TOOLS
        w = self.open()
        p = w.proxies.put("家裡", "http", "10.9.8.7", 4321, "somebody", WORD)
        w._pick_proxy("two", p.id)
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
