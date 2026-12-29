"""每週檢查網站：預設不看、多久看一次、什麼才算壞、壞了只講一次。用假的，不連網路。"""

import time
from unittest import mock

from core.site_check import BLOCKED, CHANGED, SiteChecker, Step
from engine.site_watch import DAY, WEEK
from tests.test_manage import ManageCase

GOOD = [Step(""), Step(""), Step(""), Step("")]
SHUT, ODD = [Step(BLOCKED, "x")], [Step(""), Step(CHANGED, "x")]


class SiteWatchTest(ManageCase):
    def setUp(self):
        super().setUp()
        self.now, self.answers, self.asked = time.time(), {}, []
        cfg = self.w.registry.sites["fake"]
        self.sites = {k: mock.Mock(key=k, enabled=True) for k in ("one", "two")}
        for k, c in self.sites.items():
            c.name = k
            self.w.registry.sites[k] = c

        def try_site(cfg, _url, _search, _gate, _cancel):
            self.asked.append(cfg.key)
            answers = self.answers.get(cfg.key, [GOOD])
            return answers.pop(0) if len(answers) > 1 else answers[0]
        self.told = []
        for target, value in (("core.site_check.try_site", try_site), ("core.site_check.AGAIN", 0.0), ("engine.site_watch.COMICS", self.sites),
                              ("core.site_check.COMICS", dict.fromkeys(self.sites, "")), ("engine.site_watch.time.time", lambda: self.now),
                              ("engine.site_watch.notify.show", lambda _t, text, _c: bool(self.told.append(text)) or True)):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(self.w, "_watching", return_value=False)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: [self.w.registry.sites.pop(k, None) for k in self.sites])
        self.assertTrue(cfg.enabled)

    def look(self, later=0):
        """過 later 秒之後看一次，回傳問了哪些網站。"""
        self.now += later
        self.asked.clear()
        self.w._site_week()
        self.pump(lambda: self.w._site_checker is None)
        return sorted(self.asked)

    def on(self):
        self.w._settings["site_check"] = True

    def test_off_until_asked_then_once_a_week(self):
        self.assertEqual(self.look(), [], "預設關著")
        self.on()
        self.assertEqual(self.look(), ["one", "two"], "沒有試過的漫畫的網站（自己加的）不看")
        self.assertEqual((self.look(DAY), self.look(WEEK)), ([], ["one", "two"]))
        self.assertEqual(self.told, [], "都好的不用講")
        self.assertIn("都能用", self.w.site_check_hint.text())

    def test_broken_site_is_told_once_and_watched_daily(self):
        self.on()
        self.answers["two"] = [ODD]
        self.assertEqual(self.look(), ["one", "two", "two"], "沒過的再試一次才算")
        self.assertEqual(len(self.told), 1)
        self.assertIn("two", self.told[0])
        self.assertIn("two", self.w.site_check_hint.text())
        self.assertEqual((self.look(3600), self.look(DAY)), ([], ["two", "two"]), "壞的每天看，好的不多問")
        self.assertEqual(len(self.told), 1, "講過了")
        self.answers.clear()
        self.assertEqual((self.look(DAY), self.look(DAY)), (["two"], []))
        self.assertIn("都能用", self.w.site_check_hint.text())

    def test_not_the_sites_fault(self):
        self.on()
        self.answers["one"] = [SHUT, GOOD]
        self.look()
        self.assertEqual(self.told, [], "剛好斷一下")
        self.answers["one"] = [SHUT]
        with mock.patch("core.proxy.Route.online", return_value=False):
            self.look(WEEK)
        self.assertEqual((self.told, self.w._site_seen()["bad"]), ([], {}), "是我們斷線")

    def test_waits_for_downloads_and_respects_a_busy_site(self):
        self.on()
        busy = mock.Mock(_submitted=True)
        self.w.dl.tasks.append(busy)
        self.assertEqual(self.look(), [])
        self.w.dl.tasks.remove(busy)
        self.w.dl.gate_of("one")._until = time.monotonic() + 100
        self.assertEqual(self.look(), ["two"])

    def test_broken_settings_and_removed_sites(self):
        self.on()
        for junk in (5, {"bad": 3, "at": "x"}, {"bad": {"gone": "x"}, "at": self.now, "week": self.now}):
            self.w._settings["site_seen"] = junk
            self.w._refresh_site_check()
            self.look(DAY)
        self.assertEqual(self.told, [])

    def test_closing_while_checking(self):
        def slow(_cfg, _url, _search, _gate, cancel):
            cancel.wait(20)
            return SHUT
        with mock.patch("core.site_check.try_site", slow):
            c = SiteChecker([(self.sites["one"], self.w.dl.gate_of("one"))])
            got = []
            c.result.connect(got.append)
            c.start()
            c.cancel.set()
            self.assertTrue(c.wait(3000))
            self.assertEqual(got, [], "關掉時沒看完的，不能當成壞了")
