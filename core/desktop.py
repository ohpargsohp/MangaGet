"""
desktop.py — Linux 桌面的幾件事：找到使用者的螢幕、把視窗叫到前面、放進應用程式選單

  join()                 補上「螢幕在哪裡」。AI 程式叫起 MangaGet 時常常不給 DISPLAY（MCP 官方套件預設就不給），
                         不補的話，明明有桌面，視窗卻一開就當掉
  has_screen()           開得了視窗嗎
  raise_window(pid)      把那個程式的視窗叫到最前面
  add_to_menu() 等       使用者按了才放進選單。只動自己的那兩個檔案

Windows 不用這些，叫了也沒關係，什麼都不做。不載入 Qt。
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

LINUX = sys.platform.startswith("linux")
WANT = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
        "XMODIFIERS", "QT_IM_MODULE")


# ---------- 螢幕 ----------
def join() -> None:
    """沒有 DISPLAY 時，問系統這個使用者現在的桌面（登入時桌面會告訴 systemd）。已經有的設定不蓋掉。"""
    env = os.environ
    if not LINUX or (env.get("DISPLAY") and env.get("DBUS_SESSION_BUS_ADDRESS")):
        return
    mine = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    if not mine.is_dir():               # 這個使用者沒有登入
        return
    try:
        got = subprocess.run([shutil.which("systemctl") or "/usr/bin/systemctl", "--user", "show-environment"], capture_output=True, text=True,
                             timeout=5, check=False, stdin=subprocess.DEVNULL, env=env | {"XDG_RUNTIME_DIR": str(mine)}).stdout
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        got = ""
    found = {"XDG_RUNTIME_DIR": str(mine)} | dict(line.split("=", 1) for line in got.splitlines() if "=" in line)
    for key in WANT:
        value = found.get(key, "")
        if value and not value.startswith("$'"):        # 有特殊字元的寫法，這幾個用不到
            env.setdefault(key, value)


def has_screen() -> bool:
    """打包好的只帶 X11 的畫面，所以一定要有 DISPLAY；Wayland 桌面也會有（XWayland）。"""
    if not LINUX:
        return True
    return bool(os.environ.get("DISPLAY") or (os.environ.get("WAYLAND_DISPLAY") and not getattr(sys, "frozen", False)))


# ---------- 叫到前面 ----------
class _Message(ctypes.Structure):
    """XClientMessageEvent，後面補到 XEvent 的大小。"""
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int), ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong), ("format", ctypes.c_int), ("data", ctypes.c_long * 5),
                ("pad", ctypes.c_long * 24)]


_ERROR = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def raise_window(pid: int) -> bool:
    """
    請視窗管理員把 pid 的視窗叫到最前面（縮小的也會打開）。由剛被點開的這一個來叫：視窗自己跳出來，很多桌面會擋，只在工作列閃一下。
    回傳找不找得到。用原始碼跑、又是 Wayland 畫面的找不到。
    """
    if not LINUX or not os.environ.get("DISPLAY"):
        return False
    try:
        x = ctypes.CDLL("libX11.so.6")
    except OSError:
        return False
    big, ptr = ctypes.c_ulong, ctypes.c_void_p
    x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = ptr, [ctypes.c_char_p]
    x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = big, [ptr]
    x.XInternAtom.restype, x.XInternAtom.argtypes = big, [ptr, ctypes.c_char_p, ctypes.c_int]
    x.XGetWindowProperty.argtypes = [ptr, big, big, ctypes.c_long, ctypes.c_long, ctypes.c_int, big, ptr, ptr, ptr, ptr, ptr]
    x.XSendEvent.argtypes = [ptr, big, ctypes.c_int, ctypes.c_long, ptr]
    x.XSetErrorHandler.restype, x.XSetErrorHandler.argtypes = ptr, [ptr]
    for one in (x.XFree, x.XCloseDisplay):
        one.argtypes = [ptr]
    x.XSync.argtypes = [ptr, ctypes.c_int]
    d = x.XOpenDisplay(None)
    if not d:
        return False
    quiet = _ERROR(lambda _d, _e: 0)            # 視窗剛好關掉時 Xlib 預設會把整個程式結束
    before = x.XSetErrorHandler(ctypes.cast(quiet, ptr))
    try:
        root = x.XDefaultRootWindow(d)

        def numbers(window: int, name: bytes) -> list[int]:
            kind, form, n, left, data = big(), ctypes.c_int(), big(), big(), ctypes.POINTER(ctypes.c_ulong)()
            bad = x.XGetWindowProperty(d, window, x.XInternAtom(d, name, 0), 0, 4096, 0, 0, ctypes.byref(kind), ctypes.byref(form),
                                       ctypes.byref(n), ctypes.byref(left), ctypes.byref(data))
            if bad or not data:
                return []
            out = [data[i] for i in range(n.value)] if form.value == 32 else []
            x.XFree(data)
            return out
        window = next((w for w in numbers(root, b"_NET_CLIENT_LIST") if numbers(w, b"_NET_WM_PID") == [pid]), 0)
        if not window:
            return False
        # 2：由使用者的動作發出來的，視窗管理員才會照做
        say = _Message(type=33, send_event=1, window=window, message_type=x.XInternAtom(d, b"_NET_ACTIVE_WINDOW", 0), format=32,
                       data=(ctypes.c_long * 5)(2, 0, 0, 0, 0))
        x.XSendEvent(d, root, 0, (1 << 20) | (1 << 19), ctypes.byref(say))
        x.XSync(d, 0)
        return True
    finally:
        x.XSetErrorHandler(before)
        x.XCloseDisplay(d)


# ---------- 應用程式選單 ----------
def _home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def entry_file() -> Path:
    return _home() / "applications" / "mangaget.desktop"


def icon_file() -> Path:
    return _home() / "icons/hicolor/256x256/apps/mangaget.png"


def _line(command: list[str]) -> str:
    """Exec= 的寫法：每一段加雙引號，特殊字元跳脫兩層（引號裡一層、設定檔一層）。"""
    def one(text: str) -> str:
        inside = "".join("\\" + c if c in '"`$\\' else c for c in text)
        return '"' + inside.replace("\\", "\\\\").replace("%", "%%") + '"'
    return " ".join(map(one, command))


def _entry(command: list[str]) -> str:
    return "\n".join(("[Desktop Entry]", "Type=Application", "Name=MangaGet", "Comment=Manga downloader", "Comment[zh_TW]=漫畫下載器",
                      "Comment[zh_CN]=漫画下载器", f"Exec={_line(command)}", f"Icon={icon_file()}", "Terminal=false",
                      "Categories=Network;FileTransfer;", "StartupWMClass=MangaGet", ""))


def in_menu(command: list[str]) -> bool:
    """選單裡的是不是這一份。搬過家、或是別的資料夾那一份的，不算。"""
    try:
        return f"\nExec={_line(command)}\n" in entry_file().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def add_to_menu(command: list[str], icon: bytes) -> None:
    """寫不進去丟 OSError。"""
    if any("\n" in c for c in command):
        raise OSError("unsupported path")
    for path, data in ((icon_file(), icon), (entry_file(), _entry(command).encode("utf-8"))):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def remove_from_menu() -> None:
    for path in (entry_file(), icon_file()):
        path.unlink(missing_ok=True)
