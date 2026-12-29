"""引擎、無頭版、交接、指令版、整批重掃（v33）。用本機假網站，不開畫面。"""

import contextlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from core import chapter_store as cs
from core import cli, mcp
from core import spawn as spawn_module
from core.ai_tools import REMIND, REMIND_KEY, TOOLS
from core.download_manager import TaskState
from tests.helper import ROOT, Case
from tests.test_sources import TwoSites
from tests.test_verify import VerifyCase


class BoundaryTest(Case):
    def test_engine_never_loads_the_screen(self):
        """沒有螢幕、沒有人登入時也要能跑。"""
        code = "import sys, engine.headless; print([m for m in sys.modules if m.startswith('gui') or 'QtWidgets' in m or 'QtGui' in m])"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "[]")

    def test_cli_never_loads_qt(self):
        code = "import sys, core.cli; print([m for m in sys.modules if 'PySide6' in m])"
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True).stdout.strip(), "[]")

    def test_note(self):
        self.assertFalse(mcp.quietly(self.dir, ["x"]))
        self.assertTrue(mcp.quietly(self.dir, ["x", "--headless"]))
        note = self.dir / mcp.NOTE
        note.touch()
        self.assertTrue(mcp.quietly(self.dir, ["x"]))
        self.assertFalse(mcp.quietly(self.dir, ["x"]), "只算一次")
        note.touch()
        os.utime(note, (1, 1))
        self.assertFalse(mcp.quietly(self.dir, ["x"]), "很久以前留下的不算")


