"""AI 工具：傳話模式講的 MCP、進視窗的門、權限與紀錄、接上 AI 程式、每個工具。不開真的 AI 程式，也不連真的網站。"""

import http.client
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import unittest
from unittest import mock

import requests
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton

from tests.helper import JPG, ROOT, Case, qt_app
from tests.test_window import WindowTest as _Window
from core import ai_apps, ai_desk, chapter_store, mcp
from core.ai_desk import AiDesk
from core.ai_port import Call
from core.ai_port import ToolError, nice_name
from core import ai_args
from core.ai_tools import NAMES, NOW, REMIND, REMIND_KEY, TOOLS, face
from core.chapters import holes, spans
from core.download_manager import TaskState
from core.http_gateway import HttpPolicy, SiteSays
from core.parser_engine import AGE, Chapter, ParseResult, SearchHit
from core.search import rank
from core.site_registry import SiteConfig
from core.updates import UpdateChecker
from gui.parse_thread import ParseThread

NEW = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                 "io.modelcontextprotocol/clientInfo": {"name": "new-app", "version": "1"},
                 "io.modelcontextprotocol/clientCapabilities": {}}}


class Echo:
    """假的視窗：把收到的回出去。"""

    def tools(self):
        return None

    def ask(self, name, args, who, chat=False, rid=None):
        if args.get("text") == "壞":
            return {"error": "no good"}
        if args.get("text") == "當":
            raise RuntimeError("boom")
        return {"result": {"name": name, "args": args, "who": who}}


class Asker:
    """假的視窗：每件事都要先問使用者。"""

    def __init__(self):
        self.told, self.chats = [], []

    def tools(self):
        return None

    def ask(self, name, args, who, chat=False, rid=None):
        self.chats.append(chat)
        got = {"result": {"status": "waiting_for_user", "request": 7}}
        return {**got, "ask": {"key": "7.secret", "params": {"message": "要嗎", "requestedSchema": {"type": "object"}}}} if chat else got

    def tell(self, key, answer, name, args, who, rid=None):
        self.told.append((key, answer, name, args))
        return {"result": {"status": answer}}


class ChatAskTest(Case):
    """請 AI 程式當場問使用者，新舊兩種規格。"""
    def setUp(self):
        super().setUp()
        self.out, self.window = io.BytesIO(), Asker()
        self.server = mcp.Server(self.dir, self.out, self.window)

    def sent(self) -> list[dict]:
        return [json.loads(x) for x in self.out.getvalue().splitlines()]

    def say(self, message):
        return self.server.line(json.dumps({"jsonrpc": "2.0", **message}).encode())

    def until(self, n: int) -> dict:
        end = time.monotonic() + 5
        while len(self.sent()) < n and time.monotonic() < end:
            time.sleep(0.01)
        return self.sent()[n - 1]

    def hello(self, can: dict):
        self.say({"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": can}})

    def test_old_apps(self):
        for how, want in (({"action": "accept", "content": {"allow": True}}, "yes"), ({"action": "accept", "content": {"allow": False}}, "no"),
                          ({"action": "accept", "content": {}}, "no"), ({"action": "accept", "content": {"allow": "true"}}, "no"),
                          ({"action": "decline"}, "no"), ({"action": "cancel"}, "later"), (None, "later")):
            with self.subTest(how=how):
                self.setUp()
                self.hello({"elicitation": {}})
                t = self.say({"id": 1, "method": "tools/call", "params": {"name": "download", "arguments": {"id": "a"}}})
                q = self.until(2)
                self.assertEqual((q["method"], q["params"]["message"]), ("elicitation/create", "要嗎"))
                self.assertNotIn("7.secret", json.dumps(q), "通關碼不用給對方")
                self.say({"id": q["id"], **({"result": how} if how else {"error": {"code": -1, "message": "no"}})})
                t.join(5)
                self.assertEqual(self.window.told, [("7.secret", want, "download", {"id": "a"})])
                self.assertEqual(json.loads(self.sent()[2]["result"]["content"][0]["text"]), {"status": want})

    def test_late_answer_still_counts(self):
        self.hello({"elicitation": {"form": {}}})
        with mock.patch("core.mcp.CHAT_STAY", 0.1):
            self.say({"id": 1, "method": "tools/call", "params": {"name": "download"}}).join(5)
        q, got = self.sent()[1:]
        self.assertIn("waiting_for_user", got["result"]["content"][0]["text"])
        self.assertNotIn("secret", json.dumps(got), "給 AI 看的不能有通關碼，不然它可以自己答應")
        self.say({"id": q["id"], "result": {"action": "accept", "content": {"allow": True}}})
        end = time.monotonic() + 5
        while not self.window.told and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.window.told[0][:2], ("7.secret", "yes"))
        self.assertEqual(self.server._asking, {})

    def test_only_apps_that_can_ask(self):
        for can, want in (({}, False), ({"elicitation": {"url": {}}}, False), ({"elicitation": None}, False), ({"elicitation": {"form": {}}}, True)):
            self.assertEqual(mcp._can_ask(can), want)
        self.hello({})
        self.say({"id": 1, "method": "tools/call", "params": {"name": "download"}}).join(5)
        self.assertEqual((self.window.chats, len(self.sent())), ([False], 2), "沒說會問的，不能送問題過去")

    def test_new_apps(self):
        meta = json.loads(json.dumps(NEW))
        meta["_meta"]["io.modelcontextprotocol/clientCapabilities"] = {"elicitation": {}}
        ask = {"name": "download", "arguments": {"id": "a"}, **meta}
        self.say({"id": 1, "method": "tools/call", "params": ask}).join(5)
        got = self.sent()[0]["result"]
        self.assertEqual((got["resultType"], got["inputRequests"]["allow"]["method"], got["requestState"]),
                         ("input_required", "elicitation/create", "7.secret"))
        self.say({"id": 2, "method": "tools/call", "params": {
            **ask, "requestState": got["requestState"], "inputResponses": {"allow": {"action": "accept", "content": {"allow": True}}}}}).join(5)
        self.assertEqual(self.window.told, [("7.secret", "yes", "download", {"id": "a"})])
        self.assertEqual(self.sent()[1]["result"]["resultType"], "complete")


