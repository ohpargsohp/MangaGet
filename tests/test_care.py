"""v35：新話突然暴增先問、斷網等它回來、健檢。"""

import threading
import time
import unittest
from unittest import mock

from PySide6.QtCore import Qt

from core import health, net, sudden
from core.download_manager import TaskState
from core.health import Facts, check
from core.http_gateway import HttpPolicy
from core.parser_engine import Chapter
from core.site_registry import SiteConfig
from core.updates import UpdateBook, UpdateChecker
from gui.health_dialog import HealthDialog
from gui.odd_dialog import OddDialog
from tests.helper import Case, FakeSite, qt_app
from tests.test_manage import ManageCase
from tests.test_updates import chapters

DAY = 86400


def renamed(*numbers):
    return [Chapter(f"Ch.{n}", f"https://b.com/x/{n}") for n in numbers]


class JudgeTest(unittest.TestCase):
    def odd(self, known, fresh, days=1.0):
        got, why = sudden.judge([c.title for c in chapters(*known)], fresh, days)
        self.assertEqual(bool(got), bool(why))
        return [c.title for c in got]

    def test_normal_news_passes(self):
        for fresh in (chapters(121), chapters(121, 122, 123), chapters(*range(121, 131)), chapters(130), chapters(5),
                      [Chapter("番外篇", "x")], renamed(3, 4)):
            self.assertEqual(self.odd(range(1, 121), fresh), [], [c.title for c in fresh])

    def test_whole_list_renamed_keeps_the_real_news(self):
        self.assertEqual(self.odd(range(1, 121), renamed(*range(1, 122))), [f"Ch.{n}" for n in range(1, 121)])

    def test_jump_holds_only_what_is_after_it(self):
        self.assertEqual(self.odd(range(1, 121), chapters(121, 148, 149)), ["第148話", "第149話"])

    def test_many_at_once_depends_on_how_long_ago(self):
        fresh = chapters(*range(121, 151))
        self.assertEqual(len(self.odd(range(1, 121), fresh, days=1)), 30)
        self.assertEqual(self.odd(range(1, 121), fresh, days=30), [], "一個月沒開，30 話很正常")

    def test_no_numbers_and_nothing_known(self):
        self.assertEqual(self.odd([], [Chapter("上篇", "a"), Chapter("第500話", "b")]), [])

    def test_big_lists_are_quick(self):
        start = time.monotonic()
        self.odd(range(1, 3001), renamed(*range(1, 3001)))
        self.assertLess(time.monotonic() - start, 1.5)


class BookTest(Case):
    def setUp(self):
        super().setUp()
        self.b = UpdateBook(self.dir / "updates.json")
        self.b.record("u", chapters(*range(1, 121)))

    def test_held_until_decided_and_survives_restart(self):
        self.assertEqual(self.b.record("u", renamed(*range(1, 121))), [])
        self.assertEqual((len(self.b.held("u")), len(self.b.new("u"))), (120, 0))
        self.b.save()
        b = UpdateBook(self.dir / "updates.json")
        b.record("u", renamed(*range(1, 122)))              # 還沒決定又檢查一次：真的新話照樣提醒
        self.assertEqual((len(b.held("u")), [c.title for c in b.new("u")]), (120, ["Ch.121"]))
        self.assertIn("120", b.why("u"))
        b.dismiss("u")
        b.record("u", renamed(*range(1, 122)))
        self.assertEqual((b.held("u"), b.why("u"), len(b.new("u"))), ([], "", 1), "略過之後不再提")

    def test_site_puts_it_back(self):
        self.b.record("u", renamed(*range(1, 121)))
        self.b.record("u", chapters(*range(1, 122)))
        self.assertEqual((self.b.held("u"), [c.title for c in self.b.new("u")]), ([], ["第121話"]))

    def test_accept_took_and_seen(self):
        self.b.record("u", renamed(*range(1, 121)))
        self.b.took("u", renamed(1, 2))
        self.assertEqual(len(self.b.held("u")), 118)
        self.b.accept("u")
        self.assertEqual((len(self.b.new("u")), self.b.held("u")), (118, []))
        self.b.seen("u", renamed(*range(1, 121)))
        self.assertEqual(self.b.new("u"), [])

    def test_slowly_piling_up_is_fine(self):
        """每次多幾話、一直沒去看，加起來很多也不是突然。"""
        for top in range(125, 200, 5):
            self.b.record("u", chapters(*range(1, top + 1)))
        self.assertEqual((len(self.b.new("u")), self.b.held("u")), (75, []))

    def test_long_break_and_old_data(self):
        """v34 存的沒有 good，用 checked 算；失敗的那幾次不算檢查過。"""
        book = self.b._books["u"]
        book.pop("good")
        book["checked"] = time.time() - 60 * DAY
        self.assertEqual(len(self.b.record("u", chapters(*range(1, 171)))), 50)
        book["good"] = time.time() - 60 * DAY
        self.b.fail("u", "HTTP 503")
        self.assertEqual(len(self.b.record("u", chapters(*range(1, 221)))), 100)

    def test_moving_to_another_site_is_not_suspicious(self):
        self.b.move("u", "v", chapters(*range(1, 201), base="https://b.com/"))
        self.assertEqual((len(self.b.new("v")), self.b.held("v")), (80, []))


class NetTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(net.down.clear)
        self.addCleanup(setattr, net, "_last", (0.0, True))

    def test_reach(self):
        site = FakeSite()
        self.addCleanup(site.close)
        self.assertTrue(net.reach("127.0.0.1", site.server.server_port))
        with mock.patch("socket.create_connection", side_effect=ConnectionRefusedError):
            self.assertTrue(net.reach("x", 1), "被拒絕代表路是通的")
        with mock.patch("socket.create_connection", side_effect=TimeoutError):
            self.assertFalse(net.reach("x", 1))

    def test_proxy_is_asked_instead(self):
        with mock.patch("core.net.getproxies", return_value={"https": "http://proxy.local:8080"}):
            self.assertEqual(net.proxy(), ("proxy.local", 8080))
        with mock.patch("core.net.getproxies", return_value={}):
            self.assertIsNone(net.proxy())

    def test_answer_is_shared_for_a_moment(self):
        net._last = (0.0, True)
        with mock.patch("core.net.look", side_effect=[False, True]) as look:
            self.assertEqual([net.online(), net.online()], [False, False])
            self.assertEqual(look.call_count, 1)

    def test_wait_back(self):
        with mock.patch("core.net.AGAIN", 0.02), mock.patch("core.net.online", side_effect=[False, False, True]):
            self.assertTrue(net.wait_back(threading.Event()))
        with mock.patch("core.net.AGAIN", 0.02), mock.patch("core.net.online", return_value=False):
            self.assertFalse(net.wait_back(threading.Event(), most=0.1))
            stop = threading.Event()
            threading.Timer(0.05, stop.set).start()
            self.assertFalse(net.wait_back(stop))

    def test_sign_comes_down_when_nobody_waits(self):
        """真的遇過：斷網時按停止，或等到放棄，之後網路好了還一直說「網路斷了」。"""
        def wait(stop, most=float("inf")):
            t = threading.Thread(target=net.wait_back, args=(stop, most))
            t.start()
            return t
        with mock.patch("core.net.AGAIN", 0.02), mock.patch("core.net.online", return_value=False):
            self.assertFalse(net.wait_back(threading.Event(), most=0.1))
            self.assertFalse(net.down.is_set(), "等到放棄")
            one, two = threading.Event(), threading.Event()
            a, b = wait(one), wait(two)
            self.assertTrue(net.down.wait(5))
            end = time.monotonic() + 5
            while net._waiting < 2 and time.monotonic() < end:
                time.sleep(0.01)
            one.set()
            a.join(5)
            self.assertTrue(net.down.is_set(), "還有一個在等")
            with net._lock:                         # 別人正在問網路，要好幾秒
                two.set()
                b.join(5)
                self.assertFalse(b.is_alive(), "按停止不能跟著等")
            self.assertFalse(net.down.is_set(), "都不等了")