class HeadlessTest(VerifyCase):
    """同一個資料夾，先無頭版、再視窗。"""

    def setUp(self):
        super().setUp()
        self.w._set_ai(True)
        self.w.close()
        self.h = self.start()

    def start(self):
        from engine.headless import Headless
        h = Headless(self.dir)
        h.gw.policy.backoff_base = 0.01
        h.begin()
        self.addCleanup(h.leave)
        return h

    def tool(self, name, **args):
        box = []
        threading.Thread(target=lambda: box.append(mcp.Window(self.dir).ask(name, args, "test")), daemon=True).start()
        self.pump(lambda: box)
        self.assertNotIn("error", box[0])
        return box[0]["result"]

    def window(self):
        """使用者打開視窗：請無頭版讓位，再接手。"""
        gone = []
        threading.Thread(target=lambda: gone.append(mcp.make_way(self.dir)), daemon=True).start()
        with mock.patch("engine.headless.QCoreApplication.quit"):
            self.pump(lambda: gone and self.h._closing)
        self.assertEqual(gone, [True])
        self.w = self.open()
        self.w.after_start(False)
        return self.w

    def test_downloads_without_a_window(self):
        self.site.comics = {1: 3}
        t = self.tool("download", id=self.url(1), chapters=["missing"])["task"]
        r = self.tool("get_status", tasks=[t], wait=20)
        self.assertEqual((r["finished"][0]["chapters"], cs.count_saved(self.comic)), ("3/3", (3, 0)))
        self.assertEqual(len(self.tool("list_shelf")["manga"]), 1)
        self.assertEqual(self.tool("verify_chapters", action="start", ids=[self.url(1)])["status"], "done")
        self.pump(lambda: not self.h._verifiers)

    def test_window_takes_over_a_running_download(self):
        self.site.comics = {1: 3}
        self.site.rules = {(1002, 3): "hang"}
        self.tool("download", id=self.url(1), chapters=["missing"])
        self.pump(lambda: (1002, 3) in self.site.hits)
        stuck = time.monotonic() + 0.3                      # 假網站先記下有人來要，才看規則；等它真的卡住
        self.pump(lambda: time.monotonic() > stuck)
        self.site.rules = {}
        w = self.window()                                   # 卡住的那張圖還沒回來就交接
        self.site.release.set()
        self.pump(lambda: w.dl.tasks and w.dl.tasks[0].state == TaskState.DONE)
        self.assertEqual(cs.count_saved(self.comic), (3, 0))
        self.assertLessEqual(sum(h[0] == 1001 for h in self.pages()), 5, "抓好的那一話不重抓")
        self.assertTrue(w.resume_bar.isHidden())
        self.assertFalse(w.ai.headless)

    def test_window_does_not_make_way(self):
        w = self.window()
        got = []
        threading.Thread(target=lambda: got.append(mcp.make_way(self.dir)), daemon=True).start()
        self.pump(lambda: got)
        self.assertEqual((got, w._closing), ([False], False), "視窗不能被請走")

    def test_request_waits_for_a_window(self):
        self.site.comics = {1: 1}
        self.tool("download", id=self.url(1), chapters=["1"])
        self.pump(lambda: self.h.dl.tasks[0].state == TaskState.DONE)
        r = self.tool("delete_files", ids=[self.url(1)])
        self.assertEqual(r["status"], "waiting_for_user")
        self.assertIn("No MangaGet window is open", r["next"])
        n = r["request"]
        with mock.patch("engine.headless.QCoreApplication.quit"):       # 自己結束又被叫起來，申請還在
            self.h.leave()
        self.h = self.start()
        self.assertEqual(self.tool("check_request", request=n, wait=0)["status"], "waiting_for_user")
        w = self.window()
        self.pump(w.ask_box.isVisible)
        self.assertEqual([q.number for q in w.desk.waiting()], [n])
        self.assertTrue(self.comic.exists())
        w.desk.decide(w.desk.waiting()[0], True)
        self.assertFalse(self.comic.exists())
        self.assertEqual(self.tool("check_request", request=n, wait=0)["status"], "done")
        self.assertEqual(sum("回收筒" in x["text"] for x in w.desk.rows()), 1, "紀錄只有一筆")
        self.assertFalse((self.dir / "ai_waiting.json").exists())

    def test_request_that_no_longer_applies(self):
        self.shelve()
        self.loose("第1話", (1,))
        # shelve() 寫在已經關掉的視窗上，無頭版要重新讀
        with mock.patch("engine.headless.QCoreApplication.quit"):
            self.h.leave()
        self.h = self.start()
        n = self.tool("delete_files", ids=[self.url(1)])["request"]
        self.to_bin(self.comic)
        w = self.window()
        self.pump(lambda: n in w.desk.requests)
        self.assertEqual((w.desk.waiting(), self.tool("check_request", request=n, wait=0)["status"]), ([], "nothing_to_do"))

    def test_leaves_when_idle(self):
        with mock.patch("engine.headless.IDLE", 0.3), mock.patch("engine.headless.QCoreApplication.quit") as quit_:
            self.h.ai.used = time.monotonic()
            self.h._idle_look()
            self.assertFalse(self.h._closing)
            self.site.comics = {1: 1}
            self.site.rules = {(1001, 1): "hang"}
            self.tool("download", id=self.url(1), chapters=["1"])
            self.h.ai.used = self.h._idle_since = 0
            self.h._idle_look()
            self.assertFalse(self.h._closing, "還在抓就不能走")
            self.site.release.set()
            self.pump(lambda: not self.h.working())
            self.h.ai.used = self.h._idle_since = 0
            self.h._idle_look()
            self.assertTrue(self.h._closing and quit_.called)
        self.assertFalse((self.dir / ".ai.json").exists())

    def test_show_window(self):
        with mock.patch("engine.headless.spawn") as spawn, mock.patch("core.desktop.join"), mock.patch("core.desktop.has_screen", return_value=True):
            spawn.return_value.wait.side_effect = subprocess.TimeoutExpired("x", 1)
            self.assertEqual(self.tool("show_window")["status"], "opening")
            self.assertTrue(spawn.called)
            with mock.patch("engine.headless.on_desktop", return_value=False):
                self.assertEqual(self.tool("show_window")["status"], "nobody_signed_in" if sys.platform == "win32" else "no_screen")
            if sys.platform.startswith("linux"):
                spawn.return_value.wait.side_effect = None
                self.assertEqual(self.tool("show_window")["status"], "did_not_open", "一開就關掉的，不能說正在打開")
        self.window()
        self.assertEqual(self.tool("show_window")["status"], "shown")


