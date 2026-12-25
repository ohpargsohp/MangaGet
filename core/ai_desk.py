"""
ai_desk.py — AI 要做的事都先到這裡：准不准、要不要先問使用者、做過什麼

每一種權限有三段："off" 關閉、"ask" 先問我、"do" 直接做，存在 settings.json 的 ai。只有使用者在畫面上能改，
沒有任何 AI 工具會碰它，不然 AI 把自己的權限打開，其他開關就沒有意義了。

先問我：AI 馬上拿到一個申請編號，不用乾等；使用者按了允許才真的去做。一次只准那一件，內容變了要重新申請。
在哪裡問：那個 AI 程式能當場問使用者的話，就在那邊問（core/mcp.py 轉過去），兩分鐘沒回答再跳視窗；不能的話直接跳視窗。
AI 程式不是我們的，答案是它轉回來的，所以救不回來、影響最大的（WINDOW_ONLY）一律只在 MangaGet 的視窗問。
答案要帶著一次性的通關碼（key），它只給 AI 程式，不會出現在給 AI 看的文字裡。
沒有視窗的時候（無頭版）沒辦法問，就先記在 ai_waiting.json，等使用者打開視窗，用原本的工具和參數重新問一次。
這裡全部只在主執行緒用，只有 Request.wait() 可以在背景等。
"""

from __future__ import annotations

import hmac
import itertools
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .ai_port import ToolError
from . import safe_json
from .i18n import tr
from .json_store import JsonListStore

LEVELS = ("off", "ask", "do")
# 有哪些權限，和還沒設過時的預設值。順序就是畫面上的順序。會換掉、刪掉東西，或改到設定的，預設先問
PERMITS = {"view": "do", "download": "do", "tasks": "do", "shelf": "do", "cbz": "do",
           "source": "ask", "delete": "ask", "settings": "ask", "sites": "ask"}
BIG = 200                   # 一次超過這麼多話，設成「直接做」也先問；0 是不限
WINDOW_ONLY = ("delete", "sites")       # 這些不在 AI 程式裡問
CHAT_WAIT = 120.0           # 在 AI 程式裡問了，幾秒沒回答就也跳視窗；兩邊都能答，先答的算
SHOW_LINES = 8              # 問的時候最多列幾個細項
PATIENCE = 600.0            # 沒人理的申請，幾秒後當作不允許
KEEP = 300                  # 紀錄最多留幾筆
HOLD = 86400                # 沒有視窗時記下來的申請，最多留幾秒
WAITING = "ai_waiting.json"
MERGE = 600                 # 幾秒內連續看同樣的東西，合成一筆


def one_line(value, most: int = 300):
    """
    漫畫名和話名是網站寫的，AI 給的字也不能全信：換行和看不見的字都變成空格，
    不然它可以在「要不要允許」的視窗裡多寫幾行，假裝是 MangaGet 說的。
    """
    if isinstance(value, str):
        text = " ".join("".join(c if c.isprintable() else " " for c in value).split())
        return text if len(text) <= most else text[:most] + "…"
    return [one_line(v, most) for v in value] if isinstance(value, (list, tuple)) else value


