"""
updater.py — 一鍵更新：下載新版、核對、換掉自己、打開新版；換不成就退回舊版

程式開著時不能換掉自己的檔案，所以分成兩段：
  1. 舊版（還開著）  把新版下載到 _update/，核對指紋，解壓縮兩份：new/ 是要換上去的，helper/ 是負責換的
  2. 新版的 helper   等舊版關掉 → 把舊檔案移到 old/ → 換上 new/ → 打開新版 → 新版說「我開好了」才算成功

全部都在同一個磁碟裡改名，換的那一下很快。沒開起來就把 old/ 移回去，再打開舊版。
換到一半停電的話，資料夾裡會留著一個 FINISH_CMD。點它、或直接打開 MangaGet，都會接著做完；
做過的步驟不會重做。_update/undo 記著「正在退回舊版」，接著做的時候才不會又去開那個打不開的新版。

只動程式自己的檔案（壓縮檔裡有的那幾樣）。書架、書籤、設定、sites/、plugins/ 都不在裡面，不會碰到。
Windows 和 Linux（v1.3.0 起）是同一套做法，差的寫在 WAYS。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import requests
from PySide6.QtCore import QLockFile, QThread, Signal

from . import VERSION, version
from .applog import stamp
from .i18n import tr
from .proxy import FOLLOW, Route
from .spawn import spawn

HOME = "_update"
WAYS = {"win32": {"PACKAGE": "windows-x64.zip", "EXE": "MangaGet.exe", "FINISH_CMD": "點我完成更新 (Finish update).cmd"},
        "linux": {"PACKAGE": "linux-x64.tar.gz", "EXE": "MangaGet", "FINISH_CMD": "finish-update.sh"}}
_way = WAYS["win32" if sys.platform == "win32" else "linux"]
PACKAGE, EXE, FINISH_CMD = _way["PACKAGE"], _way["EXE"], _way["FINISH_CMD"]
SOURCE = "https://github.com/ohpargsohp/MangaGet/releases/download/"     # 只收這個專案自己發布的檔案
ARG_FINISH, ARG_AFTER = "--finish-update", "--after-update"
TRIES = 4                   # 下載斷線時，總共試幾次（接著上次的地方抓）
MAX_ZIP = 400 * 1024 * 1024
CLOSE_WAIT = 90             # 等舊版關掉，最多幾秒
START_WAIT = 120            # 等新版開好，最多幾秒（第一次打開，防毒可能會慢慢掃）


class UpdateError(Exception):
    """給人看的原因。"""


@dataclass
class Release:
    number: str
    url: str
    size: int
    sha256: str


def home(base: Path) -> Path:
    return Path(base) / HOME


def _aside(base: Path) -> list[Path]:
    """clean() 刪不掉、先搬到旁邊的。"""
    return [p for p in Path(base).glob(HOME + "-*") if p.is_dir()]


def leftovers(base: Path) -> bool:
    return home(base).exists() or bool(_aside(base))


# ---------- 第一段：下載（舊版裡跑） ----------
def read_release(data: dict) -> Release:
    """GitHub 的回答 → 要下載哪個檔案。少了指紋就不更新：沒辦法確定檔案對不對。"""
    number = version.version_number(data.get("tag_name"))
    name = f"MangaGet-v{number}-{PACKAGE}"
    for a in data.get("assets") or []:
        kind, _, digest = str(a.get("digest") or "").partition(":")
        url = str(a.get("browser_download_url") or "")
        if number and a.get("name") == name and kind == "sha256" and len(digest) == 64 and url.startswith(SOURCE):
            return Release(number, url, int(a.get("size") or 0), digest.lower())
    raise UpdateError(tr("GitHub 上找不到可以自動更新的檔案"))


def _ours(name: str) -> None:
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if not parts or parts[0] != "MangaGet" or ".." in parts or any(":" in p for p in parts):
        raise UpdateError(tr("下載的檔案內容不對"))


def unpack(pack: Path, to: Path) -> None:
    """只收 MangaGet/ 底下的檔案，路徑想跑到外面的一律不要。"""
    if PACKAGE.endswith(".zip"):
        with zipfile.ZipFile(pack) as z:
            for item in z.infolist():
                _ours(item.filename)
            z.extractall(to)                    # noqa: S202  上面一個一個看過了
    else:
        with tarfile.open(pack, "r:gz") as t:
            for item in t:
                _ours(item.name)
            try:
                t.extractall(to, filter="data")         # 指到外面的連結、裝置檔都不收
            except tarfile.FilterError as exc:
                raise UpdateError(tr("下載的檔案內容不對")) from exc
    if not (to / "MangaGet" / EXE).is_file() or not (to / "MangaGet" / "_internal").is_dir():
        raise UpdateError(tr("下載的檔案內容不對"))


def clean(base: Path) -> bool:
    """
    清掉更新用的暫存檔。更新時 AI 程式接著的話，傳話的那一份（core/mcp.py）還在用舊檔案，刪不掉：
    先搬到旁邊，把位置空出來，不然下一次更新會被擋住（v68 以前就是這樣）。搬走的等 AI 關掉，下次再刪。連搬都搬不動才回 False。
    """
    for p in _aside(base):
        shutil.rmtree(p, ignore_errors=True)
    shutil.rmtree(home(base), ignore_errors=True)
    if home(base).exists():
        try:
            os.rename(home(base), Path(base) / f"{HOME}-{time.time_ns()}")
        except OSError:
            return False
    try:
        (Path(base) / FINISH_CMD).unlink(missing_ok=True)
    except OSError:
        return False
    return True


class Updater(QThread):
    """下載並準備好新版。progress 是（抓了多少, 總共多少）；成功發 ready，不成發 failed(原因)。"""
    progress = Signal(int, int)
    failed = Signal(str)
    ready = Signal()

    def __init__(self, base: Path, route: Route = FOLLOW):
        super().__init__()
        self.base, self.cancel, self.route = Path(base), threading.Event(), route
        self._moved = False

    def run(self) -> None:
        try:
            self._prepare()
        except UpdateError as exc:
            why = str(exc)
        except requests.RequestException as exc:
            chain = self.route.chain
            if not self._moved and self.route.settle(self.cancel):      # 換到下一個代理了，從頭再來一次
                self._moved, self.route = True, chain.now()
                clean(self.base)
                return self.run()
            why = str(self.route.blame(exc) or tr("連不上 GitHub，或下載到一半斷線"))
        except (OSError, EOFError, zipfile.BadZipFile, tarfile.TarError) as exc:
            why = tr("寫入檔案時出錯：{reason}", reason=exc)
        else:
            self.ready.emit()
            return
        clean(self.base)
        if not self.cancel.is_set():
            self.failed.emit(why)

    def _check(self) -> None:
        if self.cancel.is_set():
            raise UpdateError("")

    def _prepare(self) -> None:
        with requests.Session() as s:
            s.headers["User-Agent"] = f"MangaGet/{VERSION}"
            r = s.get(version.LATEST_API, headers={"Accept": "application/vnd.github+json"}, timeout=15, **self.route.args())
            r.raise_for_status()
            new = read_release(r.json())
            if not version.newer(new.number):
                raise UpdateError(tr("已經是最新版了"))
            if not 0 < new.size <= MAX_ZIP:
                raise UpdateError(tr("下載的檔案內容不對"))
            if home(self.base).exists() and not clean(self.base):
                raise UpdateError(tr("上次更新的暫存檔還被佔用，把 AI 程式完全關掉再試"))
            home(self.base).mkdir()
            if shutil.disk_usage(self.base).free < new.size * 9:       # 壓縮檔加上解開的兩份
                raise UpdateError(tr("磁碟空間不夠，要先空出 {n} MB", n=round(new.size * 9 / 1e6)))
            pack = home(self.base) / f"MangaGet-{PACKAGE}"
            self._download(s, new, pack)
        digest = hashlib.sha256()
        with open(pack, "rb") as f:
            while part := f.read(1 << 20):
                digest.update(part)
        if digest.hexdigest() != new.sha256:
            raise UpdateError(tr("下載的檔案跟 GitHub 上的不一樣，沒有安裝"))
        for name in ("new", "helper"):
            self._check()
            unpack(pack, home(self.base) / name)
        self._check()
        pack.unlink()

    def _download(self, s: requests.Session, new: Release, to: Path) -> None:
        for left in range(TRIES - 1, -1, -1):
            have = to.stat().st_size if to.exists() else 0
            try:
                with s.get(new.url, headers={"Range": f"bytes={have}-"} if have else {}, stream=True, timeout=20, **self.route.args()) as r:
                    r.raise_for_status()
                    if r.status_code != 206:
                        have = 0                    # 不能接著抓，從頭來
                    with open(to, "ab" if have else "wb") as f:
                        for part in r.iter_content(65536):
                            self._check()
                            f.write(part)
                            have += len(part)
                            if have > new.size:
                                raise UpdateError(tr("下載的檔案內容不對"))
                            self.progress.emit(have, new.size)
                if have == new.size:
                    return
            except requests.RequestException:
                if not left:
                    raise
            if not left:
                raise UpdateError(tr("連不上 GitHub，或下載到一半斷線"))
            if self.cancel.wait(2):
                raise UpdateError("")


def hand_over(base: Path) -> subprocess.Popen:
    """請新版的 helper 接手。之後等 helper_is_up() 變成 True，才可以關掉自己。"""
    return spawn(home(base) / "helper" / "MangaGet" / EXE, ARG_FINISH, str(base), str(os.getpid()))


def helper_is_up(base: Path) -> bool:
    return (home(base) / "helper-up").exists()


# ---------- 第二段：換檔案（helper 裡跑，沒有畫面） ----------
class _Log:
    """直接接在 mangaget.log 後面寫。"""

    def __init__(self, base: Path):
        self.path = Path(base) / "mangaget.log"

    def info(self, text: str) -> None:
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(f"{stamp()} [INFO] update: {text}\n")
        except OSError:
            pass


def _helper_lock(base: Path) -> QLockFile:
    """同時只能有一個 helper。拿著的程式不在了就會自動失效，不看時間。"""
    lock = QLockFile(str(home(base) / "helper.lock"))
    lock.setStaleLockTime(0)
    return lock


def _wait_gone(pid: int, seconds: float) -> bool:
    if pid <= 0:
        return True
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)           # SYNCHRONIZE；打不開就是已經不在了
        if not h:
            return True
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), int(seconds * 1000)) == 0
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        try:                        # 已經結束，只是打開它的程式還沒來收：也算不在了
            if Path(f"/proc/{pid}/stat").read_text(errors="replace").rsplit(")", 1)[1].split()[0] == "Z":
                return True
        except (OSError, IndexError):
            pass
        time.sleep(0.1)
    return False


def _leave_note(cmd: Path) -> None:
    """留下「接著做完」的檔案。內容只用英數字，資料夾叫什麼名字都沒問題。"""
    if cmd.suffix == ".cmd":
        cmd.write_text(f'@echo off\r\nstart "" "%~dp0{HOME}\\helper\\MangaGet\\{EXE}" {ARG_FINISH} "%~dp0." 0\r\n', encoding="ascii", newline="")
    else:
        cmd.write_text(f'#!/bin/sh\ncd "$(dirname "$0")" && exec ./{HOME}/helper/MangaGet/{EXE} {ARG_FINISH} "$PWD" 0\n', encoding="ascii")
        cmd.chmod(0o755)


def _move(src: Path, dest: Path, seconds: float = 20) -> None:
    """改名。防毒或檔案總管可能短暫佔住，多試一下。"""
    end = time.monotonic() + seconds
    while True:
        try:
            os.rename(src, dest)
            return
        except OSError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.3)


def _swap(base: Path) -> None:
    """new/ 裡的每一樣：舊的移到 old/，新的換上去。中途被打斷，再叫一次會從斷掉的地方接著做。"""
    new, old = home(base) / "new" / "MangaGet", home(base) / "old"
    old.mkdir(exist_ok=True)
    # 執行檔最先換：之後任何一步斷掉，使用者點到的都是新的執行檔，它知道要接著做完（見 unfinished）
    names = sorted((p.name for p in new.iterdir()), key=lambda n: (n != EXE, n))
    for name in names:
        if (base / name).exists():
            _move(base / name, old / name)
        _move(new / name, base / name)


def _put_back(base: Path) -> None:
    """把舊的移回來；已經換上去的新檔案先挪開。"""
    old, bad = home(base) / "old", home(base) / f"bad{time.time_ns()}"
    if not old.is_dir():
        return
    bad.mkdir()
    for name in sorted((p.name for p in old.iterdir()), key=lambda n: (n == EXE, n)):       # 執行檔最後退，理由同上
        if (base / name).exists():
            _move(base / name, bad / name)
        _move(old / name, base / name)


def _started(base: Path, app: subprocess.Popen, seconds: float) -> bool:
    """新版視窗出來後會寫一個 ok 檔。自己關掉、或一直沒消息（例如跳出錯誤視窗），都算沒開成功。"""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if (home(base) / "ok").exists():
            return True
        if app.poll() is not None:
            time.sleep(0.5)                 # 剛寫完就被使用者關掉，也算開成功
            return (home(base) / "ok").exists()
        time.sleep(0.2)
    return False


def finish(base: Path, pid: int, spawn=spawn, start_wait: float = START_WAIT, move_wait: float = CLOSE_WAIT) -> int:
    """helper 的工作：等舊版關掉、換檔案、打開新版；不成就退回去。"""
    base, log = Path(base).resolve(), _Log(base)
    lock = _helper_lock(base)
    if not lock.tryLock(200):
        return 1                                # 已經有一個在換了
    (home(base) / "helper-up").touch()
    if not _wait_gone(pid, move_wait):
        log.info("舊版一直沒有關掉，這次不更新")
        return 1
    cmd, undo = base / FINISH_CMD, home(base) / "undo"
    if undo.exists():
        log.info("上次退回舊版退到一半，接著退")
        return _undo(base, log, spawn, undo.read_text(encoding="ascii"))
    why = "locked"
    try:
        _leave_note(cmd)                        # 先留下「接著做完」的檔案才開始動
        (home(base) / "ok").unlink(missing_ok=True)
        log.info("開始換檔案")
        _swap(base)
        why = "start"
        app = spawn(base / EXE, ARG_AFTER, VERSION)
        if _started(base, app, start_wait):
            cmd.unlink(missing_ok=True)
            log.info(f"完成，現在是 v{VERSION}")    # noqa: G004  這是自己的 _Log，不是 logging
            return 0
        log.info("新版沒有開起來，退回舊版")
        if app.poll() is None:
            app.kill()
            app.wait(10)
    except OSError as exc:
        log.info(f"換檔案失敗，退回舊版：{exc}")    # noqa: G004  這是自己的 _Log，不是 logging
    return _undo(base, log, spawn, why)


def _undo(base: Path, log: _Log, spawn, why: str) -> int:
    """退回舊版，再打開它。"""
    try:
        (home(base) / "undo").write_text(why, encoding="ascii")
        _put_back(base)
        (home(base) / "failed").write_text(why, encoding="ascii")
        (base / FINISH_CMD).unlink(missing_ok=True)
        (home(base) / "undo").unlink()
        log.info("已經換回舊版")
    except OSError as exc:                  # 連退回都被擋：FINISH_CMD 和 undo 留著，下次打開再接著退
        log.info(f"退回舊版時也失敗：{exc}")    # noqa: G004  這是自己的 _Log，不是 logging
        return 1
    try:
        spawn(base / EXE)
    except OSError:
        pass
    return 1


# ---------- 新版（或退回的舊版）打開後 ----------
def unfinished(base: Path, args: list[str]) -> bool:
    """
    上次換到一半就斷了（停電、被強制關掉）：請 helper 接著做完。回 True 的話這次先不要開視窗，做完會自己打開。
    新舊檔案混在一起時不能照常開：就算開得起來，暫存檔一清，就再也換不回來了。
    """
    cmd = Path(base) / FINISH_CMD
    if ARG_AFTER in args or not cmd.exists():
        return False
    try:
        if not (home(base) / "helper" / "MangaGet" / EXE).is_file():        # 暫存檔被刪掉了，沒得接
            cmd.unlink()
            return False
        lock = _helper_lock(base)
        if lock.tryLock(200):
            lock.unlock()
            hand_over(base)
        return True                 # 拿不到鎖就是 helper 還在做，等它就好
    except OSError:
        return False


def clean_up(base: Path) -> None:
    """更新完一陣子之後清掉暫存檔。還沒做完的不能清。"""
    if leftovers(base) and not (Path(base) / FINISH_CMD).exists():
        clean(base)


def say_ok(base: Path) -> None:
    """視窗已經正常出現。helper 看到這個檔才會收工。"""
    try:
        if home(base).is_dir():
            (home(base) / "ok").touch()
    except OSError:
        pass


def why_failed(base: Path) -> str:
    """上次更新沒成功的原因（給人看的）；沒有失敗過就是空字串。"""
    try:
        why = (home(base) / "failed").read_text(encoding="ascii")
    except (OSError, ValueError):
        return ""
    return tr("新版打不開，可能被防毒軟體擋住") if why == "start" else tr("有檔案被別的程式佔住，換不掉")