class ProcessTest(VerifyCase):
    """真的開一個程式：指令 → 無頭版 → 下載 → 視窗請它讓位。"""

    def test_from_command_to_files(self):
        self.site.comics = {1: 2}
        self.w._set_ai(True)
        self.w.close()
        code = f"import sys, pathlib, main; d = pathlib.Path({str(self.dir)!r}); main.get_base_dir = main.get_resource_dir = lambda: d; sys.exit(main.main())"
        started = []

        def spawn(*_a, **_k):
            started.append(subprocess.Popen([sys.executable, "-c", code, "--headless"], cwd=ROOT))
        self.addCleanup(lambda: [p.kill() for p in started if p.poll() is None])
        box = []
        with mock.patch("core.mcp.spawn", spawn), mock.patch("builtins.print") as said:
            t = threading.Thread(target=lambda: box.append(cli.main(self.dir, ["download", self.url(1), "missing", "--wait", "--json"])))
            t.start()
            self.pump(lambda: box, 60)
            self.assertEqual(box, [cli.OK])
            got = json.loads(said.call_args_list[-1].args[0])
        self.assertEqual((got["finished"][0]["chapters"], cs.count_saved(self.comic), len(started)), ("2/2", (2, 0), 1))
        import main
        from core.one_copy import OneCopy
        only = OneCopy(self.dir)
        self.assertFalse(only.take())
        self.assertTrue(main.take_seat(only, self.dir), "無頭版要讓位")
        self.assertEqual(started[0].wait(10), 0)


class PackagedLinuxTest(Case):
    """打包好的 Linux 版。sys 是假的，所以在 Windows 上也測得到。"""

    def test_the_program_is_called_by_its_own_name(self):
        for system, name in (("win32", "MangaGet.exe"), ("linux", "MangaGet")):
            with mock.patch.object(spawn_module.sys, "platform", system):
                self.assertEqual(spawn_module.program(self.dir), self.dir / name)

    def test_other_programs_do_not_get_our_files(self):
        """LD_LIBRARY_PATH 或 QT_PLUGIN_PATH 傳給瀏覽器、檔案管理員的話，它們可能打不開。"""
        def after(system="linux", frozen=True, **env) -> tuple[dict, dict]:
            with mock.patch.object(spawn_module.sys, "platform", system), mock.patch.object(spawn_module.sys, "frozen", frozen, create=True), \
                    mock.patch.dict(os.environ, env, clear=True):
                spawn_module.tidy_linux()
                first = dict(os.environ)
                spawn_module.tidy_linux(started=True)
                return first, dict(os.environ)
        ours = {"LD_LIBRARY_PATH": "/x/_internal", "QT_PLUGIN_PATH": "/x/plugins"}
        self.assertEqual(after(**ours), ({"QT_PLUGIN_PATH": "/x/plugins"}, {}), "Qt 的要等視窗建好才能拿掉")
        self.assertEqual(after(**ours, LD_LIBRARY_PATH_ORIG="/home/me/lib")[1], {"LD_LIBRARY_PATH": "/home/me/lib"})
        self.assertEqual(after(QT_QPA_PLATFORM="wayland"), ({"QT_QPA_PLATFORM": "xcb"}, {"QT_QPA_PLATFORM": "wayland"}))
        self.assertEqual(after(QT_QPA_PLATFORM="offscreen")[0], {"QT_QPA_PLATFORM": "offscreen"})
        for other in ({"frozen": False}, {"system": "win32"}):
            self.assertEqual(after(**other, **ours)[1], ours)


@unittest.skipIf(sys.platform == "win32", "Windows 的做法不一樣，見 core/spawn.py")
class SpawnTest(Case):
    def test_lives_on_when_the_caller_group_is_killed(self):
        """AI 程式關掉時，會把它叫起來的整組一起結束；無頭版不能跟著不見。"""
        code = ("import sys; from pathlib import Path; from core.spawn import spawn; "
                "print(spawn(Path(sys.executable), '-c', 'import time; time.sleep(30)', leave_job=True).pid)")
        got = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, start_new_session=True, timeout=30)
        pid = int(got.stdout)
        self.addCleanup(os.kill, pid, 9)
        self.assertEqual(os.getpgid(pid), pid)