class Offline:
    """假裝網路斷了：網站回 503，也連不到外面；back() 之後都恢復。"""

    def __init__(self, case, site):
        self.site, self.out = site, True
        for p in (mock.patch("core.net.look", lambda: not self.out), mock.patch("core.net.AGAIN", 0.05), mock.patch("core.net.FRESH", 0.0)):
            p.start()
            case.addCleanup(p.stop)
        case.addCleanup(net.down.clear)
        case.addCleanup(setattr, net, "_last", (0.0, True))         # 別把「斷了」留給下一個測試
        site.down = True

    def back(self):
        self.site.down = self.out = False


class OfflineCheckTest(Case):
    def setUp(self):
        super().setUp()
        qt_app()
        self.site, self.got = FakeSite(), []
        self.addCleanup(self.site.close)
        self.site.comics = dict.fromkeys(range(1, 7), 3)
        self.net = Offline(self, self.site)

    def start(self):
        cfg = SiteConfig.from_dict("fake", {"name": "fake", "list_item": "a"})
        c = UpdateChecker([(f"{self.site.url}/m/{n}", cfg) for n in range(1, 7)], HttpPolicy(backoff_base=0.01), pace=lambda _c: (2, 0))
        c.result.connect(lambda *a: self.got.append(a), Qt.DirectConnection)
        c.start()
        self.addCleanup(c.wait)
        return c

    def test_goes_on_when_the_net_is_back(self):
        c = self.start()
        time.sleep(0.5)
        self.assertEqual((self.got, net.down.is_set()), ([], True), "網路斷了不能怪網站")
        self.net.back()
        self.assertTrue(c.wait(10000))
        self.assertEqual([len(r[1]) for r in self.got], [3] * 6)
        self.assertFalse(c.offline or net.down.is_set())

    def test_gives_up_quietly(self):
        with mock.patch("core.updates.NET_WAIT", 0.2):
            c = self.start()
            self.assertTrue(c.wait(10000))
        self.assertEqual((self.got, c.offline), ([], True), "一部都不能記成檢查失敗，下一輪才會再問")