class TalkTest(Case):
    def setUp(self):
        super().setUp()
        self.out = io.BytesIO()
        self.server = mcp.Server(self.dir, self.out, Echo())

    def say(self, message) -> dict | None:
        self.out.seek(0)
        self.out.truncate()
        raw = message if isinstance(message, bytes) else json.dumps(message, ensure_ascii=False).encode()
        if t := self.server.line(raw):
            t.join(5)
        lines = self.out.getvalue().splitlines()
        self.assertLessEqual(len(lines), 1)
        return json.loads(lines[0]) if lines else None

    def test_old_apps(self):
        for asked, got in (("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"), ("2099-01-01", "2025-11-25"),
                           ("2026-07-28", "2025-11-25")):
            r = self.say({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
                "protocolVersion": asked, "capabilities": {}, "clientInfo": {"name": "claude-ai", "version": "1"}}})
            self.assertEqual((r["id"], r["result"]["protocolVersion"]), (0, got), "id 是 0 也要回")
        self.assertIsNone(self.say({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        tools = self.say({"jsonrpc": "2.0", "id": "a", "method": "tools/list"})["result"]
        self.assertEqual(tools, {"tools": TOOLS}, "舊的規格不要多塞東西")
        r = self.say({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_shelf", "arguments": {"text": "龍"}}})
        self.assertEqual(json.loads(r["result"]["content"][0]["text"]),
                         {"name": "list_shelf", "args": {"text": "龍"}, "who": "claude-ai"})
        self.assertFalse(r["result"]["isError"])
        self.assertEqual(self.say({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"], {})

    def test_new_apps(self):
        r = self.say({"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": NEW})["result"]
        self.assertEqual((r["supportedVersions"], r["resultType"], r["cacheScope"]), (["2026-07-28"], "complete", "private"))
        r = self.say({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": NEW})["result"]
        self.assertEqual((r["tools"], r["ttlMs"]), (TOOLS, 0))
        r = self.say({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_status", **NEW}})["result"]
        self.assertEqual(json.loads(r["content"][0]["text"])["who"], "new-app")
        self.assertEqual(r["resultType"], "complete")

    def test_nonsense(self):
        bad = json.loads(json.dumps(NEW).replace("2026-07-28", "2099-01-01"))
        for message, code in ((b"{", -32700), (b"[]", -32600), ({"id": 1}, -32600), ({"id": 1, "method": "nope"}, -32601),
                              ({"id": 1, "method": "tools/list", "params": bad}, -32022),
                              *(({"id": 1, "method": "tools/call", "params": {"name": "get_status", "arguments": a}}, -32602) for a in ([1], [], "", 0, False))):
            self.assertEqual(self.say(message)["error"]["code"], code, message)
        self.assertIsNone(self.say({"jsonrpc": "2.0", "id": 9, "result": {}}), "對方的回答不用回")
        for args, words in (({"text": "壞"}, "no good"), ({"text": "當"}, "(RuntimeError)")):
            r = self.say({"id": 1, "method": "tools/call", "params": {"name": "list_shelf", "arguments": args}})["result"]
            self.assertTrue(r["isError"] and words in r["content"][0]["text"])
        self.assertEqual(self.say({"id": 1, "method": "tools/call", "params": {}})["error"]["code"], mcp.BAD_PARAMS)
        self.assertIn("Unknown tool", self.say(
            {"id": 1, "method": "tools/call", "params": {"name": "delete_all"}})["result"]["content"][0]["text"])

    def after_update(self, *first, **window):
        """MangaGet 更新過了，AI 還沒重開。回 (送出每一句之後，AI 收到的)。"""
        extra = {"name": "new_tool", "inputSchema": {"type": "object", "properties": {}, "required": []}}

        class Newer(Echo):
            def tools(self):
                return window.get("tools", [*TOOLS, extra])

            def ask(self, name, args, who, chat=False, rid=None):
                return {"result": dict(self.about), **window.get("more", {"now": "newer", "fit": True})}
        out = io.BytesIO()
        server = mcp.Server(self.dir, out, Newer())

        def say(method, rid=None, **params) -> list[dict]:
            out.seek(0)
            out.truncate()
            m = {"jsonrpc": "2.0", "method": method, "params": params} | ({"id": rid} if rid is not None else {})
            if t := server.line(json.dumps(m).encode()):
                t.join(5)
            return [json.loads(x) for x in out.getvalue().splitlines()]
        for method, rid, params in first:
            say(method, rid, **params)
        return say

    def test_new_tools_without_restarting(self):
        """v69：更新之後 AI 不重開，也拿得到新的工具清單。"""
        changed = {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}
        say = self.after_update(("initialize", 0, {"protocolVersion": "2025-11-25"}))
        call = {"name": "get_status", "arguments": {}}
        said = say("tools/call", 1, **call)
        self.assertEqual((said[0]["id"], said[1:]), (1, [changed]), "先回答，再通知")
        self.assertEqual(json.loads(said[0]["result"]["content"][0]["text"])["face"], NOW, "它手上還是舊的")
        self.assertEqual(len(say("tools/call", 2, **call)), 1, "通知過了")
        listed = say("tools/list", 3)[0]["result"]["tools"]
        self.assertEqual([t["name"] for t in listed], [*(t["name"] for t in TOOLS), "new_tool"])
        got = json.loads(say("tools/call", 4, name="new_tool")[0]["result"]["content"][0]["text"])
        self.assertEqual(got["face"], face(listed), "現在手上是新的，MangaGet 才不會再叫使用者重開")

    def test_one_notice_for_calls_at_the_same_time(self):
        out, gate = io.BytesIO(), threading.Barrier(3)

        class Slow(Echo):
            def tools(self):
                time.sleep(0.05)
                return TOOLS[:3]

            def ask(self, *_a):
                gate.wait(5)
                return {"result": {}, "now": "newer", "fit": True}
        server = mcp.Server(self.dir, out, Slow())
        server.line(b'{"id": 0, "method": "initialize", "params": {}}')
        for t in [server.line(json.dumps({"id": n, "method": "tools/call", "params": {"name": "get_status"}}).encode()) for n in (1, 2, 3)]:
            t.join(5)
        self.assertEqual(out.getvalue().count(b"list_changed\""), 1)

    def test_new_tools_when_the_app_has_to_ask_for_notices(self):
        """2026-07-28：沒有說要聽的，不能送；要聽的，每一則都要寫是哪一個請求。"""
        key, call = "io.modelcontextprotocol/subscriptionId", {"name": "get_status", **NEW}
        self.assertEqual(len(self.after_update()("tools/call", 1, **call)), 1, "沒有說要聽")
        for want, told in (({"toolsListChanged": True}, 1), ({"promptsListChanged": True}, 0), ({}, 0)):
            say = self.after_update()
            ack = say("subscriptions/listen", "s", notifications=want, **NEW)
            self.assertEqual(ack, [{"jsonrpc": "2.0", "method": "notifications/subscriptions/acknowledged", "params": {
                "_meta": {key: "s"}, "notifications": {"toolsListChanged": True} if told else {}}}])
            self.assertEqual([m["params"]["_meta"] for m in say("tools/call", 1, **call)[1:]], [{key: "s"}] * told, want)
        say = self.after_update(("subscriptions/listen", 7, {"notifications": {"toolsListChanged": True}, **NEW}),
                                ("notifications/cancelled", None, {"requestId": 7}))
        self.assertEqual(len(say("tools/call", 7, **call)), 1, "取消了就不送，編號也可以再用")

    def test_with_an_older_mangaget(self):
        """主程式還是舊的（例如更新失敗、退回去了）：什麼都不換，縮短由傳話的這邊做。"""
        long = {"result": {"manga": ["字" * 100] * 900}}
        say = self.after_update(("initialize", 0, {"protocolVersion": "2025-11-25"}), tools=None, more=long)
        said = say("tools/call", 1, name="list_shelf")
        self.assertEqual(len(said), 1)
        self.assertIn("left_out", said[0]["result"]["content"][0]["text"])
        self.assertEqual(say("tools/list", 2)[0]["result"]["tools"], TOOLS)

    def test_same_id_twice(self):
        """前一個還沒回答，又用一樣的編號來：不做，不然兩個回答分不出是誰的。回答過的可以再用。"""
        go, asked = threading.Event(), []

        class Slow:
            def tools(self):
                return None

            def ask(self, name, args, who, chat=False, rid=None):
                asked.append(rid)
                go.wait(5)
                return {"result": len(asked)}
        out = io.BytesIO()
        server = mcp.Server(self.dir, out, Slow())

        def call(rid, method="tools/call"):
            return server.line(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": {"name": "get_status"}}).encode())
        first, text = call(1), call("1")
        self.assertIsNone(call(1))
        self.assertIsNone(call(1, "tools/list"))
        said = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual([(x["id"], x["error"]["code"]) for x in said], [(None, mcp.BAD_REQUEST)] * 2)
        go.set()
        for t in (first, text):
            t.join(5)
        self.assertEqual((sorted(map(str, asked)), server._busy), (["1", "1"], set()))
        call(1).join(5)
        self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["id"], 1, "回答過的可以再用")

    def test_too_long(self):
        """太長的一行不收進記憶體，而且後面的照常回答。"""
        ping = b'{"jsonrpc":"2.0","id":%d,"method":"ping"}'
        fits = ping % 2 + b" " * (mcp.LINE - len(ping % 2)) + b"\n"
        got = list(mcp.lines(io.BytesIO(ping % 1 + b"\n" + b"x" * (mcp.LINE + 1) + b"\n" + fits + b"y" * (mcp.LINE * 3) + b"\n" + ping % 3)))
        self.assertEqual([x and json.loads(x)["id"] for x in got], [1, None, 2, None, 3])
        self.assertEqual(list(mcp.lines(io.BytesIO(b"x" * (mcp.LINE * 2)))), [None], "說到一半就斷了")
        self.assertLess(len(json.dumps("中" * (mcp.LINE // 3))), mcp.BIGGEST, "最長的一行，轉過去要收得下")
        self.assertLess(len(json.dumps("é" * (mcp.LINE // 2))), mcp.BIGGEST)
        p = subprocess.run([sys.executable, "-c", "from pathlib import Path; from core import mcp; mcp.run(Path('.'))"], cwd=ROOT,
                           input=b"z" * (mcp.LINE + 9) + b"\n" + ping % 7 + b"\n", capture_output=True, timeout=30)
        said = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual((said[0]["error"]["code"], said[1]), (mcp.BAD_REQUEST, {"jsonrpc": "2.0", "id": 7, "result": {}}), p.stderr)
        self.assertIn("too large", said[0]["error"]["message"])

    def test_not_allowed(self):
        """開關沒打開就不要把視窗叫出來；檔案不在、內容壞掉都算沒打開。"""
        for text in (None, "{", "{}", '{"ai": {"on": false}}', '{"ai": {"on": "yes"}}', '{"ai": null}'):
            if text is not None:
                (self.dir / "settings.json").write_text(text, encoding="utf-8")
            with mock.patch("core.mcp.spawn") as spawn, self.assertRaises(mcp.Refused) as no:
                mcp.Window(self.dir).ask("get_status", {}, "")
            self.assertEqual(str(no.exception), mcp.OFF)
            spawn.assert_not_called()

    def test_opens_the_window_once(self):
        (self.dir / "settings.json").write_text('{"ai": {"on": true}}', encoding="utf-8")
        (self.dir / ".ai.json").write_text('{"port": 9, "token": "old"}', encoding="utf-8")       # 當機留下的
        from core.ai_port import AiPort
        port = AiPort(self.dir, {"get_status": lambda a, who: "ok"})
        self.addCleanup(port.stop)
        window, got = mcp.Window(self.dir), []
        with mock.patch("core.mcp.spawn", side_effect=lambda *a, **k: threading.Timer(0.5, port.start).start()) as spawn:
            asks = [threading.Thread(target=lambda: got.append(window.ask("get_status", {}, "x"))) for _ in range(3)]
            [t.start() for t in asks]
            [t.join(20) for t in asks]
        self.assertEqual(got, [{"result": "ok"}] * 3)
        self.assertEqual(spawn.call_count, 1)

    def test_nothing_is_loaded_late(self):
        """AI 連著時一鍵更新，檔案會換掉；那之後才載入的東西會讀不到。也不該載入 Qt，不然叫起來很慢。"""
        code = """if 1:
            import json, pathlib, sys, threading
            from http.server import BaseHTTPRequestHandler, HTTPServer
            from core import mcp

            class H(BaseHTTPRequestHandler):
                def do_POST(self):
                    self.rfile.read(int(self.headers["Content-Length"]))
                    self.send_response(200); self.end_headers(); self.wfile.write(b'{"result": 1}')

                def log_message(self, *a):
                    pass
            s = HTTPServer(("127.0.0.1", 0), H)
            before = set(sys.modules)
            threading.Thread(target=s.handle_request, daemon=True).start()
            base = pathlib.Path(sys.argv[1])
            (base / ".ai.json").write_text(json.dumps({"port": s.server_port, "token": "x"}))
            assert mcp.Window(base).ask("get_status", {}, "") == {"result": 1}
            print(sorted(set(sys.modules) - before), "PySide6" in sys.modules)"""
        p = subprocess.run([sys.executable, "-c", code, str(self.dir)], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.stdout.strip(), "[] False", p.stderr)

    def test_never_answers(self):
        (self.dir / "settings.json").write_text('{"ai": {"on": true}}', encoding="utf-8")
        with mock.patch("core.mcp.spawn"), mock.patch("core.mcp.OPEN_WAIT", 0.5), self.assertRaises(mcp.Refused) as no:
            mcp.Window(self.dir).ask("get_status", {}, "")
        self.assertEqual(str(no.exception), mcp.SILENT)


class ArgsTest(unittest.TestCase):
    def test_only_rules_we_check(self):
        """工具清單用了 core/ai_args.py 不認得的規則，等於沒有檢查。"""
        def walk(rule):
            self.assertLessEqual(set(rule), ai_args.RULES)
            self.assertIn(rule["type"], ai_args.KINDS)
            if rule["type"] == "object":
                self.assertIs(rule["additionalProperties"], False)
            for sub in (*rule.get("properties", {}).values(), *([rule["items"]] if "items" in rule else ())):
                walk(sub)
        for t in TOOLS:
            walk(t["inputSchema"])

    def test_right_and_wrong(self):
        for name, args in (("get_status", {}), ("download", {"id": "a", "chapters": ["missing"]}), ("manage_sites", {
                "action": "edit", "site": "x", "fields": {"page_interval": 0.5, "url_patterns": ["a"]}}), ("get_status", {"tasks": [1], "wait": 45}),
                ("change_settings", {"site_speed": {"site": "x", "rest_seconds": 5}}),
                ("change_settings", ai_args.given({"theme": None, "site_speed": {"site": "x", "rest_seconds": None}}))):
            self.assertEqual(ai_args.wrong(name, args), "", name)
        for name, args, word in (
                ("download", {"id": "a"}, "needs chapters"), ("download", {"id": "a", "chapters": "3"}, "a list"),
                ("download", {"id": "a", "chapters": ["1"] * 201}, "at most 200"),
                ("download", {"id": "a", "chapters": ["1"], "also": [{"id": "b"}]}, "each item in also needs chapters"),
                ("download", {"id": "a", "chapters": ["1"], "also": [{"id": "b", "chapters": ["1"]}] * 10}, "at most 9"), ("get_status", {"wait": 46}, "at most 45"),
                ("get_status", {"tasks": [True]}, "a whole number"), ("change_settings", {"theme": "x"}, "one of"),
                ("delete_files", {"ids": ["a"], "keep_on_shelf": "true"}, "true or false"),
                ("change_settings", {"site_speed": {"rest_seconds": 1}}, "site_speed needs site"),
                ("change_settings", {"site_speed": {"site": "x", "http": {}}}, 'site_speed has no "http"'),
                ("manage_sites", {"action": "add", "site": "x", "fields": {"page_interval": float("nan")}}, "at least 0"),
                ("get_status", {"a\nb" + "c" * 99: 1}, 'has no "a b' + "c" * 37 + '"')):
            self.assertIn(word, ai_args.wrong(name, args), (name, args))
        self.assertLess(len(ai_args.wrong("get_status", {str(n) * 40: 1 for n in range(500)})), 900, "亂給一堆，不能回一大篇")


class WordsTest(unittest.TestCase):
    def test_spans_and_holes(self):
        t = [f"第{i}话" for i in range(1, 69) if i != 50] + ["第10.5话", "单行本1卷特别篇", "第2卷"]
        self.assertEqual(spans(t), ("1-49, 10.5, 51-68", ["单行本1卷特别篇", "第2卷"]))
        self.assertEqual(holes(t), "50")
        self.assertEqual(holes(["鬼滅之刃 001集", "鬼滅之刃 004集"], "鬼滅之刃"), "2-3")
        self.assertEqual(holes(["第1话", "第3话", "第12319话"]), "2", "網站打錯的號碼不能算成缺一萬話")
        self.assertEqual(holes(["第9话", "第10.1话", "第10.2话", "第11话"]), "", "分成上下兩半的不算缺")
        self.assertEqual((holes([]), holes(["番外"]), spans([])), ("", "", ("", [])))

    def test_pick(self):
        from engine.ai_tools import pick
        c = [Chapter(f"第{i}话", str(i)) for i in range(1, 11)] + [Chapter("第1卷", "v"), Chapter("第12319话", "x")]

        def names(*want, done=()):
            got, lost = pick(c, list(want), set(done), {"x"})
            return [g.url for g in got], lost
        self.assertEqual(names("missing", done=["1", "2"]), ([str(i) for i in range(3, 11)] + ["v"], []))
        self.assertEqual(names("8-9", "2"), (["2", "8", "9"], []))
        self.assertEqual(names("第3話", "4 到 5"), (["3", "4", "5"], []))
        self.assertEqual(names("latest 2"), (["10", "v"], []))
        self.assertEqual(names("Latest"), (["v"], []))
        self.assertEqual(names("第1卷", "第12319话"), (["v", "x"], []), "寫出完整話名就照做")
        self.assertEqual(names("12319", "99", "哈囉", "latest 0"), ([], ["12319", "99", "哈囉", "latest 0"]))

    def test_names(self):
        for raw, nice in (("claude-ai", "Claude"), ("antigravity-client", "Antigravity"), ("codex-mcp-client", "ChatGPT"),
                          ("  我的\n AI ", "我的 AI"), ("", "AI"), (None, "AI"), ("x" * 99, "x" * 40)):
            self.assertEqual(nice_name(raw), nice)


class DeskTest(Case):
    def setUp(self):
        super().setUp()
        qt_app()
        self.ai: dict = {}
        self.said: list = []
        self.desk = self.new()
        self.did: list = []

    def new(self):
        return AiDesk(self.dir / "log.json", lambda: self.ai, self.said.append)

    def act(self, size=1, bad=None, name="甲"):
        def run():
            if bad:
                raise bad
            self.did.append("do")
            return {"n": 1}, lambda: self.did.append("undo")
        return self.desk.act("download", "Claude", run, "下載《{title}》", ["第1話"], size, title=name)

    def heap(self, n, permit="delete", name="甲"):
        return self.desk.act(permit, "Claude", lambda: (self.did.append(n) or {}, None), "刪《{title}》", [name], 0, n, title=name)

    def states(self):
        return [r["state"] for r in self.desk.rows()]

    def test_do(self):
        self.assertEqual(self.act(), {"status": "done", "n": 1})
        row = self.desk.rows()[0]
        self.assertTrue(self.desk.can_undo(row))
        self.desk.undo(row)
        self.desk.undo(row)
        self.assertEqual((self.did, row["state"], self.desk.can_undo(row)), (["do", "undo"], "undone", False))

    def test_off(self):
        for how in ("off", "???", None, 1):
            self.ai = {"allow": {"download": how}}
            with self.assertRaises(ToolError):
                self.act()
        self.assertEqual((self.did, set(self.states())), ([], {"off"}), "看不懂的設定要當成關閉")

    def test_ask(self):
        self.ai = {"allow": {"download": "ask"}}
        shown = []
        self.desk.asked.connect(shown.append)
        a, b, c = (self.act(name=n) for n in "甲乙丙")
        self.assertEqual((a["status"], self.did, len(shown)), ("waiting_for_user", [], 3))
        ra, rb, rc = (self.desk.requests[x["request"]] for x in (a, b, c))
        self.desk.decide(ra, True)
        self.desk.decide(ra, True)
        self.desk.decide(rb, False)
        self.desk.decide(rb, True)
        self.assertEqual(self.did, ["do"], "按過就定了，不能再改")
        self.assertEqual([r.answer()["status"] for r in (ra, rb, rc)], ["done", "not_allowed", "waiting_for_user"])
        rc.since -= ai_desk.PATIENCE + 1
        self.desk._expire()
        self.desk.decide(rc, True)
        self.assertEqual((rc.answer()["status"], self.did), ("expired", ["do"]))
        self.assertFalse(self.desk._clock.isActive())

    def ask_here(self, permit="download", chat=True, tool="download", name="甲"):
        call = Call(tool, {"id": "a"}, chat=chat)
        self.desk.context = lambda: call

        def run():
            self.did.append("do")
            return {}, None
        got = self.desk.act(permit, "Claude", run, "下載《{title}》", [f"第{i}話" for i in range(12)], title=name)
        return call, self.desk.requests[got["request"]], got

    def test_asked_inside_the_ai_app(self):
        self.ai = {"allow": dict.fromkeys(ai_desk.PERMITS, "ask")}
        shown = []
        self.desk.asked.connect(shown.append)
        call, r, got = self.ask_here()
        self.assertEqual((shown, self.desk.to_show(), len(self.desk.waiting())), ([], [], 1), "在那邊問，就不跳視窗")
        self.assertNotIn(r.key, json.dumps(got), "通關碼不能給 AI 看到")
        message = call.ask["params"]["message"]
        self.assertTrue("Claude 想要：下載《甲》" in message and "第7話" in message and "還有 4 個" in message, message)
        key = r.key
        for bad in ((f"{r.number}.x", "yes", "download", {"id": "a"}), (key, "yes", "download", {"id": "b"}),
                    (key, "yes", "delete_files", {"id": "a"}), ("", "yes", "download", {"id": "a"}), ("99.x", "yes", "download", {"id": "a"})):
            with self.assertRaises(ToolError):
                self.desk.told(*bad)
        self.assertEqual((self.did, r.state), ([], "waiting"), "亂猜的不能算數，也不能把真的弄掉")
        self.assertEqual(self.desk.told(key, "yes", "download", {"id": "a"})["status"], "done")
        self.assertEqual(self.desk.told(key, "yes", "download", {"id": "a"})["status"], "done")
        self.assertEqual(self.did, ["do"], "一次答應只做一次")

    def test_no_answer_goes_to_the_window(self):
        self.ai = {"allow": dict.fromkeys(ai_desk.PERMITS, "ask")}
        shown = []
        self.desk.asked.connect(shown.append)
        _c, a, _g = self.ask_here()
        self.desk.told(a.key, "later", "download", {"id": "a"})
        _c, b, _g = self.ask_here(name="乙")
        b.since -= ai_desk.CHAT_WAIT + 1
        self.desk._expire()
        self.assertEqual((shown, self.desk.to_show()), ([a, b], [a, b]))
        self.desk.told(b.key, "no", "download", {"id": "a"})
        self.assertEqual((b.state, self.did, self.desk.to_show()), ("refused", [], [a]), "跳了視窗以後，那邊晚點答也算")

    def test_what_is_never_asked_there(self):
        self.ai = {"allow": dict.fromkeys(ai_desk.PERMITS, "ask")}
        for permit in ai_desk.PERMITS:
            call, r, _g = self.ask_here(permit)
            self.assertEqual((call.ask is None, r.key == ""), (permit in ("delete", "sites"),) * 2, permit)
        self.assertIsNone(self.ask_here(chat=False, name="乙")[0].ask)
        self.ai["chat"] = False
        self.assertIsNone(self.ask_here(name="丙")[0].ask, "使用者可以關掉")

    def test_too_many(self):
        self.assertEqual(self.act(size=200)["status"], "done")
        self.assertEqual(self.act(size=201)["status"], "waiting_for_user")
        self.ai = {"big": 0}
        self.assertEqual(self.act(size=99999)["status"], "done")
        self.assertEqual(self.act(size=float("inf"), name="乙")["status"], "waiting_for_user", "名稱對不上的，設成不限也要問")
        self.ai = {"big": -3}
        self.assertEqual(self.act(size=201)["status"], "waiting_for_user")

    def test_small_pieces_add_up(self):
        """真的試過：上限 10 話，一次 30 話會問，分 4 次各 10 話一次都沒問。"""
        self.ai = {"big": 10}
        self.assertEqual([self.act(size=4, name=n)["status"] for n in "甲乙"], ["done"] * 2)
        r = self.desk.requests[self.act(size=4, name="丙")["request"]]
        self.assertIn("8", r.lines[0], "要說為什麼問")
        self.desk.save()
        self.desk = self.new()
        self.assertEqual(self.desk.alone("download"), 8, "關掉重開也躲不掉")
        self.assertEqual(self.act(size=4, name="丁")["status"], "waiting_for_user")
        self.desk.decide(next(iter(self.desk.requests.values())), True)
        self.assertEqual(self.act(size=4, name="戊")["status"], "done", "使用者看過了，重新算")
        for row in self.desk.rows():
            row["at"] -= ai_desk.HOUR
        self.assertEqual(self.desk.alone("download"), 0)

    def test_deleting_many_always_asks(self):
        self.ai = {"allow": dict.fromkeys(ai_desk.PERMITS, "do"), "big": 0}
        self.assertEqual(self.heap(3)["status"], "done")
        self.desk.context = lambda: call
        call = Call("delete_files", {}, chat=True)
        for permit, n in (("delete", 3), ("shelf", 6)):
            got = self.heap(n, permit)
            self.assertEqual((got["status"], call.ask), ("waiting_for_user", None), "設成不限也要問，而且只在自己的視窗問")
        self.assertEqual(self.did, [3])

    def test_no_means_no(self):
        self.ai = {"allow": {"download": "ask"}}
        a = self.act()["request"]
        self.assertEqual(self.act()["request"], a, "同一件事不要排兩次")
        r = self.desk.requests[a]
        self.desk.decide(r, False)
        with self.assertRaises(ToolError):
            self.act()
        self.assertEqual(self.act(name="乙")["status"], "waiting_for_user", "別的事可以")
        self.assertTrue(self.desk.can_ask_again(r.row))
        self.desk.ask_again(r.row)
        self.assertEqual(self.act()["status"], "waiting_for_user", "使用者改變主意")
        for n in range(ai_desk.QUEUE - 2):
            self.act(name=str(n))
        with self.assertRaises(ToolError):
            self.act(name="再一件")
        self.assertEqual(len(self.desk.waiting()), ai_desk.QUEUE)

    def test_log_says_which_ones_who_and_why(self):
        """真的試過：刪了兩部，紀錄只寫「2 部」；失敗了只寫「沒做成」。"""
        self.desk.act("delete", "Claude", lambda: ({}, None), "刪 {n} 部", ["書A", "書B\n假的一行"], 0, 2, n=2)
        self.ai = {"allow": {"delete": "do", "download": "ask"}}
        self.desk.act("delete", "Claude", lambda: ({}, None), "刪 {n} 部", ["書A", "書B\n假的一行"], 0, 2, n=2)
        row = self.desk.rows()[0]
        self.assertEqual((row["lines"], row["by"], row["state"]), (["書A", "書B 假的一行"], "auto", "done"))
        self.assertEqual(self.said[-1], "AI（Claude）：刪 2 部 · 完成 · 直接做 · 書A、書B 假的一行")
        with self.assertRaises(ToolError):
            self.desk.act("tasks", "Claude", mock.Mock(side_effect=ToolError("disk is full")), "暫停", ["書C"])
        self.assertEqual((self.desk.rows()[0]["error"], self.said[-1]), ("disk is full", "AI（Claude）：暫停 · 沒做成 · 直接做 · 書C · disk is full"))
        for by, yes, said in (("window", True, "完成 · 你在 MangaGet 允許"), ("chat", False, "你不允許 · 在 AI 程式裡回答")):
            r = self.desk.requests[self.act(name=by)["request"]]
            self.desk.decide(r, yes, by)
            self.assertEqual((r.row["by"], r.row["lines"]), (by, ["第1話"]))
            self.assertIn(said, self.said[-1])
        self.desk.act("tasks", "Claude", lambda: ({}, None), "暫停", [str(n) for n in range(ai_desk.KEEP_LINES + 7)])
        self.assertEqual((len(self.desk.rows()[0]["lines"]), self.desk.rows()[0]["more"]), (ai_desk.KEEP_LINES, 7))

    def test_count_survives_clearing_and_crowding_out(self):
        """真的試過：清空之後，一小時加起來的數字變回 0。做幾百件小事把舊紀錄擠掉，也一樣。"""
        self.ai = {"allow": dict.fromkeys(ai_desk.PERMITS, "do"), "big": 0}
        for how in ("清空", "擠掉"):
            self.desk = AiDesk(self.dir / f"{how}.json", lambda: self.ai)
            self.assertEqual(self.heap(4)["status"], "done")
            if how == "清空":
                self.desk.clear()
                self.assertEqual(self.desk.rows(), [], "看起來是空的")
                self.desk.clear()
            else:
                for _ in range(ai_desk.KEEP + 5):
                    self.desk.act("tasks", "Claude", lambda: ({}, None), "暫停")
                self.assertEqual(len(self.desk.rows()), ai_desk.KEEP)
            self.assertEqual(self.desk.alone("delete"), 4, how)
            self.desk.save()
            self.desk = AiDesk(self.dir / f"{how}.json", lambda: self.ai)
            self.assertEqual((self.desk.alone("delete"), self.heap(4)["status"]), (4, "waiting_for_user"), how)
            self.assertNotIn("甲", json.dumps([x for x in self.desk._store.items if x.get("hidden")], ensure_ascii=False), "只留數字")
            self.desk.decide(self.desk.waiting()[0], True)
            self.assertEqual(self.desk.alone("delete"), 0, "使用者看過了，重新算")
            self.desk.clear()
            self.assertEqual(self.desk.alone("delete"), 0)

    def test_looking_does_not_push_out_what_was_done(self):
        self.act()
        self.ai = {"allow": {"cbz": "off"}}
        for n in range(ai_desk.KEEP_LOOKS + 50):
            self.desk.look("Claude", "搜尋「{text}」", text=str(n))
            with self.assertRaises(ToolError):
                self.desk.refuse("cbz", "Claude", "轉 CBZ")
        done = [r for r in self.desk.rows() if r["state"] == "done"]
        self.assertEqual((len(done), len(self.desk.rows())), (1, ai_desk.KEEP_LOOKS + 1))
        self.assertTrue(self.desk.can_undo(done[0]))
        self.assertIn(done[0], self.desk.recent(5, 5))

    def test_rules(self):
        rules, stricter = ai_desk.rules, ai_desk.stricter
        self.assertEqual(rules({}), rules({"allow": 5, "big": "x"}))
        loose = rules({"on": True, "allow": dict.fromkeys(ai_desk.PERMITS, "do"), "big": 0})
        tight = rules({"on": True, "allow": {"delete": "off"}, "chat": False})
        self.assertEqual(stricter(loose, tight), stricter(tight, loose))
        self.assertEqual(stricter(loose, tight), tight)
        self.assertEqual(stricter(loose, loose), loose)

    def test_failing(self):
        for bad, told in ((ToolError("正在下載"), "正在下載"), (OSError(28, "No space left", "D:\\漫畫"), "OSError: No space left")):
            with self.assertRaises(ToolError) as e:
                self.act(bad=bad)
            self.assertEqual(str(e.exception), told)
            self.assertIn(str(bad), self.desk.rows()[0]["error"])
        self.ai = {"allow": {"download": "ask"}}
        r = self.desk.requests[self.act(bad=OSError("壞了"))["request"]]
        self.desk.decide(r, True)
        self.assertEqual(r.answer()["status"], "failed")
        self.assertEqual(self.states(), ["failed"] * 3)

    def test_look(self):
        self.assertIsNone(self.desk.look("Claude", "看書架"))
        self.assertIsNone(self.desk.look("Claude", "看書架"))
        self.assertEqual([r["times"] for r in self.desk.rows()], [2], "連續看同樣的合成一筆")
        self.ai = {"allow": {"view": "ask"}}
        a, b = self.desk.look("Claude", "看書架"), self.desk.look("Claude", "看下載進度")
        self.assertEqual(a["request"], b["request"], "同一個 AI 只問一次")
        self.assertNotEqual(self.desk.look("別人", "看書架")["request"], a["request"])
        self.desk.decide(self.desk.requests[a["request"]], True)
        self.assertIsNone(self.desk.look("Claude", "看書架"))
        self.assertIsNotNone(self.desk.look("別人", "看書架"))
        self.ai = {"allow": {"view": "off"}}
        with self.assertRaises(ToolError):
            self.desk.look("Claude", "看書架")

    def test_log_on_disk(self):
        self.act()
        self.ai = {"allow": {"download": "ask"}}
        self.act()
        self.desk.save()
        again = self.new()
        self.assertEqual([r["state"] for r in again.rows()], ["expired", "done"], "當機時還沒決定的，不能一直說在等")
        self.assertFalse(again.can_undo(again.rows()[1]))
        self.desk.clear()
        self.assertEqual(self.states(), ["waiting"], "還在等的不能清掉")
        self.desk.close()
        self.assertEqual(self.states(), ["expired"])
        self.ai = {"big": 0}
        for _ in range(ai_desk.KEEP + 5):
            self.act()
        self.assertEqual((self.states().count("done"), len(self.desk._undo)), (ai_desk.KEEP, ai_desk.KEEP))


class AppsTest(Case):
    CMD = [r"D:\漫畫 工具\MangaGet.exe", "--mcp"]

    def setUp(self):
        super().setUp()
        self.env = {"LOCALAPPDATA": str(self.dir / "Local"), "APPDATA": str(self.dir / "Roaming")}

    def app(self, key):
        return next(a for a in ai_apps.find(self.dir, self.env) if a.key == key)

    def put(self, name, text):
        f = self.dir / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text.encode("utf-8"))
        return f

    def test_nothing_installed(self):
        for a in ai_apps.find(self.dir, self.env):
            self.assertEqual((a.file, ai_apps.state(a, self.CMD)), (None, "missing"))
            with self.assertRaises(ai_apps.Unreadable):
                ai_apps.connect(a, self.CMD)

    def test_claude_moved(self):
        """真的遇過：資料搬到 Claude-Data，舊的資料夾只剩一個記號。"""
        self.put("Roaming/Claude/.user-data-left.claude_x", "")
        self.put("Roaming/Claude/claude_desktop_config.json", "{}")
        new = self.put("Local/Claude-Data/claude_x/claude_desktop_config.json", '{"preferences": {"a": 1}}')
        self.assertEqual(self.app("claude").file, new)
        new.unlink()
        self.assertEqual(self.app("claude").file, new, "還沒有設定檔就新建一個")
        ai_apps.connect(self.app("claude"), self.CMD)
        self.assertEqual(ai_apps.state(self.app("claude"), self.CMD), "here")

    def test_claude_on_linux(self):
        for env, place in (({}, ".config/Claude"), ({"XDG_CONFIG_HOME": str(self.dir / "x")}, "x/Claude")):
            (self.dir / place).mkdir(parents=True)
            with mock.patch("core.ai_apps.sys.platform", "linux"):
                self.assertEqual(next(a for a in ai_apps.find(self.dir, env) if a.key == "claude").file,
                                 self.dir / place / "claude_desktop_config.json")

    def test_json(self):
        for text in ('{\n    "mcpServers": {\n        "別的": {\n            "command": "npx",\n            "env": {"K": "密"}\n        }\n    },\n    "big": 12345678901234567890\n}\n',
                     '{"mcpServers": {}}', "", "{}", '\ufeff{\r\n  "x": 1\r\n}'):
            f = self.put(".gemini/config/mcp_config.json", text)
            a = self.app("antigravity")
            before = json.loads(text.removeprefix("\ufeff")) if text else {}
            self.assertEqual(ai_apps.state(a, self.CMD), "no")
            ai_apps.connect(a, self.CMD)
            self.assertEqual(ai_apps.state(a, self.CMD), "here")
            self.assertEqual(ai_apps.state(a, [r"E:\MangaGet.exe", "--mcp"]), "other")
            raw = f.read_bytes().decode("utf-8")
            self.assertEqual(("\r\n" in raw, raw.startswith("\ufeff")), ("\r\n" in text, text.startswith("\ufeff")))
            self.assertEqual((f.with_name(f.name + ".bak-mangaget")).read_bytes().decode("utf-8"), text)
            ai_apps.connect(a, self.CMD)
            ai_apps.disconnect(a)
            after = json.loads(f.read_bytes().decode("utf-8-sig"))
            self.assertEqual({k: v for k, v in after.items() if v or k in before}, before)

    def test_toml(self):
        keep = '# 我的設定\nmodel = "x"\n\n[mcp_servers.other]\ncommand = "npx"  # 註解\nargs = [\n  "a",\n]\n\n[projects."D:\\\\x"]\ntrust = true\n'
        for text in (keep, "", keep + '\n[mcp_servers.mangaget]\ncommand = "old"\n\n[mcp_servers.mangaget.env]\nA = "1"\n\n[last]\nz = 1\n'):
            f = self.put(".codex/config.toml", text)
            a = self.app("chatgpt")
            ai_apps.connect(a, self.CMD)
            self.assertEqual(ai_apps.state(a, self.CMD), "here")
            got = f.read_text("utf-8")
            self.assertEqual(tomllib.loads(got)["mcp_servers"]["mangaget"], {"command": self.CMD[0], "args": ["--mcp"]})
            for line in keep.splitlines() if text else ():
                self.assertIn(line, got, "別人的設定和註解都要留著")
            ai_apps.disconnect(a)
            want = tomllib.loads(text)
            want.get("mcp_servers", {}).pop("mangaget", None)
            self.assertEqual(tomllib.loads(f.read_text("utf-8")), want)

    def test_strange_files_are_left_alone(self):
        for name, key, texts in ((".gemini/config/mcp_config.json", "antigravity", ('{"mcpServers": {} // 註解\n}', "[]", '{"mcpServers": []}', "{")),
                                 (".codex/config.toml", "chatgpt", ("a = ", 'mcp_servers = 1', 'mcp_servers = { mangaget = { command = "x" } }'))):
            for text in texts:
                f = self.put(name, text)
                with self.assertRaises(ai_apps.Unreadable, msg=text):
                    ai_apps.connect(self.app(key), self.CMD)
                self.assertEqual(f.read_bytes().decode("utf-8"), text)


class ToolTest(_Window):
    def ask(self, w, name, **args):
        box = []
        threading.Thread(target=lambda: box.append(mcp.Window(self.dir).ask(name, args, "test")), daemon=True).start()
        self.pump(lambda: box)
        return box[0]

    def on(self):
        w = self.open()
        self.addCleanup(w.close)
        w._set_ai(True)
        return w

    def shelf(self, w, n=1, title="漫畫", **more):
        rec = {"title": title, "url": f"{self.site.url}/m/{n}", "site": "假站", "site_key": "fake",
               "time": f"2026-01-0{n} 00:00:00", "path": str(self.dir / "Comic" / title)} | more
        w.shelf.add(rec)
        return rec

    def have(self, title, *chapters, gone=()):
        for n in chapters:
            f = self.dir / "Comic" / title / f"第{n}話"
            f.mkdir(parents=True)
            (f / "001.jpg").write_bytes(JPG)
            chapter_store.mark_complete(f, 1 + len(gone), f"{self.site.url}/c/{1000 + n}", gone)

    def test_door(self):
        w = self.open()
        self.addCleanup(w.close)
        self.assertFalse((self.dir / ".ai.json").exists(), "預設是關的")
        said, w.ai.log = [], lambda m: said.append(m)
        w._set_ai(True)
        door = json.loads((self.dir / ".ai.json").read_text("ascii"))
        self.assertEqual(w.ai._http.server_address[0], "127.0.0.1", "別台電腦連不到")
        for key in ("", "Bearer ", "Bearer x", f"bearer {door['token']}"):
            con = http.client.HTTPConnection("127.0.0.1", door["port"], timeout=5)
            con.request("POST", "/", '{"tool": "get_status"}', {"Authorization": key})
            self.assertEqual(con.getresponse().status, 403, key)
            con.close()
        self.assertIn("downloads", self.ask(w, "get_status")["result"])
        w._set_ai(False)
        log = "\n".join(said)
        self.assertEqual((log.count("通關碼不對"), "（1 次）" in log, "（3 次）" in log), (2, True, True), "第一次馬上記，其他的合成一筆")
        self.assertNotIn(door["token"], log)
        self.assertFalse((self.dir / ".ai.json").exists())
        with self.assertRaises(OSError):
            http.client.HTTPConnection("127.0.0.1", door["port"], timeout=2).connect()
        w._set_ai(True)
        self.assertNotEqual(json.loads((self.dir / ".ai.json").read_text("ascii"))["token"], door["token"])
        w.close()
        self.assertFalse((self.dir / ".ai.json").exists(), "關閉視窗，門也要關")
        w = self.open()
        self.addCleanup(w.close)
        self.assertTrue(w.ai.is_open, "開關要記得")

    def test_web_pages_are_blocked(self):
        """就算通關碼是對的，從網頁來的也不行。"""
        w, said = self.on(), []
        w.ai.log = said.append
        door = json.loads((self.dir / ".ai.json").read_text("ascii"))
        here = f"127.0.0.1:{door['port']}"
        for head in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": f"http://{here}"}, {"Host": "evil.example"},
                     {"Host": f"evil.example:{door['port']}"}, {"Host": "127.0.0.1"}):
            con = http.client.HTTPConnection("127.0.0.1", door["port"], timeout=5)
            con.request("POST", "/", '{"tool": ""}', {"Authorization": f"Bearer {door['token']}", **head})
            self.assertEqual(con.getresponse().status, 403, head)
            con.close()
        self.assertIn("從網頁來的", said[0])
        self.assertEqual(self.ask(w, "get_status").get("error"), None)

    def test_an_app_opened_before_the_update(self):
        """AI 手上是舊的工具：回答裡講一次就好。會自己換新的（v69 起），先等它換。"""
        w = self.on()

        def ask(about, name="get_status") -> dict:
            box, window = [], windows.setdefault(str(about), mcp.Window(self.dir))
            window.about = about
            threading.Thread(target=lambda: box.append(window.ask(name, {}, "test")), daemon=True).start()
            self.pump(lambda: box)
            return box[0]
        windows: dict = {}
        told = ["about_update" in ask({"spec": "2025-11-25"})["result"] for _ in range(3)]
        self.assertEqual(told, [True, False, False], "v68 以前的，不會自己換")
        self.assertNotIn("about_update", ask({})["result"], "指令版每次都是新的")
        got = ask({"spec": "2025-11-25", "face": NOW})
        self.assertEqual(("about_update" in got["result"], got["now"], got["fit"]), (False, NOW, True))
        old = {"spec": "2025-11-25", "face": "older"}
        self.assertNotIn("about_update", ask(old)["result"], "剛通知它，還來不及換")
        with mock.patch("core.ai_port.CATCH_UP", 0):
            self.assertEqual(["about_update" in ask(old)["result"] for _ in range(2)], [True, False])
        self.assertEqual(mcp.Window(self.dir).tools(), TOOLS)
        for n in range(1, 9):
            w.shelf.add({"title": "長" * 90 + str(n), "url": f"https://e.example/{n}" + "x" * 900, "site": "假站", "site_key": "fake",
                         "time": "2026-01-01 00:00:00", "path": str(self.dir / "Comic" / str(n))})
        with mock.patch("core.ai_port.fit", side_effect=lambda tool, args, r: {"short": tool}):
            self.assertEqual(ask({"spec": "x", "face": NOW}, "list_shelf")["result"], {"short": "list_shelf"}, "由主程式縮短")
            self.assertEqual(ask({"app": "指令"}, "list_shelf")["result"]["total"], 8, "指令版要完整的")

    def test_the_first_thing_after_an_update_asks_the_user(self):
        """要先問使用者的那一次，回答不會到 AI 手上：不能算講過了，也不能開始算時間。"""
        w = self.on()
        w._set_level("settings", "ask")

        def run(fn, *args):
            box = []
            threading.Thread(target=lambda: box.append(fn(*args)), daemon=True).start()
            self.pump(lambda: box)
            return box[0]
        for about, late, theme in (({"spec": "x"}, True, "dark"), ({"spec": "x", "face": "older"}, False, "light")):
            window, args = mcp.Window(self.dir), {"theme": theme}
            window.about = about
            with mock.patch("core.ai_port.CATCH_UP", 0.3):
                got = run(window.ask, "change_settings", args, "test", True)
                self.assertNotIn("about_update", got["result"])
                time.sleep(0.5)                                     # 使用者想了一下才按
                got = run(window.tell, got["ask"]["key"], "yes", "change_settings", args, "test")
            self.assertEqual((got["result"]["status"], "about_update" in got["result"]), ("done", late), about)

    def test_all_tools_exist(self):
        self.assertEqual(set(self.on().ai.tools), NAMES)

    def test_shelf(self):
        w = self.on()
        self.assertEqual(self.ask(w, "list_shelf")["result"], {REMIND_KEY: REMIND, "total": 0, "manga": []})
        self.shelf(w, 1, "龍珠")
        self.shelf(w, 2, "海賊王")
        self.have("龍珠", 1, 2)
        r = self.ask(w, "list_shelf")["result"]
        self.assertEqual((r["total"], [m["title"] for m in r["manga"]]), (2, ["海賊王", "龍珠"]))
        self.assertEqual(r["manga"][1]["downloaded_chapters"], 2)
        self.assertEqual([m["title"] for m in self.ask(w, "list_shelf", text="龙珠")["result"]["manga"]], ["龍珠"], "簡體也找得到")
        self.assertEqual([m["title"] for m in self.ask(w, "list_shelf", show="unfinished")["result"]["manga"]], ["海賊王"])
        r = self.ask(w, "list_shelf", limit=1)["result"]
        self.assertEqual((len(r["manga"]), r["more"]), (1, 1))
        for odd in ("x", -5, True, 5.0, 201):
            self.assertIn("limit must be", self.ask(w, "list_shelf", limit=odd)["error"])
        self.assertIn("manga", self.ask(w, "list_shelf", limit=None, text=None)["result"], "null 就是沒給")

    def test_site_hides_the_chapters(self):
        """真的回報過：網站要先確認年齡才給章節，AI 只看到 nothing_to_do，以為壞了。每個地方都要說出原因。"""
        w = self.on()
        rec = self.shelf(w)
        self.site.comics = {1: 3}
        for why, word in ((AGE, "18 or older"), ("", "could not read a chapter list")):
            hidden = ParseResult("漫畫", [], {}, None, why)
            with mock.patch("engine.ai_tools.parse_chapter_list", return_value=hidden), \
                    mock.patch("engine.ai_manage.parse_chapter_list", return_value=hidden):
                self.assertIn(word, self.ask(w, "get_manga", id=rec["url"])["result"]["no_chapters_from_site"])
                got = self.ask(w, "download", id=rec["url"], chapters=["missing"])["result"]
                self.assertEqual((got["status"], word in got["next"]), ("no_chapters", True))
                self.assertIn(word, self.ask(w, "use_other_site", id=rec["url"], source=f"{self.site.url}/m/2")["error"])
            with mock.patch("gui.parse_thread.parse_chapter_list", return_value=hidden), \
                    mock.patch("core.updates.parse_chapter_list", return_value=hidden):
                said = ParseThread(w.gw, w.registry, rec["url"], w.dl.gate_of)._read(rec["url"], w.registry.resolve(rec["url"]))
                self.assertEqual("滿 18 歲" in said, why == AGE, said)
                checker = UpdateChecker([], HttpPolicy())
                self.assertEqual("滿 18 歲" in checker._ask(w.registry.resolve(rec["url"]), rec["url"])[1], why == AGE)
        self.assertEqual(self.ask(w, "get_manga", id=rec["url"])["result"]["chapters_on_site"], 3, "沒有讀到的不能記著")

    def test_one_manga(self):
        w = self.on()
        rec = self.shelf(w)
        self.site.comics = {1: 60, 2: 3}
        self.have("漫畫", 1, 2, gone=(2,))
        r = self.ask(w, "get_manga", id=rec["url"])["result"]
        self.assertEqual((r["chapters_on_site"], r["downloaded"], r["not_downloaded"]), (60, 2, {"count": 58, "numbers": "3-60"}))
        self.assertEqual([p["pages"] for p in r["pages_missing_on_site"]], [[2], [2]])
        before = self.site.requests
        r = self.ask(w, "get_manga", id="漫畫", ask_site=False)["result"]
        self.assertEqual((r["chapters_on_disk"], self.site.requests), ({"count": 2, "numbers": "1-2"}, before), "說不要問網站就不要連")
        r = self.ask(w, "get_manga", id=f"{self.site.url}/m/2")["result"]
        self.assertEqual((r["title"], r["downloaded"], r["latest"], "on_shelf" in r), ("漫畫2", 0, "第3話", False), "沒上架的也能看")
        self.assertIn("No manga", self.ask(w, "get_manga", id="沒有這部")["error"])
        self.shelf(w, 3, path=str(self.dir / "x"))
        self.assertIn("Several", self.ask(w, "get_manga", id="漫畫")["error"])
        self.site.down = True
        w._ai_read.clear()
        self.assertIn("error", self.ask(w, "get_manga", id=rec["url"]))

    def test_busy_site_is_left_alone(self):
        w = self.on()
        rec = self.shelf(w)
        w.dl.gate_of("fake").hold(600)
        before = self.site.requests
        self.assertIn("error", self.ask(w, "get_manga", id=rec["url"]))
        self.assertEqual(self.site.requests, before)
        self.assertIn("假站", self.ask(w, "get_status")["result"]["sites_paused"])

    def test_search(self):
        w = self.on()
        self.shelf(w, 1, "龍珠")
        hits = [SearchHit("龙珠", f"{self.site.url}/m/1"), SearchHit("龙珠超", f"{self.site.url}/m/2"), SearchHit("别的", "u")]
        with mock.patch("engine.ai_tools.can_search", return_value=True), mock.patch("engine.ai_tools.ask_site", return_value=hits) as ask:
            r = self.ask(w, "search_manga", text=" 龍珠 ")["result"]
            self.assertEqual([(m["title"], m.get("on_shelf", False)) for m in r["results"]], [("龙珠", True), ("龙珠超", False)])
            ask.side_effect = SiteSays("斷線")
            self.assertEqual(self.ask(w, "search_manga", text="龍珠")["result"], r, "剛搜尋過的不用再問")
            w._ai_read.clear()
            r = self.ask(w, "search_manga", text="龍珠")["result"]
            self.assertEqual((r["found"], r["sites_that_failed"]), (0, {"假站": "SiteSays: 斷線"}))
        self.assertIn("error", self.ask(w, "search_manga", text="  "))

    def test_search_does_not_wait_for_slow_sites(self):
        """規定要隔很久的網站剛讀過一頁：別的網站找到了就先回答，並說還沒問它；都沒找到才等。"""
        w = self.on()
        w.registry.sites["slow"] = SiteConfig.from_dict("slow", {"name": "慢站", "url_patterns": ["slow"], "page_interval": 10})
        asked = []

        def find(_gw, cfg, text):
            asked.append(cfg.key)
            return [SearchHit("龙珠", f"{cfg.key}/1")] if text != "沒有的" or cfg.key == "slow" else []
        gate = w.dl.gate_of("slow")
        with mock.patch("engine.ai_tools.can_search", return_value=True), mock.patch("engine.ai_tools.ask_site", side_effect=find):
            self.assertNotIn("sites_not_asked", self.ask(w, "search_manga", text="龍珠")["result"], "不用等的時候，一起問")
            asked.clear()
            with mock.patch.object(gate, "page_wait", return_value=8.0):
                self.assertNotIn("sites_not_asked", self.ask(w, "search_manga", text="龍珠")["result"], "剛問過的有答案，不算沒問")
                self.assertEqual(asked, [])
                r = self.ask(w, "search_manga", text="龙珠")["result"]
                self.assertEqual((asked, r["found"], r["sites_not_asked"]), (["fake"], 1, ["慢站"]))
                self.assertIn("9 seconds", r["next"])
            asked.clear()
            r = self.ask(w, "search_manga", text="龙珠")["result"]
            self.assertEqual((asked, r["found"], "sites_not_asked" in r), (["slow"], 2, False), "再搜一次，只問剛才沒問的")
            asked.clear()
            with mock.patch.object(gate, "page_wait", return_value=8.0), mock.patch("engine.ai_tools.rank", side_effect=lambda t, h, s: rank("龙珠", h, s)):
                r = self.ask(w, "search_manga", text="沒有的")["result"]
            self.assertEqual((asked, r["found"], "sites_not_asked" in r), (["fake", "slow"], 1, False), "別站都沒有，就要等它，不能說找不到")

    def test_status(self):
        w = self.on()
        self.site.rules = {(2, 3): "hang"}
        t = self.add(w, 1, 2)
        w.dl.start_task(t)
        self.pump(lambda: (2, 3) in self.site.hits)
        r = self.ask(w, "get_status")["result"]["downloads"][0]
        self.assertEqual((r["state"], r["chapters"], r["now"]), ("running", "1/2", "2話"))
        self.site.release.set()


    # ---------- 會改東西的 ----------
    def ok(self, w, name, **args):
        got = self.ask(w, name, **args)
        self.assertNotIn("error", got)
        return got["result"]

    def test_download_then_undo(self):
        w = self.on()
        self.site.comics = {1: 6, 2: 3}
        rec = self.shelf(w)
        self.have("漫畫", 1, 2, 4)
        r = self.ok(w, "get_manga", id=rec["url"])
        self.assertEqual((r["missing_in_between"], r["not_downloaded"]["numbers"]), ("3", "3, 5-6"))
        self.assertEqual([m["missing_in_between"] for m in self.ok(w, "list_shelf", show="gaps")["manga"]], ["3"])
        r = self.ok(w, "download", id=rec["url"], chapters=["1-3", "99"])
        self.assertEqual((r["status"], r["queued"], r["already_downloaded"], r["not_found"]), ("done", {"count": 1, "numbers": "3"}, 2, ["99"]))
        self.pump(lambda: w.dl.tasks[0].state == TaskState.DONE)
        self.assertEqual(self.ok(w, "download", id=rec["url"], chapters=["1-3"])["status"], "nothing_to_do")
        self.assertEqual(len(w.dl.tasks), 1)

        self.site.rules = {(2001, 2): "hang"}                   # 還沒上架的：自動上架，按復原就都拿掉
        r = self.ok(w, "download", id=f"{self.site.url}/m/2", chapters=["missing"])
        self.assertEqual((r["title"], r["queued"]["numbers"], len(w.shelf.all())), ("漫畫2", "1-3", 2))
        self.assertEqual(self.ok(w, "download", id=f"{self.site.url}/m/2", chapters=["1-2"])["already_queued"], 2, "排隊中的不要再排一次")
        self.assertIn("error", self.ask(w, "download", id=rec["url"], chapters=[]))
        self.site.release.set()

    def test_problems_come_first(self):
        """排了很多部，失敗的又在後面：以前只列前 40 個，AI 不知道有失敗，就跟使用者說都還在抓。"""
        w = self.on()
        cfg = w.registry.sites["fake"]
        tasks = [w.dl.add_task(cfg, f"書{n}", [Chapter("1話", f"{self.site.url}/c/{n}")], self.dir / f"書{n}") for n in range(50)]
        for n, state in ((44, TaskState.RUNNING), (47, TaskState.ERROR), (49, TaskState.PARTIAL), (3, TaskState.DONE)):
            tasks[n].state = state
        got = self.ask(w, "get_status")["result"]
        self.assertEqual([(r["title"], r["state"]) for r in got["downloads"][:4]],
                         [("書47", "failed"), ("書49", "incomplete"), ("書44", "running"), ("書0", "waiting")])
        self.assertEqual((len(got["downloads"]), got["more_downloads"]), (40, 9))
        self.assertEqual(got["downloads_by_state"], {"failed": 1, "incomplete": 1, "running": 1, "waiting": 46}, "沒列出來的也要算進去")
        tasks[44].state = TaskState.QUEUED

    def test_download_many_asks_once(self):
        """五部一起說，只問一次；一部不行不能連累其他部，也不能悶不吭聲。"""
        w = self.on()
        self.site.comics = {1: 6, 2: 3, 3: 2, 4: 1}
        rec, url = self.shelf(w), f"{self.site.url}/m/{{}}".format
        self.have("漫畫", 1, 2)
        w._set_level("download", "ask")
        also = [{"id": url(2), "chapters": ["missing"]}, {"id": "沒有這部", "chapters": ["1"]}, {"id": rec["url"], "chapters": ["5"]},
                {"id": url(3), "chapters": ["99"]}, {"id": url(4), "chapters": ["missing"]}]
        r = self.ok(w, "download", id=rec["url"], chapters=["1-3"], also=also)
        self.assertEqual((r["status"], len(w.desk.waiting()), w.dl.tasks), ("waiting_for_user", 1, []))
        asked = w.desk.waiting()[0]
        self.assertEqual((asked.args, asked.lines), ({"m": 3, "n": 6}, ["漫畫 · 3, 5 · 2 話", "漫畫2 · 1-3 · 3 話", "漫畫4 · 1 · 1 話"]),
                         "同一部說兩次的合成一次，每部幾話都要看得到")
        w.desk.decide(asked, True)
        r = self.ok(w, "check_request", request=r["request"], wait=0)
        self.assertEqual([(t["title"], t["queued"]["numbers"]) for t in r["tasks"]], [("漫畫", "3, 5"), ("漫畫2", "1-3"), ("漫畫4", "1")])
        self.assertEqual((r["problems"][0]["id"], r["not_queued"][0]["not_found"]), ("沒有這部", ["99"]))
        self.assertIn("No manga with this id", r["problems"][0]["problem"])
        self.assertEqual({t["task"] for t in r["tasks"]}, {t.task_id for t in w.dl.tasks})
        self.pump(lambda: all(t.state == TaskState.DONE for t in w.dl.tasks))

        r = self.ok(w, "download", id=url(2), chapters=["missing"], also=[{"id": url(4), "chapters": ["1"]}])
        self.assertEqual((r["status"], len(r["not_queued"]), len(w.dl.tasks)), ("nothing_to_do", 2, 3), "都有了就不用問")
        r = self.ok(w, "download", id="甲", chapters=["1"], also=[{"id": "乙", "chapters": ["1"]}])
        self.assertEqual((r["status"], len(r["problems"])), ("failed", 2))
        w._set_level("download", "off")
        self.assertIn("error", self.ask(w, "download", id=url(1), chapters=["1"], also=[{"id": url(2), "chapters": ["1"]}]))

    def test_download_many_counts_together(self):
        """話數上限算全部加起來的，拆成好幾部也躲不掉；按復原就全部拿掉。"""
        w = self.on()
        self.site.comics, self.site.rules = {1: 3, 2: 3}, {(1001, 1): "hang", (2001, 1): "hang"}
        self.addCleanup(self.site.release.set)
        w._settings["ai"]["big"] = 5
        many = {"id": f"{self.site.url}/m/1", "chapters": ["missing"], "also": [{"id": f"{self.site.url}/m/2", "chapters": ["missing"]}]}
        self.assertEqual(self.ok(w, "download", **many)["status"], "waiting_for_user")
        w.desk.decide(w.desk.waiting()[0], False)
        w._settings["ai"]["big"] = 6
        w.desk._no.clear()
        self.assertEqual((self.ok(w, "download", **many)["status"], len(w.dl.tasks), len(w.shelf.all())), ("done", 2, 2))
        w.desk.undo(next(row for row in w.desk.rows() if w.desk.can_undo(row)))
        self.assertEqual(w.dl.tasks, [])
        self.assertNotIn("漫畫2", [r["title"] for r in w.shelf.all()], "還沒開始抓的，連書架一起拿掉")

    def test_deleted_files_are_not_taken_as_downloaded(self):
        """AI 抓完 1-3 話，使用者把資料夾刪了，再說要 1-5 話。AI 憑記憶只要 4-5，不能讓它說前面都有。"""
        w = self.on()
        self.site.comics = {1: 6}
        rec = self.shelf(w)

        def get(*chapters):
            r = self.ok(w, "download", id=rec["url"], chapters=list(chapters))
            self.pump(lambda: all(t.state == TaskState.DONE for t in w.dl.tasks))
            return r
        self.assertEqual(get("1-3")["on_disk_before_this"], {"count": 0})

        def deleted():
            try:
                shutil.rmtree(self.dir / "Comic" / "漫畫")
            except PermissionError:             # Windows 上剛好有人在讀（做縮圖、防毒），等一下就能刪；一直刪不掉才是真的沒關檔案
                return False
            return True
        self.pump(deleted)
        r = get("4-5")
        self.assertEqual((r["on_disk_before_this"], r["earlier_not_on_disk"]), ({"count": 0}, {"count": 3, "numbers": "1-3"}))
        self.assertIn("Never say they are downloaded", r["next"])
        last = self.ok(w, "get_status")["finished"][-1]
        self.assertEqual((last["chapters"], last["chapters_on_disk_now"]), ("2/2", 2), "以前抓過的不能加進來")
        r = get("4-5")
        self.assertEqual((r["status"], r["earlier_not_on_disk"]["count"]), ("nothing_to_do", 3), "沒有要抓的時候也要說")
        self.assertNotIn("earlier_not_on_disk", get("latest"), "只要最新的，不用說前面缺哪些")
        r = get("1-5")
        self.assertEqual((r["queued"]["numbers"], r["already_downloaded"]), ("1-3", 2), "整段都說，就會把刪掉的補回來")
        self.assertNotIn("earlier_not_on_disk", r)
        self.assertEqual(self.ok(w, "get_status")["finished"][-1]["chapters_on_disk_now"], 6)

    def test_volumes_are_named_when_a_range_is_not_found(self):
        """網站前面是卷、後面才是話：說「1-70」找不到時，要告訴 AI 有哪些卷。"""
        w = self.on()
        self.site.comics, self.site.typos = {1: 2}, {1: "第1卷"}
        rec = self.shelf(w)
        r = self.ok(w, "download", id=rec["url"], chapters=["50-70"])
        self.assertEqual((r["status"], r["not_found"], r["listed_without_chapter_numbers"]), ("nothing_to_do", ["50-70"], ["第1卷"]))

    def test_ask_first(self):
        w = self.on()
        self.site.comics = {1: 3}
        rec = self.shelf(w)
        w._set_level("download", "ask")
        r = self.ok(w, "download", id=rec["url"], chapters=["missing"])
        self.assertEqual((r["status"], w.dl.tasks, w.ask_box.isVisible(), w.nav.button(5).count), ("waiting_for_user", [], True, 1))
        self.assertIn("漫畫", w.ask_box.title.text())
        self.assertFalse(w.ask_box.yes_btn.isEnabled(), "剛跳出來的那一下不能按，免得連點")
        self.assertEqual(self.ok(w, "check_request", request=r["request"], wait=0)["status"], "waiting_for_user")
        self.assertIn("error", self.ask(w, "check_request", request=99))
        self.pump(w.ask_box.yes_btn.isEnabled)
        w.ask_box.yes_btn.click()
        self.assertEqual((len(w.dl.tasks), w.ask_box.isVisible()), (1, False))
        self.assertEqual(self.ok(w, "check_request", request=r["request"])["queued"]["count"], 3)
        w._set_level("tasks", "ask")
        r = self.ok(w, "manage_downloads", action="remove", tasks=[w.dl.tasks[0].task_id])
        w.ask_box.reject()                                      # 按 X
        self.assertEqual((self.ok(w, "check_request", request=r["request"])["status"], len(w.dl.tasks)), ("not_allowed", 1))
        w._set_level("shelf", "off")
        self.assertIn("turned this off", self.ask(w, "edit_shelf", action="remove", ids=[rec["url"]])["error"])
        self.assertEqual(len(w.shelf.all()), 1)
        saved = json.loads((self.dir / "settings.json").read_text("utf-8"))["ai"]["allow"]
        self.assertEqual(saved, {"download": "ask", "tasks": "ask", "shelf": "off"})

    def test_tasks(self):
        w = self.on()
        w.dl.set_total(1)
        self.site.rules = {(1, 1): "hang"}
        a, b, c = (self.add(w, n, title=t) for n, t in ((1, "甲"), (2, "乙"), (3, "丙")))
        for i, t in enumerate((a, b, c)):
            t.out_dir = self.dir / str(i)
        w.dl.start_all()
        self.pump(lambda: a.state == TaskState.RUNNING)
        self.ok(w, "manage_downloads", action="first", tasks=[c.task_id])
        self.assertEqual([t.title for t in w.dl.tasks], ["甲", "丙", "乙"])
        w.desk.undo(w.desk.rows()[0])
        self.assertEqual([t.title for t in w.dl.tasks], ["甲", "乙", "丙"])
        self.assertEqual(len(self.ok(w, "manage_downloads", action="pause")["tasks"]), 3)
        self.site.release.set()
        self.pump(lambda: not any(t._submitted for t in w.dl.tasks))
        self.assertEqual(self.ok(w, "manage_downloads", action="pause")["status"], "nothing_to_do")
        self.ok(w, "manage_downloads", action="remove", tasks=[b.task_id])
        self.assertEqual([t.title for t in w.dl.tasks], ["甲", "丙"])
        w.desk.undo(w.desk.rows()[0])
        self.assertEqual([(t.title, t.state) for t in w.dl.tasks], [("甲", TaskState.STOPPED), ("乙", TaskState.STOPPED), ("丙", TaskState.STOPPED)])
        self.ok(w, "manage_downloads", action="resume", tasks=[b.task_id])
        self.pump(lambda: b.state == TaskState.DONE)
        self.assertEqual((a.state, c.state), (TaskState.STOPPED, TaskState.STOPPED))
        for bad in ({"action": "remove"}, {"action": "x"}, {"action": "pause", "tasks": [999]}):
            self.assertIn("error", self.ask(w, "manage_downloads", **bad))

    def test_edit_shelf(self):
        w = self.on()
        self.site.comics = {1: 2, 2: 3}
        one, two = f"{self.site.url}/m/1", f"{self.site.url}/m/2"
        r = self.ok(w, "edit_shelf", action="add", ids=[one, two, "沒有這部", one])
        self.assertEqual((sorted(r["manga"]), list(r["failed"])), (["漫畫1", "漫畫2"], ["沒有這部"]))
        self.assertEqual(self.ok(w, "edit_shelf", action="add", ids=[one])["status"], "nothing_to_do")
        self.ok(w, "edit_shelf", action="follow", ids=[one])
        self.pump(lambda: w._checker is None)
        self.assertEqual([b["title"] for b in w.bookmarks.all()], ["漫畫1"])
        self.site.comics[1] = 4
        w.updates._books[one]["checked"] -= 600
        self.assertEqual(self.ok(w, "check_new")["status"], "started")
        self.pump(lambda: w._checker is None)
        self.assertEqual(self.ok(w, "list_shelf", show="new")["manga"][0]["new_chapters"], {"count": 2, "numbers": "3-4"})
        self.ok(w, "edit_shelf", action="unfollow", ids=[one])
        self.assertEqual(w.bookmarks.all(), [])
        w.desk.undo(w.desk.rows()[0])
        self.assertEqual((len(w.bookmarks.all()), len(w.updates.new(one))), (1, 2), "復原要連新話的紀錄一起回來")
        r = self.ok(w, "download", id=one, chapters=["3"])
        self.assertEqual([c.title for c in w.updates.new(one)], ["第4話"], "排進下載的不用再提醒，其他的要留著")
        self.pump(lambda: w.dl.tasks[0].state == TaskState.DONE)
        r = self.ok(w, "download_new")
        self.assertEqual([(t["title"], t["chapters"]) for t in r["tasks"]], [("漫畫1", 1)])
        self.pump(lambda: all(t.state == TaskState.DONE for t in w.dl.tasks))
        self.assertEqual(self.ok(w, "download_new")["status"], "nothing_to_do")
        self.ok(w, "edit_shelf", action="remove", ids=[one, two])
        self.assertEqual((w.shelf.all(), w.bookmarks.all()), ([], []))
        w.desk.undo(w.desk.rows()[0])
        self.assertEqual((len(w.shelf.all()), len(w.bookmarks.all())), (2, 1))
        r = self.ok(w, "edit_shelf", action="follow", ids=[two])
        w.desk.undo(w.desk.rows()[0])
        self.assertEqual((len(w.shelf.all()), len(w.bookmarks.all())), (2, 1))

    def test_busy_manga_stays(self):
        w = self.on()
        rec = self.shelf(w)
        self.site.rules = {(1, 1): "hang"}
        w.dl.start_task(self.add(w, 1))
        got = self.ask(w, "edit_shelf", action="remove", ids=[rec["url"]])
        self.assertIn("downloading", got["error"])
        self.assertEqual((len(w.shelf.all()), w.desk.rows()[0]["state"]), (1, "failed"))
        self.site.release.set()

    def test_page(self):
        w = self.on()
        self.shelf(w, title="<b>粗</b>")
        self.ok(w, "list_shelf")
        w._go(5)
        w._ai_allow_daily()
        self.assertEqual({p for p in ai_desk.PERMITS if w.desk.level(p) == "do"}, set(ai_desk.DAILY), "刪檔案那幾種不會跟著打開")
        self.assertEqual((w.desk.big, [b.isChecked() for b in w.big_box.buttons]), (200, [False, True, False, False]), "上限不動")
        w._set_level("cbz", "off")
        w._ai_allow_daily()
        w.toast.btn.click()
        self.assertEqual(w.desk.level("cbz"), "off", "按錯可以復原")
        with mock.patch("gui.ai_page.ai_apps.find", return_value=[ai_apps.App("antigravity", "Antigravity", self.dir / "c" / "mcp.json")]):
            w._set_ai(False)
            w._ai_connect(ai_apps.find()[0], True)
            self.assertTrue(w.ai.is_open and w.ai_toggle.isChecked(), "接上就是要用，開關一起打開")
            w._ai_connect(ai_apps.find()[0], False)
        self.assertEqual(json.loads((self.dir / "c" / "mcp.json").read_text("utf-8")), {"mcpServers": {}})
        w._ai_copy()
        box, clip = w.copy_box, self.app.clipboard()
        for code in ("en", "zh"):
            w._set_language(code)
        for (kind, form), pick in zip(ai_apps.FORMS.items(), box.pick.buttons):
            pick.click()
            self.app.processEvents()
            want = [text for _title, text in ai_apps.fields(kind, w._ai_command())]
            texts, copies = box.body.findChildren(QPlainTextEdit), [b for b in box.body.findChildren(QPushButton) if b.text() == "複製"]
            self.assertEqual((box.kind, box.where.text(), len(copies), len(texts)), (kind, form.where, len(want), len(want)))
            for text, copy in zip(want, copies):
                copy.click()
                self.assertEqual((clip.text(), box.said.text()), (text, "複製好了"))
            for b in (*texts, *copies):
                self.assertGreaterEqual(b.height(), b.minimumSizeHint().height() if b in copies else b.minimumHeight(), "不能被切掉")
        box.accept()
        self.app.processEvents()
        w.desk.clear()
        self.app.processEvents()
        self.assertEqual(w.desk.rows(), [])


class GuardTest(ToolTest):
    """v40：實際試出來的漏洞，都要擋住。"""

    def waiting(self, w, name, **args):
        got = self.ask(w, name, **args)
        self.assertEqual(got.get("result", got).get("status"), "waiting_for_user", got)
        return w.desk.requests[got["result"]["request"]]

    def test_what_was_not_done_is_logged_too(self):
        w, said = self.on(), []
        w.ai.log = said.append
        w._set_level("delete", "off")
        self.ask(w, "delete_files", ids=["漫1"])
        self.ask(w, "get_manga", id="沒有這部")
        w.ai._answer({"tool": "run\ncommand", "who": "x"})
        with mock.patch.dict(w.ai.tools, {"get_status": mock.Mock(side_effect=OSError("http://me:secret@10.0.0.1"))}):
            self.assertEqual(self.ask(w, "get_status"), {"error": "Something went wrong in MangaGet (OSError). The user can see more in mangaget.log."})
        with mock.patch.dict(w.ai.tools, {"get_status": mock.Mock(side_effect=requests.HTTPError("HTTP 404"))}):
            self.assertEqual(self.ask(w, "get_status"), {"error": "HTTPError: HTTP 404"}, "網站的問題要讓 AI 知道")
        log = "\n".join(said)
        for word in ("AI 的 delete_files 沒做：The user has turned this off", "AI 的 get_manga 沒做：", "「run command」這個工具", "AI 的 get_status 沒做：OSError (mock.py:"):
            self.assertIn(word, log)
        self.assertNotIn("secret", log)
        self.assertEqual(log.count("delete_files 沒做"), 1)

    def test_unknown_arguments_are_refused(self):
        """實際試出來的：要刪一話，結果問的是刪整部。設成直接做的話，整部就沒了。"""
        w, said = self.on(), []
        w.ai.log = said.append
        w._set_level("delete", "do")
        self.shelf(w, 1, "龍珠")
        self.have("龍珠", 1, 2, 3)
        with mock.patch.object(w, "_ai_delete") as run:
            w.ai.tools["delete_files"] = run
            got = self.ask(w, "delete_files", ids=["龍珠"], chapters=["3"], dry_run=True)["error"]
            run.assert_not_called()
        for word in ("Nothing was done", 'has no "chapters"', 'has no "dry_run"', "ids (required), keep_on_shelf", "tell them so"):
            self.assertIn(word, got)
        self.assertTrue((self.dir / "Comic" / "龍珠" / "第3話").exists())
        self.assertIn("AI 的 delete_files 沒做：Nothing was done", said[-1])

    def test_wrong_arguments_never_mean_everything(self):
        """ids 沒給是「整個書架」。打錯字、給空的，都不能變成整個書架。"""
        w = self.on()
        self.shelf(w, 1, "龍珠")
        for name, more in (("verify_chapters", {"action": "start"}), ("rescan_sources", {"action": "start"}), ("check_new", {}), ("download_new", {})):
            with mock.patch.dict(w.ai.tools, {name: mock.Mock(return_value={})}):
                for bad, word in (({"id": ["龍珠"]}, "did you mean ids?"), ({"ids": []}, "empty"), ({"ids": "龍珠"}, "a list"), ({"ids": [3]}, "text")):
                    self.assertIn(word, self.ask(w, name, **more, **bad)["error"], (name, bad))
                w.ai.tools[name].assert_not_called()
                self.assertNotIn("error", self.ask(w, name, **more, ids=["龍珠"]))

    def test_every_request_has_a_number(self):
        """同一個編號：AI 程式那邊的 id、AI 頁的紀錄、mangaget.log。"""
        w, said = self.on(), []
        w.ai.log = w.desk._log = said.append
        self.shelf(w, 1, "漫1")
        out = io.BytesIO()
        server, box = mcp.Server(self.dir, out), []

        def call(rid, name, **args):
            t = server.line(json.dumps({"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": args}}).encode())
            threading.Thread(target=lambda: (t.join(), box.append(rid)), daemon=True).start()
            self.pump(lambda: rid in box)
        call(41, "edit_shelf", action="remove", ids=["漫1"])
        call("a b/../c", "get_manga", id="沒有這部")
        mark = server.window._mark
        self.assertEqual(w.desk.rows()[0]["ref"], f"{mark}-41")
        self.assertEqual([x for x in said if x.endswith(f" #{mark}-41")][-1].count("漫1"), 1, said)
        self.assertTrue(said[-1].endswith(f" #{mark}-ab..c"), "AI 程式給的字不能照抄進日誌")
        w._go(5)
        w._ai_show_log()
        self.assertTrue(any(f"#{mark}-41" in x.text() for x in w.pages.currentWidget().findChildren(QLabel)))
        self.ask(w, "get_manga", id="沒有這部")
        self.assertRegex(said[-1], r" #[0-9a-f]{4}-1$", "指令版自己數")
        for bad in (None, True, 1.5, [], {}):
            out.seek(0)
            out.truncate()
            self.assertIsNone(server.line(json.dumps({"jsonrpc": "2.0", "id": bad, "method": "tools/list"}).encode()))
            self.assertEqual(json.loads(out.getvalue())["error"]["code"], mcp.BAD_REQUEST, bad)

    def test_raw_errors_never_reach_ai(self):
        """意外的錯誤，每一條路都只告訴 AI 種類；使用者在 AI 頁和日誌看得到完整的。"""
        w, said = self.on(), []
        w.ai.log = w.desk._log = said.append
        self.shelf(w, 1, "漫1")
        path = "D:\\\\私人\\\\漫1"
        odd, busy = RuntimeError(path), PermissionError(13, "Permission denied", path)

        def told(got, *words):
            text = json.dumps(got, ensure_ascii=False)
            self.assertNotIn("私人", text)
            for word in words:
                self.assertIn(word, text)
        for level in ("do", "ask"):
            w._set_level("shelf", level)
            for exc, word in ((odd, "RuntimeError"), (busy, "PermissionError: Permission denied")):
                with mock.patch.object(w.shelf, "remove", side_effect=exc):
                    got = self.ask(w, "edit_shelf", action="remove", ids=["漫1"])
                    if level == "ask":
                        r = w.desk.waiting()[0]
                        w.desk.decide(r, True)
                        got = self.ask(w, "check_request", request=r.number)
                told(got, word)
                self.assertIn("私人", w.desk.rows()[0]["error"], "使用者要看得到完整的原因")
        self.assertIn("私人", "\n".join(said))
        w._set_level("shelf", "do")
        with mock.patch("engine.ai_tools.ask_site", side_effect=odd), mock.patch("engine.ai_tools.can_search", return_value=True):
            told(self.ask(w, "search_manga", text="漫畫"), "RuntimeError")
        with mock.patch("engine.ai_manage.same_title", side_effect=odd), mock.patch("engine.ai_manage.can_search", return_value=True), \
                mock.patch.object(w.registry, "resolve", return_value=None):
            told(self.ask(w, "find_other_sites", id="漫1"), "RuntimeError")
        with mock.patch.object(w, "_ai_open", side_effect=odd):
            told(self.ask(w, "edit_shelf", action="add", ids=[f"{self.site.url}/m/2"]), "RuntimeError")
        (self.dir / "mangaget.log").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [ERROR] x: {path}\n", encoding="utf-8")
        with mock.patch("core.health._cbz", side_effect=odd), mock.patch("core.health._network", return_value=[]):
            told(self.ask(w, "check_health"), "RuntimeError", "see mangaget.log")

    def test_no_other_way_out(self):
        """給 AI 的錯誤只有 for_ai 一個出口。又有人自己寫 str(exc) 的話，這裡會失敗。"""
        for name in ("engine/ai_tools.py", "engine/ai_manage.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual([x.strip() for x in text.splitlines() if re.search(r"str\(exc\)|\{exc[}!:]|repr\(exc", x)], [], name)

    def test_log_says_which_app(self):
        """哪個 AI 程式、哪一版、講哪一版 MCP：每次連線記一行，換了才再記。"""
        w, said = self.on(), []
        w.ai.log = said.append

        def talk(messages):
            out, box = io.BytesIO(), []
            server = mcp.Server(self.dir, out)
            for m in messages:
                if t := server.line(json.dumps({"jsonrpc": "2.0", **m}).encode()):
                    threading.Thread(target=lambda t=t: (t.join(), box.append(1)), daemon=True).start()
                    self.pump(lambda: box)
                    box.clear()
            return server.window._mark
        call = {"method": "tools/call", "params": {"name": "get_status"}}
        a = talk([{"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-ai", "version": "1.2\n3"}}},
                  {"id": 1, **call}, {"id": 2, **call}])
        b = talk([{"id": 1, "method": "tools/call", "params": {"name": "get_status", **NEW}}])
        self.ask(w, "get_status")
        self.assertEqual([x for x in said if "接上了" in x],
                         [f"AI 接上了：claude-ai 1.2 3，MCP 2025-06-18 #{a}", f"AI 接上了：new-app 1，MCP 2026-07-28 #{b}"])

    def test_page_shows_which_ones(self):
        w = self.on()
        for n in (1, 2):
            self.shelf(w, n, f"漫{n}")
        self.ask(w, "edit_shelf", action="remove", ids=["漫1", "漫2"])
        w._go(5)
        w._ai_show_log()
        texts = [x.full() if hasattr(x, "full") else x.text() for x in w.pages.currentWidget().findChildren(QLabel)]
        self.assertIn("漫1、漫2", texts)
        self.assertTrue(any("完成 · 直接做" in t for t in texts))

    def test_shelf_cannot_be_emptied_in_pieces(self):
        w = self.on()
        for n in range(1, 10):
            self.shelf(w, n, f"漫{n}")
        self.assertEqual(self.ask(w, "edit_shelf", action="remove", ids=["漫1", "漫2", "漫3"])["result"]["status"], "done")
        r = self.waiting(w, "edit_shelf", action="remove", ids=["漫4", "漫5", "漫6"])
        self.assertEqual((len(w.shelf.all()), r.here), (6, False))
        self.waiting(w, "edit_shelf", action="remove", ids=[f"漫{n}" for n in range(4, 10)])

    def test_folders(self):
        w = self.on()
        w._set_level("settings", "do")
        for bad in (self.dir, self.dir / "_update-123" / "漫畫", self.dir / "sites", self.dir / "Core" if sys.platform == "win32" else self.dir / "core",
                    "C:\\Windows\\Temp" if sys.platform == "win32" else "/etc/x"):
            self.assertIn("belongs to", self.ask(w, "change_settings", download_folder=str(bad)).get("error", ""), bad)
        new = self.dir / "新位置"
        r = self.waiting(w, "change_settings", download_folder=str(new), theme="dark")
        self.assertFalse(r.here or new.exists(), "設成直接做也要在視窗問，答應之前不碰硬碟")
        w.desk.decide(r, True)
        self.assertEqual((w.download_root, r.state), (new, "done"))
        self.assertEqual(self.ask(w, "change_settings", theme="light")["result"]["status"], "done", "其他設定照舊")

    def test_sites_are_not_asked_again_and_again(self):
        w = self.on()
        rec = self.shelf(w)
        self.site.comics = {1: 5}
        w.bookmarks.add(rec)
        before = self.site.requests
        for _ in range(5):
            self.assertEqual(self.ask(w, "get_manga", id=rec["url"])["result"]["chapters_on_site"], 5)
        self.assertEqual(self.site.requests - before, 1)
        self.site.comics = {1: 7}
        w.dl.set_total(1)
        with mock.patch.object(w.dl, "start_task"):
            self.assertEqual(self.ask(w, "download", id=rec["url"], chapters=["latest 2"])["result"]["queued"]["numbers"], "6-7", "下載不能用舊的")
        self.assertEqual(self.ask(w, "check_new")["result"]["status"], "started")
        self.pump(lambda: w._checker is None)
        self.assertEqual(self.ask(w, "check_new")["result"]["status"], "just_checked")
        w.updates.fail(rec["url"], "HTTP 503")
        self.assertEqual(self.ask(w, "check_new")["result"]["status"], "started", "剛才失敗的可以馬上再試")
        self.pump(lambda: w._checker is None)

    def test_rescans_add_up(self):
        w = self.on()
        for n in (1, 2):
            self.shelf(w, n, f"漫{n}")
        w._set_level("view", "off")
        self.assertIn("turned this off", self.ask(w, "rescan_sources", action="stop")["error"])
        w._set_level("view", "do")
        with mock.patch.object(w, "_rescan_start") as start, mock.patch("engine.ai_manage.SCANS", 3):
            self.assertEqual(self.ask(w, "rescan_sources", action="start")["result"]["status"], "started")
            r = self.waiting(w, "rescan_sources", action="start")
            self.assertEqual(start.call_count, 1)
            w.desk.decide(r, True)
            self.assertEqual((start.call_count, r.answer()["status"]), (2, "started"))

    @unittest.skipIf(sys.platform == "win32", "Windows 沒有這種權限，資料夾本來就是各人的")
    def test_key_is_private(self):
        self.on()
        self.assertEqual((self.dir / ".ai.json").stat().st_mode & 0o777, 0o600)

    def outside(self, **more):
        w = self.on()
        w.close()
        f = self.dir / "settings.json"
        data = json.loads(f.read_text("utf-8"))
        data["ai"] |= more
        f.write_text(json.dumps(data), "utf-8")
        w = self.open()
        self.addCleanup(w.close)
        w._ai_ask_outside()
        return w

    def test_changed_outside(self):
        w = self.outside(allow={"delete": "do"}, big=0)
        self.assertEqual((w.desk.level("delete"), w.desk.big), ("ask", 200), "還沒回答，照比較嚴的")
        box, back, _mine = w.outside_box
        self.assertIn("刪除檔案：先問我 → 直接做", box.text())
        self.assertIs(box.escapeButton(), back)
        back.click()
        self.assertEqual((w.desk.level("delete"), w.desk.big, w._ai_held), ("ask", 200, None))
        w.close()
        again = self.open()
        self.addCleanup(again.close)
        self.assertIsNone(again._ai_held, "回答過就不再問")

    def test_switched_on_outside(self):
        w = self.open()
        w.close()
        f = self.dir / "settings.json"
        f.write_text(json.dumps(json.loads(f.read_text("utf-8")) | {"ai": {"on": True}}), "utf-8")
        with mock.patch("core.mcp.spawn") as spawn, self.assertRaises(mcp.Refused) as no:
            mcp.Window(self.dir).ask("get_status", {}, "test")
        spawn.assert_not_called()
        self.assertIn("outside", str(no.exception))
        from engine.headless import Headless
        h = Headless(self.dir)
        self.assertFalse(h._ai_on())
        h._shut_engine()

    def test_changed_outside_by_the_user(self):
        w = self.outside(allow={"delete": "do"})
        w.outside_box[2].click()
        self.assertEqual((w.desk.level("delete"), w._settings["ai"]["allow"]["delete"], w._ai_held), ("do", "do", None))

    def test_stricter_outside_is_fine(self):
        w = self.outside(allow={"download": "off"})
        self.assertEqual((w._ai_held, w.desk.level("download")), (None, "off"))


for _name in [n for n in dir(_Window) if n.startswith("test_") and n not in ToolTest.__dict__]:
    setattr(ToolTest, _name, None)          # 只借用準備動作，不重跑視窗的測試
for _name in [n for n in dir(ToolTest) if n.startswith("test_") and n not in GuardTest.__dict__]:
    setattr(GuardTest, _name, None)

if __name__ == "__main__":
    unittest.main()