class CliTest(Case):
    def run_cli(self, *argv, answers):
        asked = []

        class Fake:
            def read_settings(self):
                return {"language": "en", "ai": {"on": True}}

            def ask(self, tool, args, who):
                asked.append((tool, args))
                got = answers[tool]
                got = got.pop(0) if isinstance(got, list) else got
                return got if "error" in got else {"result": got}
        self.addCleanup(lambda: __import__("core.i18n", fromlist=["use"]).use("zh"))
        with mock.patch("builtins.print") as said, mock.patch("core.cli.time.sleep"):
            code = cli.main(self.dir, list(argv), Fake())
        return code, asked, "\n".join(str(c.args[0]) for c in said.call_args_list)

    def test_every_tool_has_a_command(self):
        subs = next(a for a in cli.parser()._actions if a.dest == "tool")
        self.assertEqual({p.get_default("tool") for p in subs.choices.values()}, {t["name"] for t in TOOLS})
        self.assertEqual(set(cli.HELP), {t["name"] for t in TOOLS})
        for bad in ("allow", "approve", "decide", "yes"):
            self.assertNotIn(bad, subs.choices, "不能有「允許」的指令：能下指令的 AI 也叫得到")

    def test_arguments(self):
        for argv, want in (
                (["shelf", "龍珠", "--show", "new"], ("list_shelf", {"text": "龍珠", "show": "new"})),
                (["download", "龍珠", "1-3", "latest 2"], ("download", {"id": "龍珠", "chapters": ["1-3", "latest 2"]})),
                (["download", "a", "1", "--also", '{"id": "b", "chapters": ["missing"]}', '{"id": "c", "chapters": ["2"]}'],
                 ("download", {"id": "a", "chapters": ["1"], "also": [{"id": "b", "chapters": ["missing"]}, {"id": "c", "chapters": ["2"]}]})),
                (["tasks", "pause", "--tasks", "1", "2"], ("manage_downloads", {"action": "pause", "tasks": [1, 2]})),
                (["set", "--no-check-bookmarks-automatically", "--site-speed", '{"site": "dm5"}'],
                 ("change_settings", {"check_bookmarks_automatically": False, "site_speed": {"site": "dm5"}})),
                (["use-site", "a", "b", "--chapters", "5"], ("use_other_site", {"id": "a", "source": "b", "chapters": ["5"]}))):
            code, asked, _out = self.run_cli(*argv, answers={want[0]: {"status": "done"}})
            self.assertEqual((code, asked), (cli.OK, [want]))

    def test_exit_codes(self):
        run = lambda got, *argv: self.run_cli(*argv, answers=got)[0]  # noqa: E731
        self.assertEqual(run({"delete_files": {"status": "waiting_for_user", "request": 1}}, "delete", "a"), cli.ASKING)
        self.assertEqual(run({"delete_files": {"error": "no"}}, "delete", "a"), cli.FAILED)
        self.assertEqual(run({"check_request": {"status": "not_allowed"}}, "request", "1"), cli.FAILED)
        with self.assertRaises(SystemExit) as bad, mock.patch("sys.stderr"):
            self.run_cli("nope", answers={})
        self.assertEqual(bad.exception.code, cli.USAGE)

    def test_switched_off(self):
        """開關沒開：給人看的是中文，要 JSON 的就要是 JSON，而且只有英文字母，不會變亂碼。"""
        self.addCleanup(lambda: __import__("core.i18n", fromlist=["use"]).use("zh"))
        for ai in ({}, {"on": False}, {"on": "true"}):
            window = mock.Mock(read_settings=lambda ai=ai: {"language": "zh", "ai": ai})
            for more in ([], ["--json"]):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(cli.main(self.dir, ["shelf", *more], window), cli.FAILED)
                if more:
                    self.assertIn("turned off", json.loads(out.getvalue())["error"])
                    self.assertTrue(out.getvalue().isascii() and not err.getvalue())
                else:
                    self.assertIn("還不能用指令", err.getvalue())
            window.ask.assert_not_called()

    def test_wait(self):
        busy, end = {"downloads": [{"task": 7, "state": "running"}]}, {"downloads": [{"task": 7, "state": "incomplete"}], "finished": []}
        code, asked, _ = self.run_cli("download", "a", "1", "--wait", answers={"download": {"status": "done", "task": 7}, "get_status": [busy, busy, end]})
        self.assertEqual((code, len(asked)), (cli.PARTLY, 4))
        code, asked, out = self.run_cli("download-new", "--wait", "--json", answers={
            "check_new": {"status": "started"}, "get_status": [{"checking_bookmarks": "1/2"}, {}, {"downloads": [], "finished": [{"task": 1}]}],
            "list_shelf": {"manga": []}, "download_new": {"status": "done", "tasks": [{"task": 1}]}})
        self.assertEqual((code, [a[0] for a in asked]), (cli.OK, ["check_new", "get_status", "get_status", "list_shelf", "download_new", "get_status"]))
        self.assertEqual(json.loads(out)["finished"], [{"task": 1}])
        code, *_ = self.run_cli("download-new", "--wait", answers={"check_new": {"status": "started"}, "get_status": {}, "list_shelf": {},
                                                                 "download_new": {"status": "nothing_to_do"}})
        self.assertEqual(code, cli.OK, "沒有新話不算失敗")


