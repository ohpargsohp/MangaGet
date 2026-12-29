"""
mcp.py — 傳話模式：MangaGet.exe --mcp

AI 程式（Claude Desktop、Antigravity…）會自己把這個模式叫起來，用標準輸入輸出講 MCP：一行一個 JSON。
這裡不開視窗、不碰書架檔案，只把話轉給正在跑的 MangaGet（core/ai_port.py）；沒有的話，叫起沒有視窗的那一種（--headless）。
所以真正做事的永遠只有一個，好幾個 AI 一起用也不會搶。指令版（cli.py）也是用這裡的 Window 傳話。

MCP 有新舊兩種開場，都要會：
  2025-11-25 以前  先 initialize，之後才問事情
  2026-07-28       沒有開場，每句話自己帶版本；server/discover 可以先問有哪些版本
請 AI 程式當場問使用者（elicitation）也是兩種：
  2025-11-25 以前  我們送一個問題過去，等它回；等太久就先回 AI「還在問」，之後答了再補
  2026-07-28       回答裡寫明「要先問這個」，它問完帶著答案和 requestState 再叫一次

這個檔案只用 Python 內建的東西，也不載入 Qt，才會一叫就醒。
用得到的一開始就全部載入（ctypes、encodings.idna 平常是用到才載入）：AI 連著的時候可能會一鍵更新，
檔案換掉以後才去讀，就讀不到了。

更新之後，這一份還是舊的，直到 AI 程式重開。所以它只傳話（v69 起）：工具清單跟主程式拿，回答也由主程式縮短；
發現主程式更新過，就換上新的清單，通知 AI 程式再拿一次（tools/list_changed；2026-07-28 的要先 subscriptions/listen）。
"""

from __future__ import annotations

import ctypes  # noqa: F401
import encodings.idna  # noqa: F401
import http.client
import itertools
import json
import os
import sys
import threading
import time
from pathlib import Path

from . import VERSION
from .ai_fit import fit
from .ai_tools import INSTRUCTIONS, NAMES, NOW, TOOLS, face
from .spawn import program, spawn

OLD = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
NEW = ("2026-07-28",)
META = "io.modelcontextprotocol/"
ALLOW_FILE = "ai_allow.json"    # 使用者在畫面上決定的權限，見 engine/ai_tools.py 的 _ai_keep
PORT_FILE = ".ai.json"          # 視窗寫的：在哪個 port、通關碼
OPEN_WAIT = 30.0                # 叫起來最多等幾秒
HEADLESS = "--headless"
NOTE = ".headless"              # 叫起來時沒辦法帶參數的話，用這個檔案說「不要開視窗」
QUESTION = "allow"              # 新的規格裡，要問的那一題叫什麼
NOTE_GOOD = 60                  # 那個檔案幾秒內有效
ANSWER_WAIT = 120.0             # 一件事最多等幾秒
CHAT_STAY = 45.0                # 在 AI 程式裡問使用者時，最多讓 AI 等幾秒；很多 AI 程式一分鐘沒回答就放棄
CHAT_END = 600.0                # 那個問題最多留幾秒
LINE = 1 << 18                  # AI 程式一句話最多多長。轉給 MangaGet 時中文會變成兩三倍，那邊收 BIGGEST
BIGGEST = 1 << 20
BAD_JSON, BAD_REQUEST, NO_METHOD, BAD_PARAMS, BAD_VERSION = -32700, -32600, -32601, -32602, -32022

OFF = ("The user has not allowed AI and commands to use MangaGet. Ask them to open MangaGet, go to the AI page, and turn on "
       "\"讓 AI 使用 MangaGet\" (\"让 AI 使用 MangaGet\" or \"Let AI use MangaGet\"). Do not try to change the setting yourself.")
OUTSIDE = ("The AI switch was turned on from outside MangaGet, so it does not count until the user confirms it. Ask them to open MangaGet "
           "and answer the question there. Do not try to change any MangaGet files yourself.")
SILENT = ("MangaGet did not answer. It may be showing a message that is waiting for the user, or be an older version. "
          "Ask the user to look at the MangaGet window, then try again.")


class Refused(Exception):
    """轉不過去，內容是要告訴 AI 的話。"""


