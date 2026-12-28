"""
ai_port.py — 視窗這一端的門：讓傳話模式（core/mcp.py）把 AI 的話送進來

只開在 127.0.0.1，別台電腦連不到。每次打開都換一個 port 和通關碼，寫在 .ai.json；
網頁或別的程式不知道通關碼，就算猜到 port 也進不來；從網頁來的（有 Origin，或 Host 不是這裡）就算有通關碼也不行。
關掉開關或關閉視窗，門就不在了。
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer

import requests
from PySide6.QtCore import QObject, Qt, Signal

from .ai_args import given, plain, wrong
from .ai_fit import fit
from .ai_tools import NOW, REMIND, REMIND_KEY, SITE_WORDS, TOOLS
from .http_gateway import SiteBusy, SiteSays
from .i18n import tr
from .mcp import BIGGEST, PORT_FILE
from .proxy import ProxyTrouble

UI_WAIT = 20.0              # 等主執行緒最多幾秒
FOR_AI = (requests.RequestException, ProxyTrouble, SiteBusy, SiteSays, re.error)       # 原文可以告訴 AI 的，見 for_ai
CATCH_UP = 5.0              # 通知 AI 程式工具變了之後，給它幾秒重新拿清單
UPDATED = ("MangaGet was updated while this app was open. Everything still works, but this app may still have the older tools and advice. "
           "To get the new ones, the user has to quit this app completely and open it again. Tell them once.")
KNOCK = 600.0               # 通關碼不對的，幾秒內合成一筆，不然一直敲會洗掉日誌


NAMES = (("claude", "Claude"), ("antigravity", "Antigravity"), ("codex", "ChatGPT"), ("chatgpt", "ChatGPT"), ("openai", "ChatGPT"))


def nice_name(who) -> str:
    """AI 程式自己報的名字，換成看得懂的。名字是它自己說的，只給人看，不能拿來決定准不准。"""
    who = " ".join(str(who or "").split())[:40]
    return next((nice for key, nice in NAMES if key in who.lower()), who) or "AI"


def tag(ref: str) -> str:
    """接在日誌一行的最後面：這是哪一次請求。"""
    return f" #{ref}" if ref else ""


class ToolError(Exception):
    """做不到，內容是要告訴 AI 的話（寫英文）。"""


def for_ai(exc: Exception) -> str:
    """
    出錯時告訴 AI 的話。AI 看得到的錯誤一律走這裡，不要自己用 str(exc)：意外的錯誤裡可能有路徑或別的東西。
    給使用者看的（AI 頁、日誌）另外寫完整的。網站和代理的錯誤可以說原文：位址在 Route.safe 就換掉了。
    """
    if isinstance(exc, ToolError):
        return str(exc)
    if isinstance(exc, FOR_AI):
        return f"{type(exc).__name__}: {exc}"[:500]
    if isinstance(exc, OSError) and exc.strerror:       # 「權限不足」這種，不含是哪個檔案
        return f"{type(exc).__name__}: {exc.strerror}"
    return f"Something went wrong in MangaGet ({type(exc).__name__}). The user can see more in mangaget.log."


@dataclass
class Call:
    """AI 現在叫的這一件。"""
    tool: str
    args: dict
    number: int | None = None       # 重新問的時候，沿用原本的申請編號
    chat: bool = False              # 那個 AI 程式能不能當場問使用者
    ask: dict | None = None         # 要在那邊問的話，問什麼（AiDesk 填）
    logged: bool = False            # 結果 AiDesk 已經寫進日誌了
    ref: str = ""                   # 請求編號，見 mcp.Window.ask


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False         # Windows 上開著的話，別的程式可以搶走同一個 port

    def server_bind(self) -> None:      # 原本的會去查電腦的網域名稱，有的網路要等好幾秒
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class AiPort(QObject):
    """
    tools 是 {名稱: 函式(args, 誰)}，在背景執行緒跑，可以慢慢連網；要碰書架或畫面的部分用 ui() 包起來。
    """
    _asked = Signal(object)
    leave = Signal()                    # 視窗要打開了，請無頭版讓位

    def __init__(self, base: Path, tools: dict[str, Callable[[dict, str], object]], logger=None, parent=None):
        super().__init__(parent)
        self.file, self.tools, self.log = Path(base) / PORT_FILE, tools, logger or (lambda m: None)
        self._http: _Http | None = None
        self.headless = False
        self.used, self.asking = time.monotonic(), 0        # 最後一次有人問是什麼時候、現在有幾件還沒回答
        self._count = threading.Lock()
        self.told: Callable[[str, str, str, dict], dict] | None = None      # 使用者在 AI 程式裡回答了，見 AiDesk.told
        self._local = threading.local()                     # 這條執行緒在做哪一件（Call）
        self.current: Call | None = None                   # ui() 裡正在做的那一件，見 AiDesk.context
        self._known: set[tuple] = set()                     # 記過「接上了」的：哪次連線、哪個程式、哪一版 MCP
        self._behind: dict[str, float | None] = {}          # 手上工具還是舊的那幾條連線：什麼時候發現的；講過了是 None
        self._knocks, self._knocked = 0, -KNOCK             # 還沒寫進日誌的有幾次、上次寫是什麼時候
        self._asked.connect(lambda job: job(), Qt.QueuedConnection)

    @property
    def is_open(self) -> bool:
        return self._http is not None

    def start(self) -> None:
        if self._http is not None:
            return
        token = secrets.token_urlsafe(32)
        try:
            self._http = _Http(("127.0.0.1", 0), self._handler(token))
            tmp = self.file.with_name(self.file.name + ".tmp")
            tmp.unlink(missing_ok=True)
            with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as f:   # 同一台 Linux 的別人不能看
                json.dump({"port": self._http.server_port, "token": token}, f)
            os.replace(tmp, self.file)
        except OSError as exc:
            self.log(tr("[警告] AI 連線打不開: {reason}", reason=exc))
            if self._http is not None:
                self._http.server_close()
                self._http = None
            return
        threading.Thread(target=self._http.serve_forever, kwargs={"poll_interval": 0.2}, name="ai", daemon=True).start()

    def stop(self) -> None:
        if self._http is None:
            return
        http, self._http = self._http, None
        try:
            self.file.unlink(missing_ok=True)
        except OSError:
            pass                            # 刪不掉也沒關係：門關了，那個通關碼就沒用了
        http.shutdown()
        http.server_close()
        self._tell_knocks()

    def ui(self, fn: Callable[[], object]) -> object:
        """在主執行緒做一件很快的事，等它做完。"""
        done, box, call = threading.Event(), {}, getattr(self._local, "call", None)

        def job() -> None:
            self.current = call
            try:
                box["ok"] = fn()
            except Exception as exc:  # noqa: BLE001  交回去給問的那一邊
                box["bad"] = exc
            finally:
                self.current = None
            done.set()
        self._asked.emit(job)
        if not done.wait(UI_WAIT):
            raise ToolError("MangaGet is busy. Try again in a moment.")
        if "bad" in box:
            raise box["bad"]
        return box["ok"]

    def _answer(self, ask: dict) -> dict:
        name, args = ask.get("tool"), ask.get("args")
        ref = re.sub(r"[^\w.-]", "", str(ask.get("ref") or ""), flags=re.ASCII)[:48]      # 有一段是 AI 程式給的
        if not name:
            if ask.get("leave") and self.headless:
                self.leave.emit()
                return {"result": "leaving"}
            return {"result": "headless" if self.headless else "here", **({"tools": TOOLS} if ask.get("tools") is True else {})}
        tool = self.tools.get(name) if isinstance(name, str) else None
        if tool is None:
            self.log(tr("AI（{who}）：沒有「{what}」這個工具，沒做", who=nice_name(ask.get("who")), what=" ".join(str(name).split())[:60]) + tag(ref))
            return {"error": f"This version of MangaGet cannot do {name}. Restart the AI app after updating MangaGet."}
        who = nice_name(ask.get("who"))
        self._hello(ref.partition("-")[0], plain(ask.get("app"), 80), plain(ask.get("spec"), 20))
        self.log(tr("AI（{who}）：{what}", who=who, what=name) + tag(ref))
        args = given(args) if isinstance(args, dict) else {}
        call = Call(name, args, chat=ask.get("chat") is True, ref=ref)
        if isinstance(key := ask.get("key"), str) and self.told is not None:
            got = self._run(call, lambda: self.ui(lambda: self.told(key, str(ask.get("answer")), name, args)))
        else:
            got = self._run(call, lambda: self._use(name, args, who))
        if name in SITE_WORDS and isinstance(result := got.get("result"), dict) and result.get("status") != "waiting_for_user":
            got["result"] = {REMIND_KEY: REMIND, **result}          # 放最前面，後面被截掉也看得到
        # 還要先問使用者的那一次不算：回答會被傳話的那邊換掉，AI 看不到，也還沒通知它工具變了
        if ask.get("spec") and not got.get("ask") and isinstance(got.get("result"), dict) and self._is_behind(ref.partition("-")[0], ask.get("face")):
            got["result"] = {**got["result"], "about_update": UPDATED}
        if isinstance(ask.get("face"), str):                        # v69 起的傳話程式：縮短由這裡做，並告訴它現在是哪一版的樣子
            if "result" in got:
                got["result"] = fit(name, args, got["result"])
            got |= {"fit": True, "now": NOW}
        return got

    def _is_behind(self, mark: str, has) -> bool:
        """這條連線的 AI 手上是舊的工具，而且該講了：一條連線只講一次。v69 起會自己換新，先給它一點時間。"""
        with self._count:                           # AI 可能同時送好幾件
            if has == NOW:
                self._behind.pop(mark, None)
                return False
            if len(self._behind) > 500:
                self._behind.clear()
            found = self._behind.setdefault(mark, time.monotonic() - (0 if isinstance(has, str) else CATCH_UP))
            if found is None or time.monotonic() - found < CATCH_UP:
                return False
            self._behind[mark] = None
            return True

    def _hello(self, mark: str, app: str, spec: str) -> None:
        """每次連線記一行：哪個 AI 程式、哪一版、講哪一版 MCP。後面的請求用編號的前四個字對得回來。"""
        if spec and (mark, app, spec) not in self._known:
            if len(self._known) > 500:
                self._known.clear()
            self._known.add((mark, app, spec))
            self.log(tr("AI 接上了：{app}，MCP {spec}", app=app or "?", spec=spec) + tag(mark))

    def _use(self, name: str, args: dict, who: str) -> object:
        """參數不對的，工具連叫都不會叫到。"""
        if bad := wrong(name, args):
            raise ToolError(bad)
        return self.tools[name](args, who)

    def _run(self, call: Call, do: Callable[[], object]) -> dict:
        self._local.call = call
        with self._count:
            self.asking += 1
        try:
            got = {"result": do()}
            return {**got, "ask": call.ask} if call.ask else got
        except ToolError as exc:
            if not call.logged:                 # 沒開放、剛被拒絕過、參數不對：沒做的也要查得到
                self.log(tr("AI 的 {what} 沒做：{reason}", what=call.tool, reason=" ".join(str(exc).split())[:300]) + tag(call.ref))
            return {"error": str(exc)}
        except Exception as exc:  # noqa: BLE001  網站連不上之類的
            at = traceback.extract_tb(exc.__traceback__)[-1]
            self.log(tr("AI 的 {what} 沒做：{reason}", what=call.tool, reason=f"{type(exc).__name__} ({Path(at.filename).name}:{at.lineno})") + tag(call.ref))
            return {"error": for_ai(exc)}
        finally:
            self._local.call = None
            with self._count:
                self.asking -= 1
            self.used = time.monotonic()

    def _knock(self) -> None:
        """有人拿錯的通關碼來，或是從網頁來。第一次馬上記，之後的合在一起。"""
        with self._count:
            self._knocks += 1
            now = time.monotonic()
            if now - self._knocked < KNOCK:
                return
            self._knocked = now
        self._tell_knocks()

    def _tell_knocks(self) -> None:
        with self._count:
            n, self._knocks = self._knocks, 0
        if n:
            self.log(tr("[警告] 有程式想連進 AI 功能，但通關碼不對，或是從網頁來的，已經擋下（{n} 次）", n=n))

    def again(self, name: str, args: dict, who: str, number: int, done: Callable[[dict], None], ref: str = "") -> None:
        """上一個程式沒問到使用者的那一件，在這裡重新問一次。done(回答) 在主執行緒叫。"""
        def go() -> None:
            got = self._run(Call(name, args, number, ref=ref), lambda: self._use(name, args, who)) if name in self.tools else {"error": "gone"}
            try:
                self._asked.emit(lambda: done(got))
            except RuntimeError:            # 視窗已經關了
                pass
        threading.Thread(target=go, name="ai", daemon=True).start()

    def _handler(self, token: str):
        port, want = self, f"Bearer {token}".encode()

        class Handler(BaseHTTPRequestHandler):
            timeout = 30

            def do_POST(self) -> None:
                size = self.headers.get("Content-Length", "")
                if not size.isdigit() or int(size) > BIGGEST:
                    self.close_connection = True
                    return self._say(400, {})
                raw = self.rfile.read(int(size))        # 不管要不要理它都先聽完，不然 Windows 會直接斷線，對方收不到回答
                # 我們自己的傳話程式不會有 Origin；Host 不對，是網頁把別的網址指到這台電腦
                web = self.headers.get("Origin") is not None or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                known = hmac.compare_digest(self.headers.get("Authorization", "").encode("utf-8", "replace"), want)
                if web or not known:
                    port._knock()
                    return self._say(403, {})
                try:
                    ask = json.loads(raw)
                except ValueError:
                    return self._say(400, {})
                self._say(200, port._answer(ask if isinstance(ask, dict) else {}))

            def _say(self, code: int, body: dict) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass                    # 問的人已經走了

            def log_message(self, *args) -> None:
                pass
        return Handler
