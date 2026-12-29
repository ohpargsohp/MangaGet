"""
health.py — 健檢：一次看完哪裡不對勁

主執行緒先把狀況抄成一份 Facts（見 Engine._health_facts），這裡在背景慢慢看，不碰 Qt，也不改任何東西。
對網站只確認連不連得到，不讀任何一頁；抓不抓得到，看上次檢查書籤的結果就知道。
畫面、AI、指令版用的是同一份結果。
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import VERSION, ai_apps, net
from .cbz import has_disk
from .i18n import tr
from .proxy import FOLLOW, ProxyTrouble, Route, system_proxy
from .spawn import windows

FILES = ("settings.json", "shelf.json", "bookmarks.json", "history.json", "updates.json", "tasks.json", "intros.json", "cbz.json",
         "ai_log.json", "ai_allow.json")
LITTLE, NONE = 5e9, 5e8         # 硬碟剩多少算快滿了、算沒空間了
DAY = 86400
CLI = "mangaget-cli"


@dataclass
class Finding:
    """一項結果。text 是中文原文，顯示時才翻譯；fix 是建議怎麼做，沒事的話是空的。"""
    what: str                   # 給程式和 AI 認的代號
    level: str                  # "ok"、"warn" 要注意、"bad" 會做不了事
    text: str
    args: dict = field(default_factory=dict)
    fix: str = ""
    fix_args: dict = field(default_factory=dict)
    for_ai: dict = field(default_factory=dict)      # 給 AI 看時要換掉的 args：錯誤的原文只給使用者看

    def to_share(self) -> str:
        """「複製結果」用的：會貼到公開的地方，所以漫畫名稱、代理名稱、檔案位置都不寫。"""
        hide = _PERSONAL.get(self.what, ())
        args = {k: "…" if k in hide or isinstance(v, Path) else v for k, v in (self.args | self.for_ai).items()}
        fix_args = {k: v.name if isinstance(v, Path) else v for k, v in self.fix_args.items()}
        return tr(self.text, **args) + (f"\n   → {tr(self.fix, **fix_args)}" if self.fix else "")


# 哪一項的哪些 args 是使用者自己的事
_PERSONAL = {"shelf_folders": ("names",), "proxy": ("name",), "downloads": ("names",), "new_chapters": ("names",), "schedule": ("names",),
             "errors": ("what",)}


def system() -> str:
    """哪一種系統，給人看的。Linux 有很多種，桌面和畫面的種類也有關係。"""
    if not sys.platform.startswith("linux"):
        return f"{platform.system()} {platform.release()} ({platform.version()})"
    try:
        name = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        name = "Linux"
    env = os.environ
    how = "package" if getattr(sys, "frozen", False) else "source"
    return ", ".join(x for x in (name, platform.machine(), env.get("XDG_CURRENT_DESKTOP", ""), env.get("XDG_SESSION_TYPE", ""), how) if x)


@dataclass
class Facts:
    """主執行緒抄好的狀況。"""
    base: Path
    root: Path                                          # 下載位置
    cbz_root: Path | None = None
    folders: list[tuple[str, Path]] = field(default_factory=list)       # 書架上每部（名稱, 資料夾）
    sites: list[tuple[str, str, int, int]] = field(default_factory=list)    # 開著的網站（名稱, 主機, 書籤幾部, 其中上次檢查失敗的）
    routes: dict[str, Route] = field(default_factory=dict)      # 哪個網站（名稱）走哪條路；沒列的跟著系統
    unfinished: int = 0
    failed: list[str] = field(default_factory=list)     # 停下來、沒抓齊的（漫畫：原因）
    held: list[str] = field(default_factory=list)       # 突然多出來、等使用者看的漫畫
    ai_on: bool = False
    ai_open: bool = False
    waiting: int = 0                                    # 在等使用者允許的


def check(facts: Facts) -> list[Finding]:
    """在背景執行緒用，通常幾秒。每一項各自看，其中一項出錯不影響別項。"""
    out = [Finding("version", "ok", "MangaGet v{n}, {system}", {"n": VERSION, "system": system()})]
    for name, look in (("data_files", _data), ("download_folder", _root), ("shelf_folders", _folders), ("internet", None),
                       ("downloads", _downloads), ("new_chapters", _held), ("cbz", _cbz), ("ai", _ai), ("schedule", _schedule),
                       ("errors", _errors)):
        try:
            out += _network(facts) if look is None else look(facts)
        except Exception as exc:  # noqa: BLE001  健檢自己不能壞掉
            out.append(Finding(name, "warn", "這一項沒辦法檢查：{reason}", {"reason": f"{type(exc).__name__}: {exc}"[:200]},
                               for_ai={"reason": type(exc).__name__}))
    return out


# ---------- 檔案 ----------
def writable(folder: Path) -> str:
    """寫得進去回空字串，不然回原因。"""
    try:
        with tempfile.TemporaryFile(dir=folder):
            return ""
    except OSError as exc:
        return exc.strerror or str(exc)


def _data(f: Facts) -> list[Finding]:
    if why := writable(f.base):
        return [Finding("data_files", "bad", "MangaGet 的資料夾寫不進去：{reason}", {"reason": why},
                        "書架和設定會存不起來。把整個資料夾搬到寫得進去的地方，例如 D:\\MangaGet，不要放在 Program Files")]
    broken = []
    for name in FILES:
        path = f.base / name
        try:
            if path.exists():
                json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            broken.append(name)
    if broken:
        return [Finding("data_files", "bad", "資料檔讀不懂：{names}", {"names": broken},
                        "先關掉 MangaGet 再打開一次，它會自己用備份救回來")]
    old = [p.name for p in f.base.glob("*.json.broken") if time.time() - p.stat().st_mtime < 7 * DAY]
    if old:
        return [Finding("data_files", "warn", "最近一週有資料檔壞過，已經用備份救回來：{names}", {"names": old},
                        "看一下書架和書籤有沒有少。常常發生的話，可能是硬碟有問題")]
    return [Finding("data_files", "ok", "書架、書籤和設定都讀得懂，也存得進去")]


def _nearest(folder: Path) -> Path | None:
    """這個資料夾，或往上第一個真的存在的。"""
    return next((p for p in (folder, *folder.parents) if p.is_dir()), None)


def _root(f: Facts) -> list[Finding]:
    here = _nearest(f.root)
    if here is None or not has_disk(f.root):
        return [Finding("download_folder", "bad", "下載位置找不到：{path}", {"path": f.root}, "把硬碟接上，或到「設定」換一個下載位置")]
    if why := writable(here):
        return [Finding("download_folder", "bad", "下載位置寫不進去：{path}（{reason}）", {"path": f.root, "reason": why},
                        "到「設定」換一個下載位置")]
    free = shutil.disk_usage(here).free
    text, args = "下載位置 {path}，還有 {gb} GB", {"path": f.root, "gb": f"{free / 1e9:.1f}"}
    if free < LITTLE:
        return [Finding("download_folder", "bad" if free < NONE else "warn", text, args, "硬碟快滿了，先清出一些空間")]
    return [Finding("download_folder", "ok", text, args)]


def _folders(f: Facts) -> list[Finding]:
    """還沒抓過的本來就沒有資料夾，所以只看它放在的那個地方還在不在。"""
    known: dict[Path, bool] = {}
    lost = []
    for title, folder in f.folders:
        above = folder.parent
        if above not in known:
            known[above] = above.is_dir()
        if not known[above] and above != f.root:
            lost.append(title)
    if lost:
        return [Finding("shelf_folders", "warn", "書架上有 {n} 部的資料夾找不到：{names}", {"n": len(lost), "names": _some(lost)},
                        "可能是外接硬碟沒接上，或資料夾被搬走了")]
    return [Finding("shelf_folders", "ok", "書架上 {n} 部的位置都還在", {"n": len(f.folders)})]


def _some(names: list[str], most: int = 5) -> list[str]:
    return names[:most] + ["…"] * (len(names) > most)


# ---------- 網路 ----------
def _network(f: Facts) -> list[Finding]:
    ways = [r for r in f.routes.values() if r.proxy]
    proxies = dict.fromkeys([(one.proxy, one.node.down) for r in ways for one in (r.chain.routes if r.chain else [r])])
    with ThreadPoolExecutor(8) as pool:                     # 排在後面的也看：平常沒在用，壞了也不會知道
        states = dict(zip([p for p, _ in proxies], pool.map(lambda x: Route(x[0]).check(), proxies), strict=False))
    if not net.online() and "ok" not in states.values():
        return [Finding("internet", "bad", "現在沒有網路", {}, "檢查網路線或 Wi-Fi。正在抓的會先等著，網路回來就自己接著抓")]
    out = [Finding("internet", "ok", "網路正常")]
    for proxy, state in states.items():
        out.append(Finding("proxy", *{
            "ok": ("ok", "代理「{name}」有反應"),
            "auth": ("bad", "代理「{name}」說帳號或密碼不對"),
            "long": ("bad", "代理「{name}」的帳號或密碼太長，最多 127 個英數字"),
            "dead": ("bad", "代理「{name}」沒反應")}[state], {"name": proxy.name}, *{
            "ok": (),
            "auth": ("到「網站」頁改這個代理的帳號和密碼",),
            "long": ("到「網站」頁改這個代理的帳號和密碼",),
            "dead": ("看看代理軟體有沒有打開，或到「網站」頁換一個。用它的網站會先等著，不會自己改成直接連",)}[state]))
        if (proxy, True) in proxies:
            out.append(Finding("proxy", "warn", "代理「{name}」剛才壞過，排在它後面的先頂著", {"name": proxy.name},
                               "恢復、而且穩定之後，會自己換回來。想馬上換，到「網站」頁的「代理」按「現在換回來」"))
    route = {s[0]: f.routes.get(s[0], FOLLOW) for s in f.sites}
    sites = [s for s in f.sites if states.get(route[s[0]].proxy, "ok") == "ok"]         # 代理壞了的，不用再一個一個說連不上
    with ThreadPoolExecutor(max(1, min(8, len(sites)))) as pool:
        reached = list(pool.map(lambda s: not s[1] or _reach(route[s[0]], *address(s[1])), sites))
    for (name, _host, books, bad), ok in zip(sites, reached, strict=False):
        if not ok:
            out.append(Finding("site", "bad", "{site}：連不上", {"site": name}, "網站可能掛了或換了網址。過一陣子再試，或先換別的網站"))
        elif bad and bad * 2 >= books:
            out.append(Finding("site", "warn", "{site}：連得上，但上次檢查 {total} 部書籤，有 {n} 部失敗", {"site": name, "total": books, "n": bad},
                               "網站可能忙線或改版了。過一陣子再檢查一次，還是一樣的話換網站"))
        else:
            out.append(Finding("site", "ok", "{site}：連得上", {"site": name}))
    return out


def _reach(route: Route, host: str, port: int) -> bool:
    """有代理的要做到握手才算：很多代理不管連不連得到都先說好。沒有代理的敲一下門就好。"""
    if route.proxy is None and (route.direct or system_proxy() is None):
        return net.reach(host, port)
    try:
        route.dial(host, port, tls=port == 443)
        return True
    except (OSError, ValueError, ProxyTrouble):
        return False


def address(host: str) -> tuple[str, int]:
    u = urlsplit(host if "//" in host else f"https://{host}")
    return u.hostname or host, u.port or (80 if u.scheme == "http" else 443)


# ---------- 下載、CBZ ----------
def _downloads(f: Facts) -> list[Finding]:
    if f.failed:
        return [Finding("downloads", "warn", "{n} 個下載沒有抓齊：{names}", {"n": len(f.failed), "names": _some(f.failed, 3)},
                        "到「下載任務」按「全部開始」，只會補沒抓齊的。一直補不齊的話，換網站抓那幾話")]
    if f.unfinished:
        return [Finding("downloads", "ok", "{n} 個下載還在抓或排隊", {"n": f.unfinished})]
    return [Finding("downloads", "ok", "沒有沒抓完的下載")]


def _held(f: Facts) -> list[Finding]:
    if f.held:
        return [Finding("new_chapters", "warn", "{n} 部的新話多得不對勁，先沒有抓：{names}", {"n": len(f.held), "names": _some(f.held)},
                        "到「書籤」按「看一下」，決定要抓還是略過")]
    return []


def _cbz(f: Facts) -> list[Finding]:
    if f.cbz_root is None:
        return []
    here = _nearest(f.cbz_root) if has_disk(f.cbz_root) else None
    if here is None or writable(here):
        return [Finding("cbz", "bad", "CBZ 的位置找不到或寫不進去：{path}", {"path": f.cbz_root}, "把硬碟接上，或到 CBZ 頁換一個位置")]
    return [Finding("cbz", "ok", "CBZ 的位置沒問題")]


# ---------- AI、排程 ----------
def _ai(f: Facts) -> list[Finding]:
    if not f.ai_on:
        return [Finding("ai", "ok", "AI 和指令的開關是關著的")]
    if not f.ai_open:
        return [Finding("ai", "bad", "AI 的開關開著，但是連線沒有開成功", {}, "關掉 MangaGet 再打開一次")]
    command = ai_apps.command()
    states = {app.name: ai_apps.state(app, command) for app in ai_apps.find()}
    here, other = ([n for n, s in states.items() if s == how] for how in ("here", "other"))
    out = [Finding("ai", "ok", "AI 已接上：{names}", {"names": here})] if here else []
    if not here and not other:
        out.append(Finding("ai", "ok", "AI 的開關開著。Claude Desktop、Antigravity、ChatGPT 都還沒接上"))
    if other:
        out.append(Finding("ai", "warn", "{names} 接到別的資料夾的 MangaGet", {"names": other}, "到「AI」頁按「改接這裡」"))
    if f.waiting:
        out.append(Finding("ai", "warn", "有 {n} 件事在等你允許", {"n": f.waiting}, "打開 MangaGet 的視窗，決定要不要允許"))
    return out


def scheduled(xml: str) -> list[str]:
    """Windows 所有排程的 XML 裡，叫 mangaget-cli 的是哪些程式（完整路徑）。"""
    found = [c.strip().strip('"') for c in re.findall(r"<Command>(.*?)</Command>", xml, re.DOTALL)]
    return list(dict.fromkeys(c.replace("&amp;", "&") for c in found if CLI in c.lower()))


def _tasks_xml() -> str:
    if sys.platform != "win32":
        return ""
    got = subprocess.run([windows(r"System32\schtasks.exe"), "/Query", "/XML"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, check=False,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    raw = got.stdout
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "mbcs", errors="replace")


def _schedule(f: Facts) -> list[Finding]:
    programs = scheduled(_tasks_xml())
    if not programs:
        return []
    lost = [p for p in programs if not Path(os.path.expandvars(p)).is_file()]
    if lost:
        return [Finding("schedule", "bad", "排程要叫的程式不在了：{names}", {"names": lost}, "MangaGet 搬過家的話，到「工作排程器」改成新的位置")]
    here = f.base / f"{CLI}.exe"
    if not any(os.path.normcase(p) == os.path.normcase(str(here)) for p in programs):
        return [Finding("schedule", "warn", "排程叫的是別的資料夾的 MangaGet：{names}", {"names": programs},
                        "想用這一份的話，到「工作排程器」改成這個資料夾")]
    if not f.ai_on:
        return [Finding("schedule", "bad", "有設排程，但是 AI 和指令的開關關著，時間到了也不會做事", {}, "到「AI」頁打開上面的開關")]
    return [Finding("schedule", "ok", "排程設好了，叫得到 mangaget-cli")]


# ---------- 日誌 ----------
_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:[+-]\d\d:\d\d)? \[(?:ERROR|CRITICAL)\] [^:]*: (.*)$")


def _errors(f: Facts) -> list[Finding]:
    """最近一天日誌裡的程式錯誤。網站連不上、缺圖那些是另一種（INFO、WARNING），不算。"""
    log, since = f.base / "mangaget.log", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - DAY))
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    found = [m for x in lines if (m := _LINE.match(x)) and m.group(1) >= since]
    if found:
        return [Finding("errors", "warn", "最近一天有 {n} 個程式錯誤，最後一個在 {time}：{what}",
                        {"n": len(found), "time": found[-1].group(1)[5:16], "what": found[-1].group(2)[:160]},
                        "一直出現的話，把 {file} 附上來回報", {"file": log}, for_ai={"what": "(see mangaget.log)"})]
    return [Finding("errors", "ok", "最近一天沒有程式錯誤")]