class CareWindowTest(ManageCase):
    """整個視窗一起跑。"""

    def odd(self, n=60, comic=1):
        """書籤裡的一部，網站上突然多了 n 話。"""
        w, url = self.w, f"{self.site.url}/m/{comic}"
        rec = w._new_record(f"漫畫{comic}", url, w.registry.sites["fake"])
        w.bookmarks.add(rec, dedup_key="url")
        w.shelf.add(rec | {"path": str(self.dir / "Comic" / f"漫畫{comic}")})
        w.updates.record(url, [Chapter(f"第{i}話", f"{self.site.url}/c/{comic * 1000 + i}") for i in range(1, 4)])
        self.site.comics[comic] = n
        w._start_check([url])
        self.pump(lambda: w._checker is None)
        return url

    def ask(self, tool, **args):
        got, t = [], None

        def go():
            try:
                got.append(self.w.ai.tools[tool](args, "test"))
            except Exception as exc:  # noqa: BLE001
                got.append(exc)
        t = threading.Thread(target=go)
        t.start()
        self.pump(lambda: got)
        t.join()
        return got[0]

    def test_bookmarks_page_and_skip_with_undo(self):
        w, url = self.w, self.odd()
        w._go(3)
        self.assertEqual((len(w.updates.held(url)), w.updates.new(url), w.odd_bar.isHidden(), w.grab_btn.isEnabled()), (57, [], False, False))
        self.assertEqual(w._new_jobs(), [], "抓全部新話不能把它們帶進去")
        dlg = OddDialog(w, w._held_books())
        self.addCleanup(dlg.close)
        self.assertEqual(len(dlg.chosen()), 1)
        with mock.patch("gui.main_window.OddDialog", return_value=dlg), mock.patch.object(dlg, "exec", lambda: dlg._decide("drop") or 1):
            w._on_look_odd()
        self.assertEqual((w.updates.held(url), w.odd_bar.isHidden()), ([], True))
        w.toast._undo()
        self.assertEqual((len(w.updates.held(url)), w.odd_bar.isHidden()), (57, False))

    def test_take_downloads_them(self):
        w, url = self.w, self.odd(20)
        w.dl.start_task = lambda t: None
        dlg = OddDialog(w, w._held_books())
        self.addCleanup(dlg.close)
        with mock.patch("gui.main_window.OddDialog", return_value=dlg), mock.patch.object(dlg, "exec", lambda: dlg.accept() or 1):
            w._on_look_odd()
        self.assertEqual([len(t.chapters) for t in w.dl.tasks], [17])
        self.assertEqual((w.updates.held(url), w.updates.new(url)), ([], []))

    def test_ai_is_told_and_the_user_is_always_asked(self):
        w, url = self.w, self.odd()
        w.dl.start_task = lambda t: None
        row = self.ask("list_shelf", show="new")["manga"][0]
        self.assertEqual(row["held_back"]["count"], 57)
        got = self.ask("download_new")
        self.assertEqual((got["status"], got["held_back"][0]["count"]), ("nothing_to_do", 57))
        self.assertEqual(self.ask("review_new", action="list")["manga"][0]["id"], url)
        w._settings["ai"] = {"on": True, "allow": {"download": "do"}, "big": 0}
        with mock.patch.object(w.ask_box, "next", create=True):
            got = self.ask("review_new", action="accept", ids=[url])
        self.assertEqual((got["status"], w.dl.tasks), ("waiting_for_user", []), "就算設成直接做也要問")
        w.desk.decide(w.desk.waiting()[0], True)
        self.assertEqual([len(t.chapters) for t in w.dl.tasks], [57])
        self.odd(comic=2)
        got = self.ask("review_new", action="dismiss", ids=[f"{self.site.url}/m/2"])
        self.assertEqual((got["dismissed"], w.updates.held(f"{self.site.url}/m/2")), (57, []))

    def test_download_waits_for_the_net_and_loses_nothing(self):
        w = self.w
        gone = Offline(self, self.site)
        cfg = w.registry.sites["fake"]
        t = w.dl.add_task(cfg, "T", [Chapter(f"第{n}話", f"{self.site.url}/c/{n}") for n in range(1, 6)], self.dir / "out", "")
        w.dl.start_task(t)
        self.pump(lambda: "網路斷了" in t.message, 30)
        self.assertEqual((t.state, t.done_chapters), (TaskState.RUNNING, 0))
        self.assertIn("Offline", self.ask("get_status")["network"])
        gone.back()
        self.pump(lambda: t.state == TaskState.DONE, 30)
        self.assertEqual((t.ok_chapters, t.why, net.down.is_set()), (5, {}, False))

    def test_stop_while_waiting(self):
        w = self.w
        Offline(self, self.site)
        t = w.dl.add_task(w.registry.sites["fake"], "T", [Chapter("第1話", f"{self.site.url}/c/1")], self.dir / "out", "")
        w.dl.start_task(t)
        self.pump(lambda: "網路斷了" in t.message, 30)
        w.dl.stop_task(t)
        self.pump(lambda: t.state == TaskState.STOPPED, 3)

    def test_dead_site_with_working_net_still_gives_up(self):
        w = self.w
        self.site.down = True
        t = w.dl.add_task(w.registry.sites["fake"], "T", [Chapter(f"第{n}話", f"{self.site.url}/c/{n}") for n in range(1, 9)], self.dir / "o", "")
        w.dl.start_task(t)
        self.pump(lambda: t.state == TaskState.PARTIAL, 60)
        self.assertEqual(t.done_chapters, 2, "第 3 話失敗時就停")

    def test_health_dialog_and_tool(self):
        w = self.w
        self.odd()
        with mock.patch("core.health._tasks_xml", return_value=""), mock.patch("core.ai_apps.find", return_value=[]):
            dlg = HealthDialog(w)
            self.addCleanup(dlg.close)
            self.pump(lambda: dlg.findings)
            self.assertIn("漫畫1", " ".join(str(f.args) for f in dlg.findings), "畫面上看得到是哪一部")
            self.assertNotIn("漫畫1", dlg.report(), "複製出去的會貼到公開的地方")
            self.assertNotIn(str(self.dir), dlg.report())
            dlg._copy()
            got = self.ask("check_health")
        levels = {c["check"]: c["level"] for c in got["checks"]}
        self.assertEqual((levels["new_chapters"], levels["data_files"], levels["internet"], levels["site"]), ("warn", "ok", "ok", "ok"))
        self.assertGreaterEqual(got["problems"], 1)