@dataclass
class Request:
    """一件事。text/args 是中文原文和要填的字，顯示時才翻譯；lines 是細項（漫畫名、話名）。"""
    who: str
    text: str
    args: dict
    lines: list[str]
    run: Callable[[], tuple[dict, Callable[[], None] | None]]       # 回傳（給 AI 的結果, 復原）
    number: int = 0
    state: str = "waiting"      # waiting / done / refused / expired / failed
    result: dict = field(default_factory=dict)
    since: float = field(default_factory=time.monotonic)
    at: float = field(default_factory=time.time)
    row: dict | None = None
    call: tuple | None = None   # （工具, 參數）：沒有視窗時，之後靠它重新問
    screen: bool = True         # 有沒有視窗可以按
    here: bool = False          # 正在 AI 程式裡問，還沒跳視窗
    key: str = ""               # 在 AI 程式裡回答時要帶的通關碼，用一次就沒了
    _over: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        self.args, self.lines = {k: one_line(v) for k, v in self.args.items()}, one_line(self.lines)

    def wait(self, seconds: float) -> None:
        self._over.wait(seconds)

    def words(self) -> list[str]:
        """給使用者看的細項。"""
        n = len(self.lines) - SHOW_LINES
        return self.lines[:SHOW_LINES] + ([tr("…還有 {n} 個", n=n)] if n > 0 else [])

    def question(self) -> dict:
        """請 AI 程式幫忙問的內容（MCP 的 elicitation）。沒有預設值，使用者要自己勾。"""
        what = tr("{who} 想要：{what}", who=self.who, what=tr(self.text, **self.args))
        return {"key": self.key, "params": {"message": "\n".join([what, *self.words()])[:2000], "requestedSchema": {
            "type": "object", "required": ["allow"], "properties": {"allow": {
                "type": "boolean", "title": tr("允許這一次"), "description": tr("勾選再送出，MangaGet 才會做。")}}}}}

    def answer(self) -> dict:
        """告訴 AI 現在怎樣了。"""
        if self.state == "waiting" and self.here:
            return {"status": "waiting_for_user", "request": self.number,
                    "next": "The user is being asked in this app right now. Call check_request to get the answer."}
        return {"waiting": {"status": "waiting_for_user", "request": self.number, "next": (
                    "The user has to click Allow in the MangaGet window. Tell them, then call check_request." if self.screen else
                    "No MangaGet window is open, so nobody could be asked yet. Tell the user to open MangaGet and click Allow, or call "
                    "show_window to open it for them. Then call check_request.")},
                "refused": {"status": "not_allowed", "next": "The user said no. Do not ask again unless they bring it up."},
                "expired": {"status": "expired", "next": "Nobody answered in time, so nothing was done. Ask the user before trying again."},
                "failed": {"status": "failed", **self.result}}.get(self.state) or {"status": "done", **self.result}