class Window:
    """
    正在跑的那個 MangaGet，有沒有視窗都一樣。
    每次請求都有編號，日誌和 AI 頁的紀錄會寫 #這個。前面四個字是這次連線的（好幾個 AI 的編號都從 1 開始，不然分不出來），
    後面是 AI 程式給的 JSON-RPC id；指令版沒有，就自己數。
    """

    def __init__(self, base: Path):
        self.base, self._opening = Path(base), threading.Lock()
        self.about: dict[str, str] = {}         # AI 程式和它講的 MCP 是哪一版，Server 填
        self._mark, self._count = os.urandom(2).hex(), itertools.count(1)

    def _ref(self, rid) -> str:
        return f"{self._mark}-{next(self._count) if rid is None else rid}"

    def _read(self, name: str) -> dict:
        try:
            data = json.loads((self.base / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def read_settings(self) -> dict:
        return self._read("settings.json")

    def _post(self, body: dict, wait: float) -> dict | None:
        """連不上回 None：檔案可能是當機留下的。"""
        door = self._read(PORT_FILE)
        if not door.get("port"):
            return None
        con = http.client.HTTPConnection("127.0.0.1", int(door["port"]), timeout=wait)
        try:
            con.connect()
        except OSError:
            return None
        try:
            con.request("POST", "/", json.dumps(body).encode(), {"Authorization": f"Bearer {door.get('token', '')}",
                                                                "Content-Type": "application/json"})
            r = con.getresponse()
            raw = r.read()
            if r.status != 200:
                return None             # 那個 port 現在是別的程式的
            return json.loads(raw)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise Refused(SILENT) from exc
        finally:
            con.close()

    def ask(self, name: str, args: dict, who: str, chat: bool = False, rid=None) -> dict:
        """chat：對方可以當場問使用者。要問的話，回答裡會多一個 ask（key 和要問的內容）。"""
        body = {"tool": name, "args": args, "who": who, "ref": self._ref(rid), **self.about, **({"chat": True} if chat else {})}
        got = self._post(body, ANSWER_WAIT)
        if got is None:
            self._open()
            got = self._post(body, ANSWER_WAIT)
        if got is None:
            raise Refused(SILENT)
        return got

    def tools(self) -> list[dict] | None:
        """正在跑的那一個有哪些工具。沒在跑、或是 v68 以前的，回 None；不會為了這個把它叫起來。"""
        try:
            got = (self._post({"tool": "", "tools": True}, 3) or {}).get("tools")
        except Refused:
            return None
        good = isinstance(got, list) and got and all(isinstance(t, dict) and isinstance(t.get("name"), str) and isinstance(t.get("inputSchema"), dict)
                                                     for t in got)
        return got if good else None

    def tell(self, key: str, answer: str, name: str, args: dict, who: str, rid=None) -> dict:
        """使用者在 AI 程式裡回答了。"""
        got = self._post({"tool": name, "args": args, "who": who, "key": key, "answer": answer, "ref": self._ref(rid), **self.about}, ANSWER_WAIT)
        if got is None:
            raise Refused("MangaGet was closed before the user answered, so nothing was done.")
        return got

    def _open(self) -> None:
        if (self.read_settings().get("ai") or {}).get("on") is not True:
            raise Refused(OFF)
        with self._opening:
            if self._post({"tool": ""}, 5) is not None:         # 別句話已經把它打開了
                return
            if self._read(ALLOW_FILE).get("on") is False:       # 開關是在外面打開的，無頭版不會理它，不用白等
                raise Refused(OUTSIDE)
            if getattr(sys, "frozen", False):           # 指令版的 sys.executable 是它自己，所以要寫明
                spawn(program(self.base), HEADLESS, leave_job=True, note=self.base / NOTE)
            else:
                spawn(Path(sys.executable), str(self.base / "main.py"), HEADLESS, cwd=self.base, leave_job=True)
            end = time.monotonic() + OPEN_WAIT
            while time.monotonic() < end:
                time.sleep(0.3)
                if self._post({"tool": ""}, 5) is not None:
                    return
        raise Refused(SILENT)


def quiet(fn) -> None:
    """背景裡補做的，連不上就算了：MangaGet 那邊自己會處理沒有答案的。"""
    try:
        fn()
    except (Refused, OSError, ValueError):
        pass


def make_way(base: Path) -> bool:
    """視窗要打開了：請正在跑的無頭版收拾好、讓位。沒有無頭版在跑回 False。"""
    try:
        return (Window(base)._post({"tool": "", "leave": True}, 5) or {}).get("result") == "leaving"
    except Refused:
        return False


def quietly(base: Path, args: list[str]) -> bool:
    """這次是不是要用沒有視窗的方式跑。"""
    note = Path(base) / NOTE
    try:
        fresh = 0 <= time.time() - note.stat().st_mtime < NOTE_GOOD
        note.unlink()
    except OSError:
        fresh = False
    return HEADLESS in args or fresh


def _can_ask(capabilities) -> bool:
    """對方說它能不能問使用者。只寫 {} 就是能用表單問；只寫 url 的不行。"""
    how = capabilities.get("elicitation") if isinstance(capabilities, dict) else None
    return isinstance(how, dict) and (not how or "form" in how)


def _meant(got) -> str:
    """使用者怎麼回答。只有送出、而且勾了允許才算允許；關掉或看不懂的，改在 MangaGet 的視窗問。"""
    got = got if isinstance(got, dict) else {}
    if got.get("action") == "accept":
        content = got.get("content")
        return "yes" if isinstance(content, dict) and content.get("allow") is True else "no"
    return "no" if got.get("action") == "decline" else "later"


class Server:
    def __init__(self, base: Path, out, window: Window | None = None):
        self.window, self._out, self._lock = window or Window(base), out, threading.Lock()
        self.who, self.app, self.spec, self.can_ask = "", "", "", False
        self._asking: dict[str, list] = {}          # 送去問使用者、還沒回來的：編號 → [有答案了, 答案]
        self._count = itertools.count(1)
        self._busy: set[tuple] = set()              # 還沒回答的請求編號
        self.tools, self._names = TOOLS, NAMES      # 現在有哪些工具
        self._face, self._now = NOW, NOW            # AI 程式手上的是哪一種、主程式現在是哪一種（見 ai_tools.face）
        self._turn = threading.Lock()               # 換清單、通知，一次一件
        self._listening: dict[tuple, bool] = {}     # 2026-07-28 的：一直開著的請求 → 要不要聽「工具變了」

    def _send(self, message: dict) -> None:
        raw = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode("utf-8") + b"\n"
        with self._lock:
            self._out.write(raw)
            self._out.flush()

    def _fail(self, rid, code: int, text: str, **more) -> None:
        self._send({"id": rid, "error": {"code": code, "message": text, **more}})

    def line(self, raw: bytes) -> threading.Thread | None:
        """處理一行。工具可能要等網站回答，所以另開執行緒，才不會擋住後面的話。"""
        try:
            m = json.loads(raw)
        except ValueError:
            return self._fail(None, BAD_JSON, "Parse error")
        if not isinstance(m, dict) or not isinstance(m.get("method"), str):
            if isinstance(m, dict) and ("result" in m or "error" in m):       # 對方的回答
                if (slot := self._asking.get(str(m.get("id")))) is not None:
                    slot[1] = m.get("result")
                    slot[0].set()
            else:
                self._fail(m.get("id") if isinstance(m, dict) else None, BAD_REQUEST, "Invalid request")
            return None
        if "id" not in m:                   # 只是通知（initialized、cancelled…），不用回
            stop = (m.get("params") if isinstance(m.get("params"), dict) else {}).get("requestId")
            if m["method"] == "notifications/cancelled" and isinstance(stop, (str, int)) and (type(stop), stop) in self._listening:
                del self._listening[type(stop), stop]
                self._busy.discard((type(stop), stop))
            return None
        rid, method = m["id"], m["method"]
        if not isinstance(rid, (str, int)) or isinstance(rid, bool):        # 規格不准空的；沒有編號，之後也查不到是哪一次
            return self._fail(None, BAD_REQUEST, "id must be a string or an integer")
        busy = type(rid), rid                       # 1 和 "1" 是不同的編號
        if busy in self._busy:                      # 兩個一樣的話，回答分不出是誰的
            return self._fail(None, BAD_REQUEST, f"id {rid!r} is already used by a request that has not been answered yet"[:200])
        params = m.get("params") if isinstance(m.get("params"), dict) else {}
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        version = meta.get(META + "protocolVersion")
        if version is not None and version not in OLD + NEW:
            return self._fail(rid, BAD_VERSION, "Unsupported protocol version",
                              data={"supported": [*NEW, *OLD], "requested": version})
        client = meta.get(META + "clientInfo") or params.get("clientInfo")
        if isinstance(client, dict):
            self.who = str(client.get("title") or client.get("name") or "")[:60]
            self.app = f"{client.get('name') or ''} {client.get('version') or ''}"[:80]
        new = version in NEW

        def reply(result: dict, keep: bool = False) -> None:
            if new:
                result = {"resultType": "complete", **result,
                          "_meta": {META + "serverInfo": {"name": "MangaGet", "version": VERSION}}}
                if keep:
                    result |= {"ttlMs": 0, "cacheScope": "private"}
            self._send({"id": rid, "result": result})

        if method == "initialize":
            self.can_ask = _can_ask(params.get("capabilities"))
            asked = params.get("protocolVersion")
            self.spec = asked if asked in OLD else OLD[-1]
            reply({"protocolVersion": self.spec, "capabilities": {"tools": {"listChanged": True}},
                   "serverInfo": {"name": "MangaGet", "version": VERSION}, "instructions": INSTRUCTIONS})
        elif method == "server/discover":
            reply({"supportedVersions": list(NEW), "capabilities": {"tools": {"listChanged": True}}, "instructions": INSTRUCTIONS}, keep=True)
        elif method == "ping":
            reply({})
        elif method == "tools/list":
            self._renew()
            self._face = face(self.tools)
            reply({"tools": self.tools}, keep=True)
        elif method == "subscriptions/listen" and new:
            wants = params.get("notifications") if isinstance(params.get("notifications"), dict) else {}
            on = wants.get("toolsListChanged") is True
            self._busy.add(busy)                    # 這個請求一直開著，到對方取消為止
            self._listening[busy] = on
            self._send({"method": "notifications/subscriptions/acknowledged", "params": {
                "_meta": {META + "subscriptionId": rid}, "notifications": {"toolsListChanged": True} if on else {}}})
        elif method == "tools/call":
            args = {} if params.get("arguments") is None else params["arguments"]       # [] 和 "" 不是沒給，是給錯
            if not isinstance(args, dict):
                return self._fail(rid, BAD_PARAMS, "arguments must be an object")
            if not isinstance(params.get("name"), str):
                return self._fail(rid, BAD_PARAMS, "name must be a string")
            if new:
                state, answers = params.get("requestState"), params.get("inputResponses")
                back = (state, answers.get(QUESTION) if isinstance(answers, dict) else None) if isinstance(state, str) else None
                more = {"chat": _can_ask(meta.get(META + "clientCapabilities")), "new": True, "back": back}
            else:
                more = {"chat": self.can_ask, "new": False, "back": None}
            self.window.about = {"app": self.app, "spec": version or self.spec, "face": self._face}
            self._busy.add(busy)

            def answer(result: dict) -> None:
                self._busy.discard(busy)            # 先拿掉再回：對方一收到就可以再用這個編號
                reply(result)
            t = threading.Thread(target=self._call, args=(params["name"], args, answer, rid), kwargs=more, daemon=True)
            t.start()
            return t
        else:
            self._fail(rid, NO_METHOD, f"Method not found: {method}")
        return None

    def too_long(self) -> None:
        self._fail(None, BAD_REQUEST, f"Request too large. One message can be {LINE >> 10} KB at most")

    def _renew(self) -> bool:
        """跟主程式拿現在的工具清單。拿不到就繼續用手上的，回 False。"""
        if got := self.window.tools():
            self.tools, self._names = got, frozenset(t["name"] for t in got)
        return bool(got)

    def _changed(self, now) -> None:
        """回答裡說主程式更新過了：換上新的清單，通知 AI 程式。它不理的話，舊的工具照樣能用。"""
        with self._turn:                            # AI 可能同時送好幾件，通知一次就好
            if not isinstance(now, str) or now == self._now:
                return
            before = self.tools
            if not self._renew():
                return                              # 下一次回答再試
            self._now = now
            if self.tools == before:
                return
        if self.spec:                               # 先 initialize 的那一種
            self._send({"method": "notifications/tools/list_changed"})
        for (_kind, rid), on in list(self._listening.items()):
            if on:
                self._send({"method": "notifications/tools/list_changed", "params": {"_meta": {META + "subscriptionId": rid}}})

    def _call(self, name, args: dict, reply, rid, chat: bool, new: bool, back: tuple | None) -> None:
        got: dict = {}
        try:
            if name not in self._names:
                raise Refused(f"Unknown tool: {name}")
            if back:
                got = self.window.tell(back[0], "" if back[1] is None else _meant(back[1]), name, args, self.who, rid)
            else:
                got = self.window.ask(name, args, self.who, chat, rid)
            if ask := got.get("ask"):
                if new:
                    return reply({"resultType": "input_required", "requestState": ask["key"], "inputRequests": {
                        QUESTION: {"method": "elicitation/create", "params": {"mode": "form", **ask["params"]}}}})
                got = self._ask_here(ask, name, args, rid) or got
            result = got.get("result")
            text, bad = json.dumps(result if got.get("fit") is True else fit(name, args, result), ensure_ascii=False), False
            if "error" in got:
                text, bad = str(got["error"]), True
        except Refused as exc:
            text, bad = str(exc), True
        except Exception as exc:  # noqa: BLE001  不管出什麼事都要回答，不然 AI 會一直等
            text, bad = f"MangaGet could not do this ({type(exc).__name__}).", True
        reply({"content": [{"type": "text", "text": text}], "isError": bad})
        quiet(lambda: self._changed(got.get("now")))

    def _ask_here(self, ask: dict, name: str, args: dict, call) -> dict | None:
        """舊的規格：直接送問題過去。太久沒回先回 None，答案晚點來也算數（MangaGet 那邊會自己改跳視窗）。"""
        rid, slot = f"mangaget-{next(self._count)}", [threading.Event(), None]
        self._asking[rid] = slot
        self._send({"id": rid, "method": "elicitation/create", "params": ask["params"]})

        def finish() -> dict:
            del self._asking[rid]
            return self.window.tell(ask["key"], _meant(slot[1]), name, args, self.who, call)

        def late() -> None:
            if not slot[0].wait(CHAT_END - CHAT_STAY):
                del self._asking[rid]
                return self._send({"method": "notifications/cancelled", "params": {"requestId": rid, "reason": "Nobody answered in time."}})
            quiet(finish)
        if slot[0].wait(CHAT_STAY):
            return finish()
        threading.Thread(target=late, daemon=True).start()
        return None

    def gone(self) -> None:
        """AI 程式走了：還沒回答的，改在 MangaGet 的視窗問。"""
        for slot in list(self._asking.values()):
            slot[0].set()


def lines(stream):
    """一行一行讀。超過 LINE 的不收進記憶體，回 None。"""
    while raw := stream.readline(LINE + 1):
        if len(raw) <= LINE or raw.endswith(b"\n"):
            yield raw
            continue
        while raw and not raw.endswith(b"\n"):
            raw = stream.readline(1 << 16)
        yield None


def run(base: Path) -> int:
    if sys.stdin is None or sys.stdout is None:     # 使用者自己點開的，沒有人在另一頭
        return 0
    out = sys.stdout.buffer
    sys.stdout = sys.stderr or open(os.devnull, "w")    # noqa: SIM115  這條線只能講 MCP，別的東西不准印進去
    server, calls = Server(base, out), []
    try:
        for raw in lines(sys.stdin.buffer):
            if raw is None:
                server.too_long()
            elif raw.strip() and (t := server.line(raw)):
                calls = [c for c in calls if c.is_alive()] + [t]
        server.gone()
        for t in calls:                             # 對方不再說話了，已經在問的還是回完
            t.join(5)
    except (OSError, KeyboardInterrupt):            # AI 程式關掉了
        pass
    return 0