class HealthTest(Case):
    def facts(self, **more):
        return Facts(**{"base": self.dir, "root": self.dir / "Comic"} | more)

    def look(self, xml="", **more):
        with mock.patch("core.health._tasks_xml", return_value=xml), mock.patch("core.ai_apps.find", return_value=[]):
            return {f.what: f for f in check(self.facts(**more))}

    def test_fresh_folder_is_fine(self):
        got = self.look()
        self.assertEqual([f.what for f in got.values() if f.level != "ok" and f.what != "download_folder"], [])

    def test_data_files(self):
        (self.dir / "shelf.json").write_text("[{", encoding="utf-8")
        got = self.look()["data_files"]
        self.assertEqual((got.level, got.args["names"]), ("bad", ["shelf.json"]))
        (self.dir / "shelf.json").write_text("[]", encoding="utf-8")
        (self.dir / "shelf.json.broken").write_text("[{", encoding="utf-8")
        self.assertEqual(self.look()["data_files"].level, "warn")
        with mock.patch("core.health.tempfile.TemporaryFile", side_effect=PermissionError(13, "no")):
            self.assertEqual(self.look()["data_files"].level, "bad")

    def test_copied_report_has_nothing_personal(self):
        """會貼到公開的 Issues：漫畫名稱、代理名稱、檔案位置都不能在裡面，但要說得出是哪一種系統。"""
        secret, node = "我的漫畫", mock.Mock(down=True)
        way = mock.Mock(chain=None, node=node)
        way.proxy.name = secret
        (self.dir / "mangaget.log").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [ERROR] x: {secret} 壞了\n", encoding="utf-8")
        with mock.patch("core.health.Route.check", return_value="dead"), mock.patch("core.health.net.online", return_value=True), \
                mock.patch("core.health._tasks_xml", return_value=f"<Command>{self.dir / secret / 'mangaget-cli.exe'}</Command>"), \
                mock.patch("core.ai_apps.find", return_value=[]):
            (self.dir / "有").mkdir()
            got = check(self.facts(root=self.dir / secret, cbz_root=self.dir / secret, failed=[secret], held=[secret], routes={"a": way},
                                   folders=[(secret, self.dir / "有" / "沒有")]))
        shown = "\n".join(f.text.format(**f.args) for f in got)
        self.assertGreaterEqual(shown.count(secret), 6, "這個測試要真的有東西可以漏")
        said = "\n".join(f.to_share() for f in got)
        self.assertNotIn(secret, said)
        self.assertNotIn(str(self.dir), said)
        self.assertIn(health.system(), said)

    def test_disk_space(self):
        for free, level in ((1e8, "bad"), (3e9, "warn"), (5e10, "ok")):
            with mock.patch("core.health.shutil.disk_usage", return_value=mock.Mock(free=free)):
                self.assertEqual(self.look()["download_folder"].level, level)

    def test_missing_folders(self):
        (self.dir / "a").mkdir()
        got = self.look(folders=[("在", self.dir / "a" / "在"), ("不在", self.dir / "nowhere" / "不在")])["shelf_folders"]
        self.assertEqual((got.level, got.args["names"]), ("warn", ["不在"]))

    def test_sites_and_net(self):
        with mock.patch("core.net.reach", lambda host, _port: host != "dead.com"), mock.patch("core.health.system_proxy", return_value=None):
            got = [f for f in check(self.facts(sites=[("A", "https://dead.com", 5, 0), ("B", "b.com", 4, 3), ("C", "c.com", 4, 1)]))
                   if f.what == "site"]
        self.assertEqual([f.level for f in got], ["bad", "warn", "ok"])
        with mock.patch("core.health.net.online", return_value=False):
            got = self.look(sites=[("A", "a.com", 1, 1)])
        self.assertEqual((got["internet"].level, "site" in got), ("bad", False), "沒網路就不要怪網站")

    def test_schedule(self):
        here = self.dir / "mangaget-cli.exe"
        xml = f"<Exec><Command>notepad.exe</Command></Exec><Exec><Command>\"{here}\"</Command></Exec>"
        self.assertEqual(self.look(xml, ai_on=True, ai_open=True)["schedule"].level, "bad", "程式不在了")
        here.touch()
        self.assertEqual(self.look(xml, ai_on=True, ai_open=True)["schedule"].level, "ok")
        self.assertEqual(self.look(xml)["schedule"].level, "bad", "開關關著，排程做不了事")
        other = self.dir / "old"
        other.mkdir()
        (other / "mangaget-cli.exe").touch()
        self.assertEqual(self.look(xml.replace(str(here), str(other / "mangaget-cli.exe")), ai_on=True, ai_open=True)["schedule"].level, "warn")
        self.assertNotIn("schedule", self.look("<Command>calc.exe</Command>"))

    def test_ai_apps(self):
        apps = [mock.Mock(), mock.Mock()]
        apps[0].name, apps[1].name = "A", "B"
        for states, want in ((["no", "missing"], ["ok"]), (["here", "no"], ["ok"]), (["here", "other"], ["ok", "warn"]), (["other", "no"], ["warn"])):
            with mock.patch("core.ai_apps.find", return_value=apps), mock.patch("core.ai_apps.state", side_effect=states):
                self.assertEqual([f.level for f in health._ai(self.facts(ai_on=True, ai_open=True))], want, states)
        self.assertEqual([f.level for f in health._ai(self.facts(ai_on=True, waiting=2))], ["bad"])

    def test_log_errors(self):
        now, old = time.strftime("%Y-%m-%d %H:%M:%S"), "2020-01-01 00:00:00"
        (self.dir / "mangaget.log").write_text(
            f"{old} [ERROR] MainThread: 舊的\n{now} [WARNING] 抓圖_0: 單張下載失敗\n{now} [ERROR] Dummy-1: 壞掉了\nTraceback…\n", encoding="utf-8")
        got = self.look()["errors"]
        self.assertEqual((got.level, got.args["n"], got.args["what"]), ("warn", 1, "壞掉了"))

    def test_reads_the_time_we_write(self):
        """日誌的時間格式改了，健檢要跟著認得，不然永遠說沒有錯誤。"""
        import logging

        from core import applog, updater
        line = applog._Lines("%(asctime)s [%(levelname)s] %(threadName)s: %(message)s").format(
            logging.LogRecord("x", logging.ERROR, "", 0, "壞掉了", (), None))
        self.assertRegex(line, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d \[ERROR\]")
        (self.dir / "mangaget.log").write_text(line + "\n", encoding="utf-8")
        updater._Log(self.dir).info("更新")
        got = self.look()["errors"]
        self.assertEqual((got.level, got.args["n"], got.args["what"]), ("warn", 1, "壞掉了"))

    def test_one_broken_check_does_not_stop_the_rest(self):
        with mock.patch("core.health.has_disk", side_effect=RuntimeError("boom")):
            got = self.look()
        self.assertEqual(got["download_folder"].level, "warn")
        self.assertIn("errors" if (self.dir / "mangaget.log").exists() else "downloads", got)


if __name__ == "__main__":
    unittest.main()