class AiDesk(QObject):
    changed = Signal()              # 紀錄或等待中的申請有變
    asked = Signal(object)          # 有新的申請，要請使用者決定

    def __init__(self, path: Path, settings: Callable[[], dict], logger=None, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._store = JsonListStore(path, logger=logger)
        self._waiting = Path(path).with_name(WAITING)
        for row in self._store.items:
            if row.get("state") == "waiting":               # 上次沒有正常關閉
                row["state"] = "expired"
        self.screen = True                                  # 無頭版會改成 False
        self.context: Callable[[], object | None] = lambda: None     # 現在是哪個工具在問，見 AiPort.current
        self._numbers = itertools.count(1)
        self.requests: dict[int, Request] = {}
        self._undo: dict[int, Callable[[], None]] = {}      # id(紀錄) → 復原；只在這次開著的時候有
        self._met: set[str] = set()                         # 「查看」設成先問我時，這次開著已經准過的
        self._save = QTimer(self, singleShot=True, interval=1500)
        self._save.timeout.connect(self.save)
        self._clock = QTimer(self, interval=5000)
        self._clock.timeout.connect(self._expire)

    # ---------- 權限 ----------
    def level(self, permit: str) -> str:
        allow = self._settings().get("allow")
        usual = PERMITS.get(permit, "off")
        got = allow.get(permit, usual) if isinstance(allow, dict) else usual
        return got if got in LEVELS else "off"              # 看不懂的當成關閉，不要當成准

    @property
    def big(self) -> int:
        n = self._settings().get("big", BIG)
        return n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else BIG

    def refuse(self, permit: str, who: str, text: str, /, **args) -> None:
        """關著就記下來並擋掉。"""
        if self.level(permit) == "off":
            self.note(who, text, args, "off")
            raise ToolError("The user has turned this off on the AI page in MangaGet. Tell them if they want to change it; "
                            "do not look for another way to do it.")

    def look(self, who: str, text: str, /, **args) -> dict | None:
        """查看類的工具先問這個。准了回 None；要先問使用者的話，回傳要給 AI 的話。一個 AI 程式問一次就好。"""
        self.refuse("view", who, text, **args)
        if self.level("view") == "ask" and who not in self._met:
            old = next((r for r in self.requests.values() if r.state == "waiting" and r.who == who and r.text == ASK_VIEW), None)
            if old is None:
                def allow():
                    self._met.add(who)
                    return {"next": "Allowed until MangaGet is closed. Call the tool again."}, None
                old = self._ask(Request(who, ASK_VIEW, {}, [], allow), "view")
            return old.answer()
        self.note(who, text, args)
        return None

    def act(self, permit: str, who: str, run, text: str, lines=(), size: float = 0, /, **args) -> dict:
        """會改東西的都走這裡。size 是幾話，太多的話即使設成直接做也先問（給無限大就是一定算太多）。"""
        self.refuse(permit, who, text, **args)
        r = Request(who, text, args, list(lines), run)
        if self.level(permit) == "ask" or (self.big and size > self.big):
            return self._ask(r, permit).answer()
        r.row = self.note(who, text, args, "waiting")
        self._do(r)
        if r.state == "failed":
            raise ToolError(r.result["error"])
        return r.answer()

    def confirm(self, permit: str, who: str, run, text: str, lines=(), /, **args) -> dict:
        """本來就是要人看過才算數的事：就算設成直接做，也一定問。"""
        self.refuse(permit, who, text, **args)
        return self._ask(Request(who, text, args, list(lines), run), permit).answer()

    # ---------- 申請 ----------
    def _ask(self, r: Request, permit: str) -> Request:
        call = self.context()
        r.call, r.screen = (call.tool, call.args) if call else ("", {}), self.screen
        r.number = call.number if call and call.number else next(self._numbers)
        if call and call.chat and permit not in WINDOW_ONLY and self.in_chat:
            r.here, r.key = True, f"{r.number}.{secrets.token_urlsafe(24)}"
            call.ask = r.question()
        self.requests[r.number] = r
        r.row = self.note(r.who, r.text, r.args, "waiting")
        if self.screen or r.here:
            self._clock.start()                             # 沒有視窗時不算時間：根本沒有人看得到
        if not r.here:
            self.asked.emit(r)
        return r

    @property
    def in_chat(self) -> bool:
        """使用者要不要在 AI 程式裡被問。"""
        return self._settings().get("chat") is not False

    def told(self, key: str, answer: str, tool: str, args: dict) -> dict:
        """AI 程式轉來使用者的回答："yes"、"no"，或 "later"（關掉、不支援）改跳視窗。其他的再問一次。"""
        number = key.partition(".")[0]
        r = self.requests.get(int(number)) if number.isdigit() else None
        if r is None or r.call != (tool, args) or (r.key and not hmac.compare_digest(r.key.encode(), key.encode())):
            raise ToolError("That question is no longer open, so nothing was done. Call the tool again if the user still wants it.")
        if r.key and answer in ("yes", "no"):
            self.decide(r, answer == "yes")
        elif r.here and answer == "later":
            self._to_window(r)
        elif r.here and (call := self.context()):
            call.ask = r.question()
        return r.answer()

    def _to_window(self, r: Request) -> None:
        r.here, r.since = False, time.monotonic()
        self.asked.emit(r)
        self.changed.emit()

    def waiting(self) -> list[Request]:
        return [r for r in self.requests.values() if r.state == "waiting"]

    def to_show(self) -> list[Request]:
        """要在視窗裡問的。"""
        return [r for r in self.waiting() if not r.here]

    def decide(self, r: Request, yes: bool) -> None:
        if r.state == "waiting":
            self._do(r) if yes else self._over(r, "refused")

    def _do(self, r: Request) -> None:
        try:
            r.result, undo = r.run()
        except ToolError as exc:
            r.result = {"error": str(exc)}
            return self._over(r, "failed")
        except Exception as exc:  # noqa: BLE001  一件做不成，不能讓整個視窗停下來
            r.result = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            return self._over(r, "failed")
        if undo is not None:
            self._undo[id(r.row)] = undo
        self._over(r, "done")

    def _over(self, r: Request, state: str) -> None:
        r.state, r.here, r.key = state, False, ""
        if r.row is not None:
            r.row["state"] = state
        r._over.set()
        self._touched()

    def _expire(self) -> None:
        for r in self.waiting():
            took = time.monotonic() - r.since
            if r.here and took > CHAT_WAIT:
                self._to_window(r)
            elif self.screen and not r.here and took > PATIENCE:
                self._over(r, "expired")
        if not any(self.screen or r.here for r in self.waiting()):
            self._clock.stop()

    def close(self) -> None:
        """關閉：視窗裡還沒決定的都不做了；沒有視窗時記下來的，留給下一個。"""
        self._clock.stop()
        left = [] if self.screen else [r for r in self.waiting() if r.call and r.call[0]]
        if left:
            safe_json.save(self._waiting, [{"number": r.number, "at": r.at, "who": r.who, "tool": r.call[0], "args": r.call[1],
                                            "text": r.text, "words": r.args, "lines": r.lines} for r in left])
        for r in left:                      # 紀錄也跟著過去，重新問的時候會再記一次
            self._store.items[:] = [x for x in self._store.items if x is not r.row]
        for r in self.waiting():
            if r not in left:
                self._over(r, "expired")
        self.save()

    def take_over(self, again: Callable) -> None:
        """
        接手沒有視窗時記下來的申請。有視窗就用原本的工具重新問；again 是 AiPort.again。
        沒有視窗的話先放著，AI 來問的時候才答得出來。
        """
        rows = safe_json.load(self._waiting, list, None) if self._waiting.exists() else []
        self._waiting.unlink(missing_ok=True)
        rows = [w for w in rows if isinstance(w, dict) and isinstance(w.get("number"), int) and isinstance(w.get("args"), dict)
                and 0 <= time.time() - w.get("at", 0) < HOLD]
        self._numbers = itertools.count(max((w["number"] for w in rows), default=0) + 1)
        for w in rows:
            r = Request(str(w.get("who")), str(w.get("text")), w.get("words") or {}, w.get("lines") or [], lambda: ({}, None),
                        w["number"], at=w["at"], call=(w.get("tool"), w["args"]), screen=self.screen)
            if not self.screen:
                self.requests[r.number] = r
                r.row = self.note(r.who, r.text, r.args, "waiting")
                continue

            def done(got: dict, r=r) -> None:
                if r.number not in self.requests:       # 沒有再問：已經不用做了，或現在設成直接做
                    r.state, r.result = ("failed", got) if "error" in got else ("done", got.get("result") or {})
                    r._over.set()
                    self.requests[r.number] = r
            again(*r.call, r.who, r.number, done)

    # ---------- 做過什麼 ----------
    def rows(self) -> list[dict]:
        """新的在前。"""
        return self._store.items

    def note(self, who: str, text: str, args: dict, state: str = "seen") -> dict:
        args = {k: one_line(v) for k, v in args.items()}
        now, last = time.time(), self._store.items[0] if self._store.items else {}
        if state == "seen" and last.get("state") == "seen" and (last.get("who"), last.get("text"), last.get("args")) == (who, text, args) \
                and 0 <= now - last.get("at", 0) < MERGE:
            last.update(at=now, times=last.get("times", 1) + 1)
            self._touched()
            return last
        row = {"at": now, "who": who, "text": text, "args": args, "state": state}
        self._store.items.insert(0, row)
        for old in self._store.items[KEEP:]:
            self._undo.pop(id(old), None)
        del self._store.items[KEEP:]
        self._touched()
        return row

    def can_undo(self, row: dict) -> bool:
        return id(row) in self._undo

    def undo(self, row: dict) -> None:
        if back := self._undo.pop(id(row), None):
            back()
            row["state"] = "undone"
            self._touched()

    def clear(self) -> None:
        keep = [r.row for r in self.waiting()]
        self._store.items[:] = [r for r in self._store.items if any(r is k for k in keep)]
        self._undo.clear()
        self._touched()

    def _touched(self) -> None:
        self._save.start()          # 查看可能一秒好幾次，停下來才存一次
        self.changed.emit()

    def save(self) -> None:
        self._save.stop()
        self._store.set_all(self._store.items)


ASK_VIEW = "看你的書架和下載進度"
