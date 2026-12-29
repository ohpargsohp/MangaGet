"""
cli.py — 指令版：mangaget-cli download "漫畫名" 50-60 --wait

跟 AI 用的是同一份工具（core/ai_tools.py）和同一條路（core/mcp.py 的 Window）：這裡只傳話，做事的是正在跑的 MangaGet，
沒有的話會叫起無頭版。指令是照工具清單自己長出來的，多加一個工具，這裡就多一個指令。

權限也是同一份。能下指令的 AI 也叫得到這支程式，分不出打字的是人還是 AI，
所以這裡沒有、也不可以加「允許」的指令，不然 AI 可以自己按同意。

不載入 Qt。結束碼：0 做好了、1 做不到、2 指令寫錯、3 在等使用者允許、4 有幾話沒抓好，或健檢有問題
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

from . import VERSION
from .ai_tools import ASK_WAIT, REMIND_KEY, TOOLS
from .i18n import tr, use
from .mcp import Refused, Window

OK, FAILED, USAGE, ASKING, PARTLY = range(5)
# 短一點、好記的名字；沒列的把底線換成減號
SHORT = {"list_shelf": "shelf", "get_manga": "show", "search_manga": "search", "get_status": "status", "check_new": "check",
         "manage_downloads": "tasks", "edit_shelf": "edit-shelf", "verify_chapters": "verify", "find_other_sites": "find-sites",
         "use_other_site": "use-site", "review_new": "review", "check_health": "doctor", "rescan_sources": "rescan",
         "convert_cbz": "cbz", "delete_files": "delete",
         "get_settings": "settings", "change_settings": "set", "manage_sites": "sites", "check_request": "request", "show_window": "open"}
HELP = {"list_shelf": "看書架", "get_manga": "看一部漫畫：網站有幾話、還缺哪幾話", "search_manga": "上網搜尋", "get_status": "看下載進度",
        "check_new": "檢查書籤有沒有新話", "download": "下載指定的話", "download_new": "抓全部新話；加 --wait 會先檢查一次",
        "review_new": "突然多出來、先沒抓的話：看、抓、或略過", "check_health": "健檢：看哪裡不對勁",
        "manage_downloads": "暫停、繼續、調順序、移除下載", "edit_shelf": "加入或移出書架、加書籤", "verify_chapters": "核對待核對的話有沒有缺頁",
        "find_other_sites": "找一部漫畫在哪些網站也有", "use_other_site": "幾話改從別的網站抓，或整部換過去", "rescan_sources": "整批重掃來源、分流",
        "convert_cbz": "轉成 CBZ", "delete_files": "把漫畫的檔案丟到資源回收筒", "get_settings": "看設定和網站清單", "change_settings": "改設定",
        "manage_sites": "開關、新增、修改、刪除網站", "check_request": "看使用者允許了沒有", "show_window": "打開 MangaGet 視窗"}
FIRST = {"list_shelf": ("text",)}               # 不是必填、但打在後面就好的
WAITS = {"download", "download_new", "use_other_site", "check_new", "verify_chapters", "rescan_sources", "convert_cbz"}
LOOK_EVERY = 2.0
SWITCHED_OFF = ("Commands are turned off. Ask the user to open MangaGet, go to the AI page, and turn on the switch at the top. AI apps and "
                "commands share it. Only the user can turn it on: do not edit MangaGet's files.")
WHO = "mangaget-cli"


def _text(raw):
    """--json 以外給人看的：照結構印出來，中文不轉碼。"""
    return raw if isinstance(raw, str) else yaml.safe_dump(raw, allow_unicode=True, sort_keys=False, width=110).rstrip()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mangaget-cli", description=tr("用指令操作 MangaGet。視窗沒開也可以，會自己在背後做。"),
                                epilog=tr("看某個指令怎麼用：mangaget-cli download --help"))
    p.add_argument("--version", action="version", version=f"MangaGet v{VERSION}")
    subs = p.add_subparsers(dest="tool", metavar=tr("指令"), required=True)
    for t in TOOLS:
        name = SHORT.get(t["name"], t["name"].replace("_", "-"))
        props, need = t["inputSchema"]["properties"], t["inputSchema"]["required"]
        s = subs.add_parser(name, help=tr(HELP.get(t["name"], t["title"])), description=t["description"].replace("%", "%%"))
        s.set_defaults(tool=t["name"])
        first = [*need, *FIRST.get(t["name"], ())]
        for key in (*first, *(k for k in props if k not in first)):
            q = props[key]
            more: dict = {"help": str(q.get("description", "")).replace("%", "%%")}
            if "enum" in q:
                more["choices"] = q["enum"]
            kind = q.get("type")
            if kind == "integer":
                more["type"] = int
            elif kind == "number":
                more["type"] = float
            elif kind == "object":
                more.update(type=json.loads, metavar="JSON")
            elif kind == "array":
                each = q.get("items", {}).get("type")
                more.update(nargs="+", type={"integer": int, "object": json.loads}.get(each, str), **({"metavar": "JSON"} if each == "object" else {}))
            elif kind == "boolean":
                more["action"] = argparse.BooleanOptionalAction
            if key in need:
                s.add_argument(key, **more)
            elif key in first:
                s.add_argument(key, nargs="?", **more)
            elif not (key == "wait" and t["name"] in WAITS):
                s.add_argument("--" + key.replace("_", "-"), dest=key, default=None, **more)
        if t["name"] in WAITS:
            s.add_argument("--wait", dest="_wait", action="store_true", help=tr("等到做完，再說結果"))
        s.add_argument("--json", dest="_json", action="store_true", help=tr("用 JSON 回答，給程式讀"))
    return p


class Ask:
    def __init__(self, window: Window):
        self.window = window

    def __call__(self, tool: str, **args) -> dict:
        got = self.window.ask(tool, args, WHO)
        if "error" in got:
            raise Refused(str(got["error"]))
        return got.get("result") or {}


def _until(look, seconds: float = LOOK_EVERY) -> dict:
    while True:
        got = look()
        if got is not None:
            return got
        time.sleep(seconds)


def _wait(ask: Ask, tool: str, args: dict, got: dict) -> dict:
    """等它做完，回傳最後的結果。"""
    if tool in ("download", "download_new", "use_other_site") and (ids := [t["task"] for t in got.get("tasks", ())] or
                                                                   ([got["task"]] if "task" in got else [])):
        def look() -> dict | None:
            s = ask("get_status", tasks=ids, wait=ASK_WAIT)
            here = {t["task"] for t in s.get("downloads", ()) if t["state"] in ("running", "waiting")}
            return None if here else {"finished": s.get("finished", []), "not_finished": s.get("downloads", [])}
        return got | _until(look, 0.2)
    if tool == "check_new" and got.get("status") in ("started", "already_checking", "just_checked"):
        _until(lambda: None if ask("get_status").get("checking_bookmarks") else {})
        return ask("list_shelf", show="new", limit=200)
    if tool == "verify_chapters" and args.get("action") == "start" and got.get("status") in ("done", "already_checking"):
        return _until(lambda: None if (r := ask(tool, action="result")).get("status") == "running" else r)
    if tool == "verify_chapters" and args.get("action") == "repair":
        return _wait(ask, "download", {}, got)
    if tool == "rescan_sources" and args.get("action") in ("start", "apply") and got.get("status") in ("started", "scanning", "done"):
        return _until(lambda: None if (r := ask(tool, action="result")).get("status") in ("scanning", "applying") else r)
    if tool == "convert_cbz" and args.get("action") == "convert" and got.get("status") == "done":
        return got | _until(lambda: None if (c := ask("get_status").get("cbz") or {}).get("waiting") else {"cbz": c})
    return got


def _code(got: dict) -> int:
    if got.get("status") == "waiting_for_user":
        return ASKING
    if got.get("status") in ("not_allowed", "expired", "failed", "nobody_signed_in", "no_screen", "did_not_open", "no_chapters"):
        return FAILED
    if got.get("problems") or got.get("not_finished") or (got.get("cbz") or {}).get("failed"):
        return PARTLY
    return OK


def main(base: Path, argv: list[str] | None = None, window: Window | None = None) -> int:
    window = window or Window(base)
    use(window.read_settings().get("language") or "zh")
    for out in (sys.stdout, sys.stderr):        # 主控台顯示不出來的字用 ? 代替，不要整個停掉
        if out is not None and hasattr(out, "reconfigure"):
            out.reconfigure(errors="replace")
    a = vars(parser().parse_args(argv))
    tool, plain, wait = a.pop("tool"), not a.pop("_json"), a.pop("_wait", False)
    args = {k: v for k, v in a.items() if v is not None}
    ask = Ask(window)

    def show(got: dict) -> None:
        if sys.stdout.isatty():                 # 真的有人在看就不用；接給別的程式時，多半是 AI 在讀
            got.pop(REMIND_KEY, None)
        # 接給別的程式時一律用 ASCII，就不會有編碼問題
        print(_text(got) if plain else json.dumps(got, ensure_ascii=not sys.stdout.isatty()))
    if (window.read_settings().get("ai") or {}).get("on") is not True:
        if plain:
            print(tr("還不能用指令：先打開 MangaGet，到「AI」頁打開上面的開關。AI 和指令用的是同一個開關。"), file=sys.stderr)
        else:                                   # 要 JSON 的就給 JSON：中文走 stderr，AI 讀到會變亂碼
            show({"error": SWITCHED_OFF})
        return FAILED
    try:
        if tool == "download_new" and wait:     # 排程用的：先問有沒有新話，再抓
            started = ask("check_new", **({"ids": args["ids"]} if "ids" in args else {}))
            _wait(ask, "check_new", {}, started)
        got = ask(tool, **args)
        if wait and got.get("status") != "waiting_for_user":
            got = _wait(ask, tool, args, got)
    except Refused as exc:
        if plain:
            print(exc, file=sys.stderr)
        else:
            show({"error": str(exc)})
        return FAILED
    except KeyboardInterrupt:
        print(tr("不等了。已經開始的會繼續做。"), file=sys.stderr)
        return FAILED
    code = _code(got)
    if plain:
        got.pop("next", None)                   # 那是說給 AI 聽的
    show(got)
    if plain and code == ASKING:
        print(tr("要等你允許：打開 MangaGet（或打 mangaget-cli open），在跳出來的視窗按「允許這一次」。"), file=sys.stderr)
    return code