class RescanTest(TwoSites):
    def ask(self, **args):
        if not self.w._ai_on():
            self.w._set_ai(True)
        box = []
        threading.Thread(target=lambda: box.append(mcp.Window(self.dir).ask("rescan_sources", args, "test")), daemon=True).start()
        self.pump(lambda: box)
        return box[0].get("result") or box[0]

    def ready(self, **args):
        self.assertEqual(self.ask(action="start", **args)["status"], "started")
        self.pump(lambda: not self.w.rescan.scanning)
        return self.ask(action="result")

    def setUp(self):
        super().setUp()
        self.site.comics = {1: 3, 2: 2}
        self.site.search = {"漫畫甲": [[1, "漫畫甲"]], "漫画甲": [[1, "漫畫甲"]]}
        self.big.search = {"漫畫甲": [[11, "漫畫甲"]], "漫画甲": [[11, "漫畫甲"]]}
        self.a = self.shelve("漫畫甲", self.url(1), "第1話", "第2話")

    def test_nothing_to_apply(self):
        self.assertEqual(self.ask(action="result")["status"], "not_started")
        self.assertIn("error", self.ask(action="apply"))
        self.assertEqual(self.ask(action="stop")["status"], "nothing_to_do")

    def test_ask_once_apply_and_undo(self):
        w = self.w
        r = self.ready()
        self.assertEqual((r["status"], r["suggested_moves"], r["moves"][0]["to"], r["moves"][0]["latest_there"], r["moves"][0]["latest_now"]),
                         ("ready", 1, "大站", 5, 3))
        self.assertEqual(self.ask(action="apply")["status"], "waiting_for_user")
        q = w.desk.waiting()[0]
        self.assertEqual(q.lines, ["漫畫甲：假站 → 大站"])
        self.assertEqual(w.shelf.all()[0]["url"], self.url(1), "還沒允許不能動")
        w.desk.decide(q, True)
        self.pump(lambda: w.rescan.done)
        self.assertEqual((w.shelf.all()[0]["url"], w.shelf.all()[0].get("pin")), (self.far(11), False))
        self.assertEqual(self.ask(action="result"), {REMIND_KEY: REMIND, "status": "applied", "manga": 1, "scanned": 1, "moved": 1})
        w.desk.undo(q.row)
        self.assertEqual(w.shelf.all()[0]["url"], self.url(1))
        self.assertIn("error", self.ask(action="apply"), "同一次結果不能套用兩次")

    def test_undo_before_it_is_finished(self):
        w = self.w
        w._set_level("source", "do")
        self.ready()
        self.ask(action="apply")
        w.desk.undo(w.desk.rows()[0])
        self.pump(lambda: w.rescan.done)
        self.assertEqual(w.shelf.all()[0]["url"], self.url(1))

    def test_picked_by_hand_and_removed_are_left_alone(self):
        w = self.w
        w.shelf.change(self.url(1), pin=True)
        r = self.ready()
        self.assertEqual((r["suggested_moves"], r["picked_by_user_and_left_alone"]), (0, 1))
        w.shelf.change(self.url(1), pin=False)
        self.ready()
        self.ask(action="apply")
        w.shelf.remove({self.url(1)})
        w.desk.decide(w.desk.waiting()[0], True)
        self.assertEqual((w.desk.rows()[0]["state"], w.shelf.all()), ("failed", []))

    def test_balanced(self):
        w = self.w
        self.big.comics = {11: 3}
        for n, name in ((1, "漫畫甲"), (2, "漫畫乙")):
            if n == 2:
                self.site.comics[2] = 3
                self.big.comics[12] = 3
                for s, m in ((self.site, 2), (self.big, 12)):
                    s.search |= {name: [[m, name]], "漫画乙": [[m, name]]}
                self.shelve(name, self.url(2))
            self.task("fake", name, 1, 2, 3, comic=n)
        w.registry.order = ["fake", "big"]
        r = self.ready(plan="balanced")
        self.assertEqual((r["plan"], r["suggested_moves"], sorted(r["unfinished_downloads"]["chapters_per_site_after"].items())),
                         ("balanced", 1, [("假站", 3), ("大站", 3)]))


for _cls in (HeadlessTest, ProcessTest, RescanTest):
    for _base in (VerifyCase, TwoSites):
        for _name in [n for n in dir(_base) if n.startswith("test_") and n not in _cls.__dict__]:
            setattr(_cls, _name, None)

if __name__ == "__main__":
    unittest.main()
